"""File store for inquiries (contract research-inquiry/1, section 2).

Layout under <root>/<sha256(organization)[:32]>/:
  labels.json                      {label: inquiry_id}
  idempotency.json                 {key: inquiry_id}
  <inquiry_id>/inquiry.json        metadata with an integer `revision`
  <inquiry_id>/<collection>.json   {key: item} for claims, requirements, records, links, check_runs, source_checks
  <inquiry_id>/events.jsonl        append-only change log
  <inquiry_id>/releases/<release_id>/snapshot.json and releases/latest.json

Writes are atomic (temporary file, then os.replace) and hold an flock on the inquiry folder, following the
knowledge_pipeline RunStore pattern. A transaction checks the expected revision, applies all changes, then
bumps the revision once.
"""
from __future__ import annotations

import fcntl
import hashlib
import json
import os
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

from .models import ID_PATTERN, Review, check_transition, new_id

COLLECTIONS = ("claims", "requirements", "records", "links", "check_runs", "source_checks")
ID_PREFIX = {"claims": "clm", "requirements": "req", "records": "rec", "links": "lnk",
             "check_runs": "chk", "source_checks": "src"}


class RevisionConflict(ValueError):
    pass


class NotFound(KeyError):
    pass


def now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def canonical(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def digest(value: Any) -> str:
    return hashlib.sha256(canonical(value).encode()).hexdigest()


def read_json(path: Path, default: Any = None) -> Any:
    if not path.exists():
        return default
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.name}.{uuid.uuid4().hex}.tmp")
    tmp.write_text(json.dumps(value, ensure_ascii=False, sort_keys=True, indent=1) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def label_key(collection: str, item: dict) -> str | None:
    """Labels are unique per collection; records are unique per (type, label)."""
    label = item.get("label")
    if not label:
        return None
    return f"{item.get('type')}:{label}" if collection == "records" else label


class Transaction:
    def __init__(self, store: "InquiryStore", inquiry_id: str, actor: str):
        self.store, self.inquiry_id, self.actor = store, inquiry_id, actor
        self.path = store.path(inquiry_id)
        self.meta = read_json(self.path / "inquiry.json")
        self._data: dict[str, dict] = {}
        self._dirty: set[str] = set()
        self._meta_dirty = False
        self.events: list[dict] = []

    # ---- reading ---------------------------------------------------------------
    def items(self, collection: str) -> dict[str, dict]:
        if collection not in COLLECTIONS:
            raise ValueError(f"unknown collection {collection}")
        if collection not in self._data:
            self._data[collection] = read_json(self.path / f"{collection}.json", {})
        return self._data[collection]

    def resolve(self, collection: str, ref: str) -> str:
        """Accept an id, a label, or for records '<type>:<label>'."""
        items = self.items(collection)
        if ref in items:
            return ref
        for key, item in items.items():
            if label_key(collection, item) == ref or (collection != "records" and item.get("label") == ref):
                return key
        if collection == "records":
            hits = [k for k, it in items.items() if it.get("label") == ref]
            if len(hits) == 1:
                return hits[0]
            if len(hits) > 1:
                raise ValueError(f"record label {ref} is ambiguous; use '<type>:{ref}'")
        raise NotFound(f"{collection}: {ref}")

    # ---- writing ---------------------------------------------------------------
    def _event(self, action: str, collection: str, key: str, before: Any, after: Any, note: str = "") -> None:
        self.events.append({"at": now(), "actor": self.actor, "action": action, "collection": collection, "key": key,
                            "before_digest": digest(before) if before is not None else None,
                            "after_digest": digest(after) if after is not None else None, "note": note})

    def add(self, collection: str, item: dict, note: str = "") -> str:
        items = self.items(collection)
        lk = label_key(collection, item)
        if lk is not None and any(label_key(collection, other) == lk for other in items.values()):
            raise ValueError(f"{collection}: label {lk} already exists")
        key = new_id(ID_PREFIX[collection])
        stamp = now()
        item = {**item, "id": key, "created_at": stamp, "updated_at": stamp, "created_by": self.actor}
        item.setdefault("review", Review().model_dump())
        items[key] = item
        self._dirty.add(collection)
        self._event("create", collection, key, None, item, note)
        return key

    def update(self, collection: str, ref: str, changes: dict, note: str = "") -> dict:
        key = self.resolve(collection, ref)
        before = self.items(collection)[key]
        after = {**before, **{k: v for k, v in changes.items() if v is not None}, "updated_at": now()}
        lk = label_key(collection, after)
        if lk is not None and any(k != key and label_key(collection, o) == lk for k, o in self.items(collection).items()):
            raise ValueError(f"{collection}: label {lk} already exists")
        self.items(collection)[key] = after
        self._dirty.add(collection)
        self._event("update", collection, key, before, after, note)
        if collection == "records" and (before.get("fields") != after.get("fields")
                                        or before.get("provenance") != after.get("provenance")):
            self._mark_stale(key)
        return after

    def _mark_stale(self, record_id: str) -> None:
        """A check run whose inputs changed is out of date until it is re-run."""
        runs = self.items("check_runs")
        for run_id, run in runs.items():
            if record_id in run.get("input_ids", []) and not run.get("stale"):
                runs[run_id] = {**run, "stale": True, "updated_at": now()}
                self._dirty.add("check_runs")
                self._event("stale", "check_runs", run_id, run, runs[run_id], f"input {record_id} changed")

    def delete(self, collection: str, ref: str, note: str = "") -> None:
        key = self.resolve(collection, ref)
        before = self.items(collection).pop(key)
        self._dirty.add(collection)
        self._event("delete", collection, key, before, None, note)

    def review(self, collection: str, ref: str, status: str, note: str = "") -> dict:
        key = self.resolve(collection, ref)
        item = self.items(collection)[key]
        current = item.get("review", {}).get("status", "draft")
        check_transition(current, status, note)
        review = Review(status=status, by=self.actor, at=now(), note=note).model_dump()
        return self.update(collection, key, {"review": review}, note=f"review {current} -> {status}")

    def set_meta(self, changes: dict) -> None:
        before = dict(self.meta)
        self.meta.update({k: v for k, v in changes.items() if v is not None})
        self._meta_dirty = True
        self._event("update", "inquiry", self.inquiry_id, before, self.meta)

    def commit(self) -> None:
        if not self._dirty and not self._meta_dirty:
            return
        for collection in self._dirty:
            write_json(self.path / f"{collection}.json", self._data[collection])
        self.meta["revision"] = int(self.meta.get("revision", 0)) + 1
        self.meta["updated_at"] = now()
        write_json(self.path / "inquiry.json", self.meta)
        with (self.path / "events.jsonl").open("a", encoding="utf-8") as fh:
            for e in self.events:
                fh.write(canonical({**e, "revision": self.meta["revision"]}) + "\n")


class InquiryStore:
    def __init__(self, root: Path | str, organization: str = "workbench"):
        self.root = Path(root) / hashlib.sha256(organization.encode()).hexdigest()[:32]
        self.root.mkdir(parents=True, exist_ok=True)

    # ---- locking and paths -----------------------------------------------------
    @contextmanager
    def _lock(self, path: Path) -> Iterator[None]:
        path.mkdir(parents=True, exist_ok=True)
        with (path / ".lock").open("a") as handle:
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
            try:
                yield
            finally:
                fcntl.flock(handle.fileno(), fcntl.LOCK_UN)

    def path(self, inquiry_id: str) -> Path:
        if not ID_PATTERN.match(inquiry_id) or not inquiry_id.startswith("inq_"):
            raise NotFound(inquiry_id)
        path = self.root / inquiry_id
        if not (path / "inquiry.json").is_file():
            raise NotFound(inquiry_id)
        return path

    def resolve(self, ref: str) -> str:
        if ref.startswith("inq_"):
            self.path(ref)
            return ref
        inquiry_id = read_json(self.root / "labels.json", {}).get(ref)
        if not inquiry_id:
            raise NotFound(ref)
        self.path(inquiry_id)
        return inquiry_id

    # ---- inquiries -------------------------------------------------------------
    def create(self, meta: dict, actor: str, idempotency_key: str | None = None) -> dict:
        with self._lock(self.root):
            if idempotency_key:
                existing = read_json(self.root / "idempotency.json", {}).get(idempotency_key)
                if existing:
                    return self.get(existing)
            labels = read_json(self.root / "labels.json", {})
            if meta["label"] in labels:
                raise ValueError(f"an inquiry labelled {meta['label']} already exists")
            inquiry_id = new_id("inq")
            stamp = now()
            record = {**meta, "inquiry_id": inquiry_id, "status": "active", "revision": 1,
                      "created_at": stamp, "updated_at": stamp, "created_by": actor,
                      "contract": "research-inquiry/1"}
            if record.get("visibility") == "link":
                record["link_key"] = uuid.uuid4().hex
            write_json(self.root / inquiry_id / "inquiry.json", record)
            labels[meta["label"]] = inquiry_id
            write_json(self.root / "labels.json", labels)
            if idempotency_key:
                index = read_json(self.root / "idempotency.json", {})
                index[idempotency_key] = inquiry_id
                write_json(self.root / "idempotency.json", index)
            with (self.root / inquiry_id / "events.jsonl").open("a", encoding="utf-8") as fh:
                fh.write(canonical({"at": stamp, "actor": actor, "action": "create", "collection": "inquiry",
                                    "key": inquiry_id, "revision": 1}) + "\n")
            return record

    def get(self, ref: str) -> dict:
        return read_json(self.path(self.resolve(ref)) / "inquiry.json")

    def list(self) -> list[dict]:
        out = []
        for inquiry_id in read_json(self.root / "labels.json", {}).values():
            try:
                out.append(read_json(self.path(inquiry_id) / "inquiry.json"))
            except NotFound:
                continue
        return sorted(out, key=lambda m: m.get("created_at", ""))

    def items(self, ref: str, collection: str) -> dict[str, dict]:
        if collection not in COLLECTIONS:
            raise ValueError(f"unknown collection {collection}")
        return read_json(self.path(self.resolve(ref)) / f"{collection}.json", {})

    @contextmanager
    def transaction(self, ref: str, actor: str, expected_revision: int | None = None) -> Iterator[Transaction]:
        inquiry_id = self.resolve(ref)
        path = self.path(inquiry_id)
        with self._lock(path):
            tx = Transaction(self, inquiry_id, actor)
            if expected_revision is not None and int(tx.meta.get("revision", 0)) != int(expected_revision):
                raise RevisionConflict(f"revision is {tx.meta.get('revision')}, not {expected_revision}")
            yield tx
            tx.commit()

    def events(self, ref: str, limit: int = 200) -> list[dict]:
        path = self.path(self.resolve(ref)) / "events.jsonl"
        if not path.exists():
            return []
        lines = path.read_text(encoding="utf-8").splitlines()
        return [json.loads(line) for line in lines[-limit:]]

    # ---- releases --------------------------------------------------------------
    def save_release(self, ref: str, view: dict, actor: str, include_drafts: bool) -> dict:
        inquiry_id = self.resolve(ref)
        path = self.path(inquiry_id)
        with self._lock(path):
            content_digest = digest({k: v for k, v in view.items() if k not in ("generated_at", "release")})
            latest = read_json(path / "releases" / "latest.json")
            if latest and latest.get("digest") == content_digest:
                return latest
            release_id = new_id("rel")
            meta = {"release_id": release_id, "created_at": now(), "created_by": actor, "digest": content_digest,
                    "include_drafts": include_drafts, "counts": view.get("counts", {})}
            view = {**view, "release": meta}
            write_json(path / "releases" / release_id / "snapshot.json", view)
            write_json(path / "releases" / "latest.json", meta)
            return meta

    def release_view(self, ref: str, release_id: str = "latest") -> dict:
        path = self.path(self.resolve(ref))
        if release_id == "latest":
            latest = read_json(path / "releases" / "latest.json")
            if not latest:
                raise NotFound("no release yet")
            release_id = latest["release_id"]
        if not ID_PATTERN.match(release_id) or not release_id.startswith("rel_"):
            raise NotFound(release_id)
        snap = read_json(path / "releases" / release_id / "snapshot.json")
        if snap is None:
            raise NotFound(release_id)
        return snap
