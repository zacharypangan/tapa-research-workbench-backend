"""Join a confirmatory (replication) inquiry and the exploratory inquiry built on it into one inquiry.

The integrated inquiry copies both inputs from the same store. Neither input is written. Every copied item
keeps `derived_from` (input label, input id, input revision, original item id), so each statement can be
traced to the inquiry it came from. On top of the copies it adds two kinds of bridge:

- each exploratory question `depends_on` the findings it was drawn from;
- each finding whose data includes a record read against its cited source gets that reading linked as a
  caveat, with the verdict in the note (only concluded readings: supports or differs).

Nothing is reviewed, accepted or released here. See docs/turmeric/integrated/PLAN.md.
"""
from __future__ import annotations

from typing import Any

from .models import InquiryCreate
from .store import COLLECTIONS, InquiryStore, digest, label_key

TITLE = "Turmeric and taro in Micronesia: the findings, their sources and the questions they leave open"
QUESTION = ("What do Kikusawa (2010), the 2009 slides and Kikusawa & Reid (2007) establish about turmeric, "
            "Alocasia and Cyrtosperma, how far does each finding rest on checked sources, and which questions "
            "do the findings leave open?")
NOTICE = ("Integrated working inquiry. The findings are the documents' own, as transcribed; the questions and "
          "candidate explanations are drafts. Source readings are provisional, a matching reading does not "
          "establish cognacy, and citing papers are not independent observations. Nothing here is reviewed.")
CONCLUDED = ("supports", "differs")
DATA_ROLES = ("data", "key_example", "premise")
AGENDA_KINDS = ("sub_question", "hypothesis")


def _record_key(rec: dict) -> str:
    return label_key("records", rec) or rec["id"]


def _stamp(item: dict, source: dict, role: str) -> dict:
    """A copy without store-managed fields, marked with where it came from."""
    copy = {k: v for k, v in item.items() if k not in ("id", "created_at", "updated_at", "created_by")}
    copy["derived_from"] = {"role": role, "inquiry": source["label"], "inquiry_id": source["inquiry_id"],
                            "revision": source.get("revision"), "id": item["id"],
                            "created_by": item.get("created_by"), "created_at": item.get("created_at")}
    return copy


def _consistency(rep: dict[str, dict], exp: dict[str, dict]) -> list[str]:
    """The exploration copied the same package; refuse if a shared claim or record now differs."""
    problems = []
    rep_claims = {c["label"]: c for c in rep["claims"].values()}
    for c in exp["claims"].values():
        twin = rep_claims.get(c["label"])
        if twin and twin["statement"] != c["statement"]:
            problems.append(f"claim {c['label']}: statements differ")
    rep_records = {_record_key(r): r for r in rep["records"].values()}
    for r in exp["records"].values():
        twin = rep_records.get(_record_key(r))
        if twin and twin.get("fields") != r.get("fields"):
            problems.append(f"record {_record_key(r)}: fields differ")
    return problems


def build_integrated(store: InquiryStore, replication: str, exploration: str, *, label: str = "turmeric-integrated",
                     visibility: str = "private", actor: str = "cli-integrate") -> dict[str, Any]:
    rep_meta, exp_meta = store.get(replication), store.get(exploration)
    if rep_meta.get("type") != "replicate" or exp_meta.get("type") != "explore":
        raise ValueError("expected a replication inquiry and an exploratory inquiry")
    rep = {c: store.items(replication, c) for c in COLLECTIONS}
    exp = {c: store.items(exploration, c) for c in COLLECTIONS}
    # Both inputs must still be at the revision that was read.
    if store.get(replication)["revision"] != rep_meta["revision"] or store.get(exploration)["revision"] != exp_meta["revision"]:
        raise ValueError("an input inquiry changed while it was being read; run the integration again")
    problems = _consistency(rep, exp)
    if problems:
        raise ValueError("the inputs disagree: " + "; ".join(problems[:10]))

    rep_claim_labels = {c["label"] for c in rep["claims"].values()}
    agenda = {cid: c for cid, c in exp["claims"].items() if c["label"] not in rep_claim_labels}
    if any((c.get("origin") or {}).get("kind") not in AGENDA_KINDS for c in agenda.values()):
        raise ValueError("the exploration has claims that are neither paper claims nor agenda items")

    rep_pres, exp_pres = rep_meta.get("presentation", {}), exp_meta.get("presentation", {})
    rep_sections = {s["id"] for s in rep_pres.get("sections", [])}
    sections = rep_pres.get("sections", []) + [s for s in exp_pres.get("sections", []) if s["id"] not in rep_sections]
    inputs = [{"role": role, "label": m["label"], "inquiry_id": m["inquiry_id"], "revision": m["revision"],
               "type": m["type"], "digests": {c: digest(data[c]) for c in COLLECTIONS}}
              for role, m, data in (("confirmatory", rep_meta, rep), ("exploratory", exp_meta, exp))]
    meta = InquiryCreate(label=label, title=TITLE, type="question", question=QUESTION, visibility=visibility,
                         scope=rep_meta.get("scope", ""), pack=rep_meta.get("pack", "linguistics/1"),
                         presentation={**rep_pres, "notice": NOTICE, "sections": sections}).model_dump()
    created = store.create({**meta, "integration": {"version": 1, "inputs": inputs,
                            "policy": "All items stay drafts; no automatic review, acceptance or release. "
                                      "Source independence is not established."}}, actor)
    ref = created["inquiry_id"]

    counts = {"claims": 0, "records": 0, "links": 0, "check_runs": 0, "requirements": 0, "source_checks": 0,
              "question_bridges": 0, "reading_bridges": 0}
    with store.transaction(ref, actor) as tx:
        claim_id: dict[str, str] = {}     # input claim id -> new id (both inputs)
        record_id: dict[str, str] = {}    # input record id -> new id (both inputs)
        run_id: dict[str, str] = {}
        req_id: dict[str, str] = {}
        by_key: dict[str, str] = {}       # record type:label -> new id

        def remap_claims(ids: list[str]) -> list[str]:
            # Imported paper claims refer to each other by label, agenda claims by id.
            return [claim_id.get(i, i) for i in ids]

        # 1. The confirmatory inquiry, whole.
        for old, rec in rep["records"].items():
            record_id[old] = by_key[_record_key(rec)] = tx.add("records", _stamp(rec, rep_meta, "confirmatory"))
            counts["records"] += 1
        for old, c in rep["claims"].items():
            claim_id[old] = tx.add("claims", _stamp(c, rep_meta, "confirmatory"))
            counts["claims"] += 1
        for old, c in rep["claims"].items():
            tx.update("claims", claim_id[old], {"depends_on": remap_claims(c.get("depends_on", [])),
                                                "competes_with": remap_claims(c.get("competes_with", []))})
        for old, run in rep["check_runs"].items():
            copy = _stamp(run, rep_meta, "confirmatory")
            copy["claim_id"] = claim_id.get(run.get("claim_id"), run.get("claim_id"))
            if "input_ids" in run:
                copy["input_ids"] = [record_id.get(i, i) for i in run["input_ids"]]
            run_id[old] = tx.add("check_runs", copy)
            counts["check_runs"] += 1
        for old, req in rep["requirements"].items():
            req_id[old] = tx.add("requirements", {**_stamp(req, rep_meta, "confirmatory"), "claim_id": claim_id[req["claim_id"]]})
            counts["requirements"] += 1
        targets = {"record": record_id, "check_run": run_id, "requirement": req_id}
        for link in rep["links"].values():
            tx.add("links", {**_stamp(link, rep_meta, "confirmatory"), "claim_id": claim_id[link["claim_id"]],
                             "target_id": targets[link["target_kind"]][link["target_id"]]})
            counts["links"] += 1
        for sc in rep["source_checks"].values():
            tx.add("source_checks", {**_stamp(sc, rep_meta, "confirmatory"), "record_id": record_id[sc["record_id"]]})
            counts["source_checks"] += 1

        # 2. What the exploration adds: agenda claims, its own records, needs, links and source checks.
        exp_claim_by_label = {c["label"]: cid for cid, c in exp["claims"].items()}
        rep_claim_by_label = {c["label"]: cid for cid, c in rep["claims"].items()}
        for label_, cid in exp_claim_by_label.items():
            if label_ in rep_claim_by_label:
                claim_id[cid] = claim_id[rep_claim_by_label[label_]]
        for old, rec in exp["records"].items():
            key = _record_key(rec)
            if key in by_key:
                record_id[old] = by_key[key]
            else:
                record_id[old] = by_key[key] = tx.add("records", _stamp(rec, exp_meta, "exploratory"))
                counts["records"] += 1
        exp_run_by_label = {r["label"]: rid for rid, r in exp["check_runs"].items()}
        rep_run_by_label = {r["label"]: rid for rid, r in rep["check_runs"].items()}
        for lab, rid in exp_run_by_label.items():
            if lab in rep_run_by_label:
                run_id[rid] = run_id[rep_run_by_label[lab]]
        for old, c in agenda.items():
            claim_id[old] = tx.add("claims", _stamp(c, exp_meta, "exploratory"))
            counts["claims"] += 1
        for old, c in agenda.items():
            origin = dict(c.get("origin") or {})
            if origin.get("question_id"):
                origin["question_id"] = claim_id.get(origin["question_id"], origin["question_id"])
            depends = remap_claims(c.get("depends_on", []))
            found: list[str] = []
            if origin.get("kind") == "sub_question":
                # Bridge: the question builds on the findings it was drawn from.
                found = [claim_id[rep_claim_by_label[b]] for b in (origin.get("source_lineage") or {}).get("baseline_findings", [])
                         if b in rep_claim_by_label]
                depends += [f for f in found if f not in depends]
                counts["question_bridges"] += len(found)
            tx.update("claims", claim_id[old], {"origin": origin, "depends_on": depends,
                                                "competes_with": remap_claims(c.get("competes_with", []))},
                      note="integration: question linked to the findings it was drawn from" if found else "")
        for old, req in exp["requirements"].items():
            if req["claim_id"] in agenda:
                req_id[old] = tx.add("requirements", {**_stamp(req, exp_meta, "exploratory"), "claim_id": claim_id[req["claim_id"]]})
                counts["requirements"] += 1
        for link in exp["links"].values():
            if link["claim_id"] not in agenda:
                continue  # baseline links are the confirmatory inquiry's own
            target = targets[link["target_kind"]].get(link["target_id"])
            if target is None:
                raise ValueError(f"exploration link {link['id']} points to an item that was not copied")
            tx.add("links", {**_stamp(link, exp_meta, "exploratory"), "claim_id": claim_id[link["claim_id"]], "target_id": target})
            counts["links"] += 1
        readings = {r.get("label"): rid for rid, r in tx.items("records").items() if r.get("type") == "fact"}
        new_checks = []
        for sc in sorted(exp["source_checks"].values(), key=lambda x: (x.get("created_at", ""), x["label"])):
            copy = {**_stamp(sc, exp_meta, "exploratory"), "record_id": record_id[sc["record_id"]]}
            tx.add("source_checks", copy)
            new_checks.append(copy)
            counts["source_checks"] += 1

        # 3. Bridge: a concluded source reading is shown on the findings whose data it checked.
        links_now = list(tx.items("links").values())
        uses: dict[str, list[str]] = {}
        findings = {claim_id[c] for c in rep["claims"]}
        for lk in links_now:
            if lk["target_kind"] == "record" and lk.get("role") in DATA_ROLES and lk["claim_id"] in findings:
                uses.setdefault(lk["target_id"], []).append(lk["claim_id"])
        linked = {(lk["claim_id"], lk["target_id"]) for lk in links_now}
        for sc in new_checks:
            reading = readings.get(sc.get("source_reading_label") or "")
            if sc.get("verdict") not in CONCLUDED or not reading:
                continue
            checked = tx.items("records")[sc["record_id"]]
            source = (sc.get("source") or {}).get("name") or "the cited source"
            for cid in uses.get(sc["record_id"], []):
                if (cid, reading) in linked:
                    continue
                order = 1 + max((lk.get("order", 0) for lk in tx.items("links").values() if lk["claim_id"] == cid), default=-1)
                tx.add("links", {"claim_id": cid, "target_kind": "record", "target_id": reading, "role": "caveat",
                                 "order": order, "derived_from": {"role": "integration", "source_check": sc["label"]},
                                 "note": f"Source reading of {checked['label']} against {source}: {sc['verdict']} "
                                         f"({sc['label']}). Provisional; made in the exploratory inquiry. A matching "
                                         "reading does not establish cognacy or source independence."})
                linked.add((cid, reading))
                counts["reading_bridges"] += 1
        tx.set_meta({"integration": {**tx.meta["integration"], "counts": counts}})
    return {"inquiry": store.get(ref), "counts": counts, "release_created": False}
