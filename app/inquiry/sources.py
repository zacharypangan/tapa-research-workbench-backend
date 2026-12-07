"""Source checks against open databases (contract research-inquiry/1, SourceCheck).

One path, end to end: build a query from an evidence record -> ask the database -> list candidates with
their URL and access date -> propose a comparison -> the researcher saves a source check (draft) -> review.
Nothing here edits evidence records: a source check sits beside the record it checks, so a lookup never
resets a record's review. When a database cannot be reached, the same save works by hand.

Adapters read the open CLLD web apps (CC BY 4.0: the ACD and Glottolog) through their DataTables JSON. Requests are rate-limited
per host, respect robots.txt and are cached on the volume with the URL and fetch date; only short snippets
are kept.
"""
from __future__ import annotations

import hashlib
import json
import math
import re
import threading
import time
import unicodedata
import urllib.parse
import urllib.request
import urllib.robotparser
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

USER_AGENT = "research-workbench/1 (open-database source checks; low volume)"
SNIPPET_MAX = 300
SUBSCRIPTS = str.maketrans("", "", "₀₁₂₃₄₅₆₇₈₉")


class SourceUnavailable(RuntimeError):
    """The database did not answer; the researcher can still record the check by hand."""


def now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


# ---- fetching ---------------------------------------------------------------------------------------------
class Fetcher:
    """GET JSON with a per-host pause, robots.txt check and a file cache (URL + fetch date)."""

    def __init__(self, cache_dir: Path | None = None, min_interval: float = 1.0, ttl: float = 7 * 86400,
                 timeout: float = 15.0):
        self.cache_dir, self.min_interval, self.ttl, self.timeout = cache_dir, min_interval, ttl, timeout
        self._lock = threading.Lock()
        self._last: dict[str, float] = {}
        self._robots: dict[str, urllib.robotparser.RobotFileParser | None] = {}

    def _cache_path(self, url: str) -> Path | None:
        if self.cache_dir is None:
            return None
        return self.cache_dir / f"{hashlib.sha256(url.encode()).hexdigest()[:40]}.json"

    def _allowed(self, url: str) -> bool:
        parts = urllib.parse.urlsplit(url)
        host = f"{parts.scheme}://{parts.netloc}"
        if host not in self._robots:
            rp = urllib.robotparser.RobotFileParser(host + "/robots.txt")
            try:
                req = urllib.request.Request(host + "/robots.txt", headers={"User-Agent": USER_AGENT})
                with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                    rp.parse(resp.read().decode("utf-8", "replace").splitlines())
            except Exception:
                rp = None  # no robots.txt reachable: treat as allowed, as crawlers do
            self._robots[host] = rp
        rp = self._robots[host]
        return rp is None or rp.can_fetch(USER_AGENT, url)

    def get_json(self, url: str, headers: dict[str, str] | None = None) -> tuple[Any, str, bool]:
        """Return (data, fetched_at, from_cache)."""
        return self._get(url, {"Accept": "application/json", **(headers or {})}, json.loads)

    def get_text(self, url: str, headers: dict[str, str] | None = None) -> tuple[str, str, bool]:
        """An HTML page as text, with the same pause, robots.txt check and cache. Returns (text, fetched_at, from_cache)."""
        return self._get(url, {"Accept": "text/html", **(headers or {})}, lambda body: body)

    def _get(self, url: str, headers: dict[str, str], decode) -> tuple[Any, str, bool]:
        path = self._cache_path(url)
        if path is not None and path.is_file():
            try:
                cached = json.loads(path.read_text(encoding="utf-8"))
                age = time.time() - datetime.fromisoformat(cached["fetched_at"]).timestamp()
                if age < self.ttl:
                    return cached["data"], cached["fetched_at"], True
            except (ValueError, KeyError, OSError):
                pass
        if not self._allowed(url):
            raise SourceUnavailable(f"robots.txt does not allow {url}")
        host = urllib.parse.urlsplit(url).netloc
        with self._lock:
            wait = self.min_interval - (time.monotonic() - self._last.get(host, 0.0))
            if wait > 0:
                time.sleep(wait)
            self._last[host] = time.monotonic()
        req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, **headers})
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                data = decode(resp.read().decode("utf-8"))
        except Exception as exc:  # network error, HTTP error or a non-JSON page
            raise SourceUnavailable(f"{host} did not answer ({type(exc).__name__})") from exc
        fetched_at = now_iso()
        if path is not None:
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp = path.with_suffix(".tmp")
            tmp.write_text(json.dumps({"url": url, "fetched_at": fetched_at, "data": data}, ensure_ascii=False),
                           encoding="utf-8")
            tmp.replace(path)
        return data, fetched_at, False


# ---- comparing --------------------------------------------------------------------------------------------
def strip_marks(text: str) -> str:
    decomposed = unicodedata.normalize("NFD", text)
    return unicodedata.normalize("NFC", "".join(c for c in decomposed if not unicodedata.combining(c)))


def base_form(form: str) -> str:
    """'*kúnij' -> 'kúnij'; '*tamu₂' -> 'tamu'; '(*kape)' -> 'kape'. Keeps accents (compared separately)."""
    core = form.translate(SUBSCRIPTS).replace("*", "").strip()
    if core.startswith("(") and core.endswith(")") and "(" not in core[1:-1]:
        core = core[1:-1].strip()
    return core


def form_variants(form: str) -> list[str]:
    """Spell out optional segments: '*(y)aŋo' -> ['yaŋo', 'aŋo']; '*deŋ(w)a' -> ['deŋwa', 'deŋa']."""
    core = base_form(form)
    if not core or core in {"-", "—"}:
        return []
    variants = [re.sub(r"[()]", "", core), re.sub(r"\([^)]*\)", "", core)]
    return [v for i, v in enumerate(variants) if v and v not in variants[:i]]


PROTO_NAMES = {
    "PAN": "Proto-Austronesian", "PMP": "Proto-Malayo-Polynesian", "PWMP": "Proto-Western Malayo-Polynesian",
    "PPH": "Proto-Philippines", "PCEMP": "Proto-Central-Eastern Malayo-Polynesian",
    "PCMP": "Proto-Central Malayo-Polynesian", "PEMP": "Proto-Eastern Malayo-Polynesian",
    "PSHWNG": "Proto-South Halmahera-West New Guinea", "POC": "Proto-Oceanic",
}


def proto_key(name: str) -> str:
    """'Proto-Malayo-Polynesian (questioned)' and 'PMP' -> 'malayopolynesian'."""
    name = PROTO_NAMES.get(name.strip().upper(), name)
    name = re.sub(r"\([^)]*\)", "", name).lower()
    return re.sub(r"[^a-z]", "", name.replace("proto", "", 1))


def compare(fields: dict[str, Any], candidate: dict[str, Any], source_name: str) -> dict[str, Any]:
    """A proposed comparison. It states what differs; the researcher decides the verdict on saving."""
    printed, found = base_form(str(fields.get("form", ""))), base_form(candidate.get("form", ""))
    variants = form_variants(str(fields.get("form", "")))
    if printed == found or found in variants:
        form = "same"
    elif strip_marks(found) in {strip_marks(v) for v in variants}:
        form = "same_except_marks"
    else:
        form = "different"
    ours, theirs = str(fields.get("protolanguage", "")).strip(), candidate.get("protolanguage_name", "")
    level = "not_stated" if not ours else ("same" if proto_key(ours) == proto_key(theirs) else "different")
    keyword = meaning_keyword(fields)
    their_meaning = candidate.get("meaning", "")
    meaning = "not_stated" if not keyword else ("same" if keyword in their_meaning.lower() else "different")
    abbr = candidate.get("protolanguage", "")
    if form == "different":
        detail = f"{source_name} gives {abbr} *{found} ('{their_meaning}') where the record has *{printed or '(no form)'}."
    else:
        detail = (f"{source_name} gives the same form, *{found}." if form == "same" else
                  f"Same form apart from accent or diacritic marks: the record has *{printed}, {source_name} has *{found}.")
        if level == "different":
            detail += f" Level differs: the record says {ours}; {source_name} reconstructs it for {theirs}."
        elif level == "not_stated":
            detail += f" The record names no proto-language; {source_name} has {theirs}."
        if meaning == "different":
            detail += f" Meaning differs ({source_name}: '{their_meaning}'), so this may be a homonym."
    verdict = "supports" if "different" not in (form, level, meaning) else "differs"
    return {"form": form, "level": level, "meaning": meaning, "verdict": verdict, "detail": detail}


# ---- adapters ---------------------------------------------------------------------------------------------
STOP_WORDS = {"wild", "plant", "kind", "type", "species", "used", "with", "from", "that", "this", "sp"}


def meaning_keyword(fields: dict[str, Any]) -> str:
    text = str(fields.get("meaning") or fields.get("gloss") or fields.get("concept") or "")
    words = [w.lower() for w in re.findall(r"[A-Za-z]{4,}", text)]
    return next((w for w in words if w not in STOP_WORDS), "")


def _cell_text(html: str) -> str:
    return re.sub(r"<[^>]+>", "", html).strip()


class ACD:
    id = "acd"
    name = "ACD"
    title = "Austronesian Comparative Dictionary"
    kind = "database"
    base = "https://acd.clld.org"
    license = "CC BY 4.0"
    record_types = ("reconstruction",)
    help = "Looks up proto-forms by form and by meaning. ACD covers PAN to POC; lower Oceanic levels are in POLLEX."

    query_fields = ({"key": "form", "label": "Form to search", "hint": "Blank uses the record's form."},
                    {"key": "meaning", "label": "Meaning to search", "hint": "One word works best."})

    def describe(self) -> dict[str, Any]:
        return {"id": self.id, "name": self.name, "title": self.title, "kind": self.kind, "url": self.base,
                "license": self.license, "record_types": list(self.record_types), "help": self.help,
                "query_fields": [dict(f) for f in self.query_fields]}

    def default_query(self, fields: dict[str, Any]) -> dict[str, str]:
        variants = form_variants(str(fields.get("form", "")))
        # The ACD search matches substrings and treats accented letters as different, so search the bare shortest variant.
        return {"form": strip_marks(variants[-1]) if variants else "", "meaning": meaning_keyword(fields)}

    def _search(self, fetcher: Fetcher, column: int, term: str, limit: int) -> tuple[list[dict], str, str, bool]:
        params = {"sEcho": "1", "iDisplayStart": "0", "iDisplayLength": str(limit), f"sSearch_{column}": term}
        url = f"{self.base}/cognatesets?{urllib.parse.urlencode(params)}"
        data, fetched_at, cached = fetcher.get_json(url, {"X-Requested-With": "XMLHttpRequest"})
        rows = []
        for row in (data or {}).get("aaData", []):
            if len(row) < 4:
                continue
            href = re.search(r'href="([^"]+)"', row[1] or "")
            link = href.group(1) if href else ""
            if link and not link.startswith(self.base + "/"):
                continue  # only keep links back into the ACD itself
            abbr = _cell_text(row[0])
            rows.append({"source_id": f"acd:{link.rsplit('/', 1)[-1]}" if link else "", "url": link,
                         "protolanguage": abbr, "protolanguage_name": PROTO_NAMES.get(abbr.upper(), abbr),
                         "form": _cell_text(row[1]), "meaning": _cell_text(row[3])[:SNIPPET_MAX]})
        return rows, url, fetched_at, cached

    def lookup(self, fields: dict[str, Any], fetcher: Fetcher, query: dict[str, str] | None = None) -> dict[str, Any]:
        q = {**self.default_query(fields), **{k: v.strip() for k, v in (query or {}).items() if isinstance(v, str)}}
        if not q.get("form") and not q.get("meaning"):
            raise ValueError("Give a form or a meaning to look up")
        requests, by_id = [], {}
        for column, key in ((1, "form"), (3, "meaning")):
            if not q.get(key):
                continue
            rows, url, fetched_at, cached = self._search(fetcher, column, q[key], 25)
            requests.append({"url": url, "fetched_at": fetched_at, "from_cache": cached, "matches": len(rows)})
            for row in rows:
                entry = by_id.setdefault(row["source_id"] or row["url"] or row["form"], {**row, "matched_by": []})
                entry["matched_by"].append(key)
        wanted = {strip_marks(v) for v in form_variants(q.get("form", ""))}
        candidates = []
        for c in by_id.values():
            exact = strip_marks(base_form(c["form"])) in wanted
            # A form hit is only a substring match; keep it when the form is the same or the meaning also matched.
            if "meaning" in c["matched_by"] or exact:
                candidates.append({**c, "comparison": compare(fields, c, self.name), "exact_form": exact})
        candidates.sort(key=lambda c: (not c["exact_form"], c["comparison"]["verdict"] != "supports", c["form"]))
        return {"adapter": self.describe(), "query": q, "requests": requests, "candidates": candidates[:12],
                "accessed_at": max((r["fetched_at"] for r in requests), default=now_iso())}


def _name_key(name: str) -> str:
    return re.sub(r"[^a-z]", "", strip_marks(name).lower())


def _km(a: tuple[float, float], b: tuple[float, float]) -> float:
    (la1, lo1), (la2, lo2) = (tuple(map(math.radians, p)) for p in (a, b))
    h = math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2
    return 2 * 6371.0 * math.asin(math.sqrt(h))


def _point(lat: Any, lon: Any) -> tuple[float, float] | None:
    try:
        return float(lat), float(lon)
    except (TypeError, ValueError):
        return None


NEAR_KM = 250.0


def compare_language(fields: dict[str, Any], candidate: dict[str, Any]) -> dict[str, Any]:
    """Name and location of a language record against a Glottolog languoid. A proposal: the researcher decides."""
    ours = str(fields.get("matched") or fields.get("name") or "").strip()
    theirs = candidate.get("name", "")
    a, b = _name_key(re.sub(r"\([^)]*\)", "", ours)), _name_key(theirs)
    name = "same" if a and a == b else ("partial" if a and b and (a in b or b in a) else "different")
    here, there = _point(fields.get("lat"), fields.get("lon")), _point(candidate.get("latitude"), candidate.get("longitude"))
    km = round(_km(here, there)) if here and there else None
    location = "not_stated" if km is None else ("near" if km <= NEAR_KM else "far")
    detail = f"Glottolog has {theirs} [{candidate.get('glottocode', '')}]"
    detail += f" in {candidate['family']}." if candidate.get("family") else "."
    if name != "same":
        detail += f" The record names {ours or '(no name)'}."
    if km is not None:
        detail += f" Its point is {km} km from the record's point" + (" (more than %d km)." % NEAR_KM if location == "far" else ".")
    verdict = "supports" if name in ("same", "partial") and location != "far" else "differs"
    return {"name": name, "location": location, "distance_km": km, "verdict": verdict, "detail": detail}


class Glottolog:
    id = "glottolog"
    name = "Glottolog"
    title = "Glottolog"
    kind = "database"
    base = "https://glottolog.org"
    license = "CC BY 4.0"
    record_types = ("language_ref",)
    help = ("Looks up a language by name and lists Glottolog languages with their Glottocode, family and point. "
            "Glottolog lists languages, not islands: a place record is checked through the language it names.")
    query_fields = ({"key": "name", "label": "Language to search", "hint": "Blank uses the record's language name."},)

    def describe(self) -> dict[str, Any]:
        return {"id": self.id, "name": self.name, "title": self.title, "kind": self.kind, "url": self.base,
                "license": self.license, "record_types": list(self.record_types), "help": self.help,
                "query_fields": [dict(f) for f in self.query_fields]}

    def default_query(self, fields: dict[str, Any]) -> dict[str, str]:
        name = str(fields.get("matched") or fields.get("name") or fields.get("language") or "")
        return {"name": re.sub(r"\s*\([^)]*\)", "", name).strip()}   # 'Ulithian (Fais dialect)' -> 'Ulithian'

    def lookup(self, fields: dict[str, Any], fetcher: Fetcher, query: dict[str, str] | None = None) -> dict[str, Any]:
        q = {**self.default_query(fields), **{k: v.strip() for k, v in (query or {}).items() if isinstance(v, str)}}
        if not q.get("name"):
            raise ValueError("Give a language name to look up")
        params = {"sEcho": "1", "iDisplayStart": "0", "iDisplayLength": "25", "sSearch_1": q["name"]}
        url = f"{self.base}/glottolog/language?{urllib.parse.urlencode(params)}"
        data, fetched_at, cached = fetcher.get_json(url, {"X-Requested-With": "XMLHttpRequest"})
        candidates = []
        for row in (data or {}).get("aaData", []):
            if len(row) < 8 or not re.fullmatch(r"[a-z0-9]{4}[0-9]{4}", str(row[0])):
                continue
            code, lname, family = str(row[0]), _cell_text(str(row[1])), _cell_text(str(row[2]))
            c = {"source_id": f"glottolog:{code}", "url": f"{self.base}/resource/languoid/id/{code}",
                 "glottocode": code, "name": lname, "family": family, "iso": _cell_text(str(row[3] or "")),
                 "latitude": row[6], "longitude": row[7],
                 # the fields every adapter fills, as the API and the panel show them
                 "protolanguage": "", "protolanguage_name": family, "form": f"{lname} [{code}]",
                 "meaning": "; ".join(x for x in (family, _cell_text(str(row[4] or "")),
                                                  f"{row[6]}, {row[7]}" if row[6] not in (None, "") else "") if x)[:SNIPPET_MAX],
                 "found_value": f"{lname} [{code}]"}
            c["comparison"] = compare_language(fields, c)
            candidates.append(c)
        rank = {"same": 0, "partial": 1, "different": 2}
        candidates.sort(key=lambda c: (rank[c["comparison"]["name"]], c["comparison"]["distance_km"] is None,
                                       c["comparison"]["distance_km"] or 0, c["name"]))
        return {"adapter": self.describe(), "query": q,
                "requests": [{"url": url, "fetched_at": fetched_at, "from_cache": cached, "matches": len(candidates)}],
                "candidates": candidates[:12], "accessed_at": fetched_at}


ADAPTERS: dict[str, Any] = {a.id: a for a in (ACD(), Glottolog())}


def adapters_for(record_type: str) -> list[str]:
    return [a.id for a in ADAPTERS.values() if record_type in a.record_types]


def check_label(existing: dict[str, dict], record_label: str) -> str:
    used = {c.get("label") for c in existing.values()}
    n = 1
    while f"SC-{record_label}-{n}" in used:
        n += 1
    return f"SC-{record_label}-{n}"


def queue(records: dict[str, dict], checks: dict[str, dict], record_type: str | None = None) -> list[dict]:
    """Records an adapter can check, each with its latest source check (unchecked first)."""
    latest: dict[str, dict] = {}
    for c in sorted(checks.values(), key=lambda c: c.get("created_at", "")):
        latest[c.get("record_id", "")] = c
    rows = []
    for key, r in records.items():
        ids = adapters_for(r["type"])
        if not ids or (record_type and r["type"] != record_type) or r.get("review", {}).get("status") == "rejected":
            continue
        last = latest.get(key)
        rows.append({"record_id": key, "label": r["label"], "type": r["type"], "fields": r.get("fields", {}),
                     "adapters": ids,
                     "last_check": None if last is None else {k: last.get(k) for k in (
                         "id", "label", "verdict", "found_value", "source", "review", "created_at")}})
    order = {None: 0, "differs": 1, "not_found": 2, "not_checked": 3, "supports": 4}
    rows.sort(key=lambda r: (order.get((r["last_check"] or {}).get("verdict"), 5), r["label"]))
    return rows

