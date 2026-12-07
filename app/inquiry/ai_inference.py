"""AI inference for audit items that lack evidence (TUR-K10-AI, owner request 7 Dec 2026).

For an item whose audit verdict says the evidence is missing (not checkable, a leap, the author's speculation), a
local model tries to piece together facts that could make sense of it:

1. plan:   from the item's restated claim, audit reason, missing step and linked evidence, the model proposes a few
           searches of the held Library texts and lookups in open databases (ACD, POLLEX);
2. gather: the searches run (the Library's own text search; ACD and POLLEX through rate-limited, cached adapters),
           and each hit becomes a numbered piece with its source, page or URL and date;
3. reason: the model writes steps tagged fact / inference / assumption. A fact must cite a piece; the validator
           relabels an uncited fact as an assumption, drops citations that do not resolve, and never lets the gap be
           called closed while an assumption remains.

Everything here is labelled AI inference. It lives in presentation.ai_inference, never in claims, records, links or
audit verdicts, and stays unreviewed until a researcher reviews it. The model sees our restatements, never the
paper's text; excerpts are at most 300 characters; the paper (and other versions of it) is excluded from the search,
so it cannot be cited as evidence for itself. No cloud model is used: the caller passes a local Ollama endpoint.
"""
from __future__ import annotations

import html
import json
import re
import unicodedata
import urllib.request
from datetime import datetime, timezone
from typing import Any, Callable

from .sources import ACD, Fetcher, SourceUnavailable
from .store import InquiryStore

METHOD = "audit-ai-inference/2"  # /2: facts must be found in the pieces they cite
TARGET_VERDICTS = ("not_checkable", "leap", "author_speculation")
KINDS = ("fact", "inference", "assumption")
GAPS = ("closed", "narrowed", "open")
SNIPPET_MAX = 300
MAX_SEARCHES, MAX_LOOKUPS, HITS_PER_SEARCH = 4, 3, 3
# Words a fact may use without the cited piece using them (discourse, not content).
DISCOURSE = set("""that this with from have been which their there they them were will would could should about into than
then also only such these those some more most other over under between because while where when what does each many
much very both either whether since upon within without being said says state states stated shows show shown lists list
listed gives given according suggests suggest suggesting indicates indicate includes include including refers refer
discusses discuss mentions mention cites cite entry entries example examples like possibly necessarily itself
multiple section sections level based though elsewhere evidence claim paper form forms word words term terms language
languages reflex reflexes reconstruct reconstructed reconstruction reconstructions proto found same different several
various known called name names note notes source sources""".split())
GROUNDED = 0.5  # a fact needs at least half its content words in the pieces it cites
# Words too general to search alone when a phrase finds nothing.
GENERIC = {"reflex", "reflexes", "correspondence", "correspondences", "regular", "proto", "form", "forms", "word",
           "words", "language", "languages", "meaning", "meanings", "evidence", "data", "term", "terms", "plant",
           "plants", "name", "names", "source", "sources"}
NOTE = ("AI inference: a local model's attempt to piece together evidence for an item the audit could not check. "
        "It is not evidence and not a verdict, and it stays unreviewed until a researcher reviews it.")

Search = Callable[[str, str | None], list[dict[str, Any]]]  # (terms, material_id) -> Library hits
Chat = Callable[[list[dict[str, str]]], str]                 # messages -> the model's reply text


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def clip(text: Any, limit: int = SNIPPET_MAX) -> str:
    text = re.sub(r"\s+", " ", str(text or "")).strip()
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


# ---- what the model is given ---------------------------------------------------------------------------------
def _piece_id(item: dict[str, Any]) -> str:
    anchor = ((item.get("provenance") or {}).get("anchor") or {})
    return str(item.get("disc_id") or item.get("extract_id") or item.get("check_id") or anchor.get("locator") or "")


def linked_evidence(finding: dict[str, Any]) -> list[dict[str, str]]:
    """The audit's own evidence for the item, as short pieces keyed by their audit IDs (E09, X11, KD-12 …).

    The paper's own items linked as data (K10-…) are left out: they are claims of the paper, listed as such."""
    out, seen = [], set()
    for bucket, items in (finding.get("evidence") or {}).items():
        for item in items or []:
            pid = _piece_id(item)
            if not pid or pid in seen or pid.startswith("K10-"):
                continue
            seen.add(pid)
            anchor = ((item.get("provenance") or {}).get("anchor") or {})
            if item.get("disc_id"):  # a discrepancy: say what differs, both sides
                text = f"{item.get('what', '')}: the paper says {item.get('paper_says', '')}; " \
                       f"the evidence says {item.get('evidence_says', '')}"
            elif item.get("form") and item.get("language"):  # a table row
                text = f"{item['language']} {item['form']} '{item.get('Gloss_Printed') or item.get('gloss') or ''}'"
            else:
                text = next((item[k] for k in ("text", "evidence_says", "reading", "summary", "value", "what", "note")
                             if item.get(k)), "")
            out.append({"id": pid, "kind": "linked", "source": clip(item.get("source") or anchor.get("document_label"), 120),
                        "page": clip(item.get("page") or anchor.get("page"), 60), "role": item.get("role", ""),
                        "url": item.get("url", ""), "text": clip(text)})
    return out


def context(finding: dict[str, Any], by_label: dict[str, dict[str, Any]]) -> dict[str, Any]:
    audit = finding.get("audit") or {}
    earlier = []
    linked_items = [_piece_id(i) for items in (finding.get("evidence") or {}).values() for i in items or []]
    for label in dict.fromkeys([*(finding.get("depends_on") or []), *(x for x in linked_items if x.startswith("K10-"))]):
        other = by_label.get(label)
        if other:
            earlier.append({"id": label, "claim": clip(other.get("claim"), 240),
                            "verdict": (other.get("audit") or {}).get("verdict_label", "")})
    return {"id": finding["id"], "section": finding.get("section", ""), "page": finding.get("pages", ""),
            "claim": finding.get("claim", ""), "verdict": audit.get("verdict", ""),
            "verdict_label": audit.get("verdict_label", ""), "reason": audit.get("reason", ""),
            "missing_step": audit.get("missing_step", ""), "would_settle": audit.get("would_settle", ""),
            "evidence": linked_evidence(finding), "earlier": earlier}


def _context_text(ctx: dict[str, Any]) -> str:
    lines = [f"ITEM {ctx['id']} (page {ctx['page']}, section {ctx['section']})",
             f"Claim (restated): {ctx['claim']}",
             f"Audit verdict: {ctx['verdict_label'] or ctx['verdict']}",
             f"Audit reason: {ctx['reason']}"]
    if ctx["missing_step"]:
        lines.append(f"Missing step: {ctx['missing_step']}")
    if ctx["would_settle"]:
        lines.append(f"What would settle it: {ctx['would_settle']}")
    if ctx["evidence"]:
        lines.append("Evidence already linked by the audit:")
        lines += [f"  [{e['id']}] {e['source']}{', ' + e['page'] if e['page'] else ''} ({e['role']}): {e['text']}"
                  for e in ctx["evidence"]]
    if ctx["earlier"]:
        lines.append("Earlier claims of the paper it builds on (claims, not evidence):")
        lines += [f"  [{e['id']}] {e['claim']} (audit: {e['verdict']})" for e in ctx["earlier"]]
    return "\n".join(lines)


# ---- step 1: plan ------------------------------------------------------------------------------------------------
PLAN_SYSTEM = (
    "You help a historical linguist check one claim from a paper. You never decide whether the claim is true. "
    "Propose where to look for evidence that could supply the missing step. Reply with JSON only, in this shape: "
    '{"searches": [{"terms": "...", "source": "<ref id or empty>", "why": "..."}], '
    '"lookups": [{"database": "acd" or "pollex", "form": "...", "meaning": "...", "why": "..."}]}. '
    f"At most {MAX_SEARCHES} searches and {MAX_LOOKUPS} lookups. Search terms are one to three words that would "
    "appear in the source text itself: a word form, a language name, a gloss or a technical term, never a question. "
    "When a held work's note says how it writes language names, search with its own abbreviations. "
    "Use a source ref id from the list to search one held work, or leave it empty to search the whole Library "
    "(which also holds dictionaries and studies the paper does not cite). "
    "ACD holds proto-forms from Proto-Austronesian to Proto-Oceanic; POLLEX holds Polynesian and Oceanic "
    "proto-forms: give the bare proto-form without an asterisk (for example pulaka).")


def plan_messages(ctx: dict[str, Any], held: list[dict[str, str]]) -> list[dict[str, str]]:
    sources = "\n".join(f"  {h['ref_id']}: {h['citation']}{' (' + h['note'] + ')' if h.get('note') else ''}" for h in held)
    return [{"role": "system", "content": PLAN_SYSTEM},
            {"role": "user", "content": f"{_context_text(ctx)}\n\nHeld works you can search:\n{sources}"}]


def parse_json(reply: str) -> dict[str, Any]:
    text = re.sub(r"<think>.*?</think>", "", reply or "", flags=re.S).strip()
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text)
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end < start:
        raise ValueError("the reply holds no JSON object")
    data = json.loads(text[start:end + 1])
    if not isinstance(data, dict):
        raise ValueError("the reply is not a JSON object")
    return data


def clean_plan(data: dict[str, Any], held: list[dict[str, str]]) -> dict[str, list[dict[str, str]]]:
    refs = {h["ref_id"] for h in held}
    searches, lookups = [], []
    for s in (data.get("searches") or [])[:MAX_SEARCHES]:
        terms = clip((s or {}).get("terms"), 60) if isinstance(s, dict) else ""
        if terms and len(terms.split()) <= 3 and "?" not in terms:  # words found in a source, not questions
            source = str(s.get("source") or "").strip()
            searches.append({"terms": terms, "source": source if source in refs else "", "why": clip(s.get("why"), 200)})
    for lk in (data.get("lookups") or [])[:MAX_LOOKUPS]:
        if not isinstance(lk, dict) or str(lk.get("database", "")).lower() not in ("acd", "pollex"):
            continue
        form = clip(str(lk.get("form") or "").replace("*", ""), 40)
        meaning = clip(lk.get("meaning"), 40)
        if form or meaning:
            lookups.append({"database": str(lk["database"]).lower(), "form": form, "meaning": meaning,
                            "why": clip(lk.get("why"), 200)})
    return {"searches": searches, "lookups": lookups}


# ---- step 2: gather ----------------------------------------------------------------------------------------------
def _held_pieces(search: Search, plan: dict[str, Any], held: list[dict[str, str]], excluded: set[str],
                 log: list[dict[str, Any]]) -> list[dict[str, str]]:
    by_ref = {h["ref_id"]: h for h in held}
    pieces: list[dict[str, str]] = []
    for s in plan["searches"]:
        material = by_ref[s["source"]]["material_id"] if s["source"] else None
        entry = {"kind": "held_search", **s, "hits": 0}
        try:
            hits = search(s["terms"].replace("*", ""), material)
            words = sorted((w for w in re.findall(r"[\w-]{3,}", s["terms"]) if w.lower() not in GENERIC), key=len)
            if not hits and len(s["terms"].split()) > 1 and words:  # the search matches phrases: try one word
                entry["also_tried"] = words[-1]
                hits = search(words[-1], material)
        except Exception as exc:  # the Library did not answer: a coverage gap, not evidence
            entry["error"] = clip(str(exc), 120)
            hits = []
        for hit in hits:
            mid = hit.get("material_id") or ""
            if not mid or mid in excluded:
                continue  # the paper itself and versions of it are never evidence for its own claims
            if entry["hits"] >= HITS_PER_SEARCH:
                break
            entry["hits"] += 1
            title, authors = clip(hit.get("material_title"), 90), clip(hit.get("material_authors"), 40)
            lead = authors.split(",")[0].strip().lower()
            source = title if not authors or (lead and lead in title.lower()) else f"{authors}, {title}"
            pieces.append({"kind": "held_text", "source": source,
                           "material_id": mid, "page": clip(hit.get("page_ref"), 30),
                           "text": clip(str(hit.get("snippet_text") or "").replace("…", " … ")),
                           "found_by": s["terms"], "retrieved": now()[:10]})
        log.append(entry)
    return pieces


def pollex_slugs(form: str) -> list[str]:
    base = unicodedata.normalize("NFC", form).strip().lower().replace("*", "").replace(" ", "")
    base = re.sub(r"[^\w.]", "", base).replace(".", "")
    if not base:
        return []
    return [base] if base[-1].isdigit() else [base, base + "1"]


def pollex_entry(fetcher: Fetcher, form: str) -> dict[str, str] | None:
    for slug in pollex_slugs(form):
        url = f"https://pollex.org.nz/entry/{slug}/"
        try:
            page, fetched_at, _ = fetcher.get_text(url)
        except SourceUnavailable:
            continue
        heads = [html.unescape(re.sub(r"<[^>]+>", "", h)).strip() for h in re.findall(r"<h[12][^>]*>(.*?)</h[12]>", page, re.S)]
        head = next((h for h in heads if h.startswith("Protoform:")), "")
        if not head:
            continue
        def cells(row: str) -> list[str]:
            return [re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", c))).strip()
                    for c in re.findall(r"<t[dh][^>]*>(.*?)</t[dh]>", row, re.S)]
        tables = re.findall(r"<table.*?</table>", page, re.S)
        rows = [" ".join(cells(r)) for r in re.findall(r"<tr.*?</tr>", tables[0], re.S)] if tables else []
        detail = " … ".join(r for r in rows if r.startswith(("Reconstruction:", "Notes:")) and len(r) > 7)
        # Reflexes as "Language Form" pairs, so the model sees which languages have one.
        reflexes = [c for c in (cells(r) for r in re.findall(r"<tr.*?</tr>", tables[1], re.S)) if len(c) >= 2
                    and c[0] != "Language"] if len(tables) > 1 else []
        listed = "; ".join(f"{c[0]} {c[1]}" for c in reflexes)
        text = f"{head} … {detail} … {len(reflexes)} reflexes: {listed}" if reflexes else f"{head} … {detail}"
        return {"kind": "database", "source": f"POLLEX {slug.upper()}", "url": url, "page": f"entry {slug}",
                "text": clip(text), "retrieved": fetched_at[:10]}
    return None


def _database_pieces(fetcher: Fetcher, plan: dict[str, Any], log: list[dict[str, Any]]) -> list[dict[str, str]]:
    pieces: list[dict[str, str]] = []
    for lk in plan["lookups"]:
        entry = {"kind": "database_lookup", **lk, "found": 0}
        try:
            if lk["database"] == "pollex":
                hit = pollex_entry(fetcher, lk["form"]) if lk["form"] else None
                found = [hit] if hit else []
            else:
                query = {k: lk[k] for k in ("form", "meaning") if lk[k]}
                result = ACD().lookup({}, fetcher, query)
                found = [{"kind": "database", "source": f"ACD {c['protolanguage']} *{c['form']}", "url": c["url"],
                          "page": c["source_id"], "text": clip(f"{c['protolanguage_name']} *{c['form']} '{c['meaning']}'"),
                          "retrieved": result["accessed_at"][:10]} for c in result["candidates"][:2]]
        except (SourceUnavailable, ValueError) as exc:
            entry["error"] = clip(str(exc), 120)
            found = []
        entry["found"] = len(found)
        pieces += found
        log.append(entry)
    return pieces


def gather(plan: dict[str, Any], *, search: Search, fetcher: Fetcher, held: list[dict[str, str]],
           excluded: set[str]) -> tuple[list[dict[str, str]], list[dict[str, Any]]]:
    log: list[dict[str, Any]] = []
    pieces = _held_pieces(search, plan, held, excluded, log) + _database_pieces(fetcher, plan, log)
    unique, seen = [], set()
    for p in pieces:
        key = (p["source"], p.get("page"), p["text"])
        if key not in seen:
            seen.add(key)
            unique.append({"id": f"G{len(unique) + 1}", **p})
    return unique, log


# ---- step 3: reason and validate ---------------------------------------------------------------------------------
REASON_SYSTEM = (
    "You help a historical linguist with one claim from a paper that the audit could not check. Try to piece "
    "together the evidence listed below into the most reasonable account of how the claim could make sense, and "
    "say plainly where it still fails. You never give a verdict. Reply with JSON only, in this shape: "
    '{"steps": [{"kind": "fact" | "inference" | "assumption", "text": "...", "cites": ["E09", "G2"]}], '
    '"gap": "closed" | "narrowed" | "open", "still_needed": "...", "summary": "..."}. Rules: '
    "a fact is something a listed piece of evidence states, and cites that piece's id; "
    "an inference follows from earlier steps and cites the pieces it rests on; "
    "an assumption is anything no listed piece shows. "
    "Earlier claims of the paper (ids starting K10-) are what the paper says, not evidence: a fact cannot rest on them "
    "alone. Do not invent sources, page numbers, forms or meanings. "
    "gap is closed only if no assumption is needed, narrowed if the evidence covers part of the missing step, open "
    "otherwise. Use two to seven steps of at most 60 words each; summary is one or two plain sentences.")


def reason_messages(ctx: dict[str, Any], gathered: list[dict[str, str]]) -> list[dict[str, str]]:
    found = "\n".join(f"  [{g['id']}] {g['source']}{', ' + g['page'] if g.get('page') else ''}: {g['text']}"
                      for g in gathered) or "  (the searches found nothing)"
    return [{"role": "system", "content": REASON_SYSTEM},
            {"role": "user", "content": f"{_context_text(ctx)}\n\nEvidence found by searching the held works and "
                                        f"open databases for this item:\n{found}"}]


def content_words(text: str) -> list[str]:
    text = "".join(c for c in unicodedata.normalize("NFKD", text.lower()) if not unicodedata.combining(c))
    return [w for w in re.findall(r"[a-z]{4,}", text) if w not in DISCOURSE]


def unsupported_words(fact: str, cited_texts: list[str], limit: int = 6) -> list[str]:
    """Key words of a fact that none of its cited pieces contain: what a reviewer should check first."""
    vocab = set(content_words(" ".join(cited_texts)))
    return list(dict.fromkeys(w for w in content_words(fact) if len(w) >= 5 and w not in vocab))[:limit]


def grounding(fact: str, cited_texts: list[str]) -> float:
    """Share of the fact's content words that occur in the pieces it cites (1.0 for a fact with too few to judge)."""
    words = content_words(fact)
    if len(words) < 3:
        return 1.0
    vocab = set(content_words(" ".join(cited_texts)))
    return sum(w in vocab for w in words) / len(words)


def validate(data: dict[str, Any], evidence_ids: set[str], item_ids: set[str],
             texts: dict[str, str] | None = None) -> tuple[dict[str, Any], list[str]]:
    """Shape errors raise ValueError (worth one retry); citation problems are repaired and noted.

    With texts (piece id -> source and excerpt), a fact whose words are mostly absent from the pieces it cites is
    shown as an assumption: a citation is not enough, the piece has to say it."""
    steps = data.get("steps")
    if not isinstance(steps, list) or not 1 <= len(steps) <= 8:
        raise ValueError("steps must be a list of one to eight steps")
    if data.get("gap") not in GAPS:
        raise ValueError(f"gap must be one of {', '.join(GAPS)}")
    notes, clean = [], []
    for n, step in enumerate(steps, 1):
        if not isinstance(step, dict) or step.get("kind") not in KINDS or not str(step.get("text") or "").strip():
            raise ValueError(f"step {n} needs a kind ({', '.join(KINDS)}) and a text")
        cites = [str(c).strip().strip("[]") for c in (step.get("cites") or []) if str(c).strip()]
        unknown = [c for c in cites if c not in evidence_ids and c not in item_ids]
        if unknown:
            notes.append(f"Step {n}: dropped citations that match nothing listed ({', '.join(unknown)}).")
        cites = [c for c in cites if c not in unknown]
        kind = step["kind"]
        if kind == "fact" and not any(c in evidence_ids for c in cites):
            kind = "assumption"
            notes.append(f"Step {n}: called a fact but cites no listed evidence, so it is shown as an assumption.")
        extra: dict[str, Any] = {}
        if kind == "fact" and texts is not None and any(c in evidence_ids for c in cites):
            cited = [texts.get(c, "") for c in cites if c in evidence_ids]
            share = grounding(str(step["text"]), cited)
            if share >= GROUNDED and (words := unsupported_words(str(step["text"]), cited)):
                extra["unsupported"] = words
            if share < GROUNDED:
                kind = "assumption"
                notes.append(f"Step {n}: called a fact, but most of it is not in the cited "
                             f"{'piece' if len(cites) == 1 else 'pieces'} ({round(share * 100)}% of its key words), "
                             "so it is shown as an assumption.")
        clean.append({"kind": kind, "text": clip(step["text"], 600), "cites": list(dict.fromkeys(cites)), **extra})
    gap = data["gap"]
    if gap == "closed" and any(s["kind"] == "assumption" for s in clean):
        gap = "narrowed"
        notes.append("Called the gap closed while an assumption remains, so it is shown as narrowed.")
    # Measured, not the model's say-so: which newly gathered pieces its facts rest on.
    new = sorted({c for s in clean if s["kind"] == "fact" for c in s["cites"] if c.startswith("G")},
                 key=lambda c: int(c[1:]) if c[1:].isdigit() else 0)
    return {"steps": clean, "gap": gap, "still_needed": clip(data.get("still_needed"), 400),
            "summary": clip(data.get("summary"), 400), "new_evidence": new}, notes


def infer_item(finding: dict[str, Any], by_label: dict[str, dict[str, Any]], *, chat: Chat, search: Search,
               fetcher: Fetcher, held: list[dict[str, str]], excluded: set[str], model: str) -> dict[str, Any]:
    ctx = context(finding, by_label)
    result: dict[str, Any] = {"item": ctx["id"], "audit_verdict": ctx["verdict"], "model": model, "method": METHOD,
                              "generated_at": now(), "review": {"status": "unreviewed"}}
    try:
        plan = clean_plan(parse_json(chat(plan_messages(ctx, held))), held)
    except ValueError as exc:
        plan = {"searches": [], "lookups": []}
        result["plan_error"] = clip(str(exc), 160)
    gathered, log = gather(plan, search=search, fetcher=fetcher, held=held, excluded=excluded)
    result.update(searched=log, gathered=gathered)
    evidence_ids = {e["id"] for e in ctx["evidence"]} | {g["id"] for g in gathered}
    texts = {p["id"]: f"{p['source']} {p['text']}" for p in [*ctx["evidence"], *gathered]}
    item_ids = {e["id"] for e in ctx["earlier"]}
    messages = reason_messages(ctx, gathered)
    errors = []
    for _ in range(2):
        try:
            reasoning, notes = validate(parse_json(chat(messages)), evidence_ids, item_ids, texts)
            result.update(status="ok", **reasoning, validator_notes=notes, attempts=len(errors) + 1)
            return result
        except (ValueError, json.JSONDecodeError) as exc:
            errors.append(clip(str(exc), 160))
            messages = messages + [{"role": "user", "content": f"That reply was not usable: {errors[-1]}. "
                                                               "Reply again with JSON only, in the shape asked."}]
    result.update(status="failed", errors=errors, attempts=len(errors))
    return result


def recheck(result: dict[str, Any], finding: dict[str, Any], by_label: dict[str, dict[str, Any]]) -> dict[str, Any]:
    """Apply the current validator to a saved result (same model reply, newer checks); no model call."""
    if result.get("status") != "ok":
        return result
    ctx = context(finding, by_label)
    gathered = result.get("gathered", [])
    evidence_ids = {e["id"] for e in ctx["evidence"]} | {g["id"] for g in gathered}
    texts = {p["id"]: f"{p['source']} {p['text']}" for p in [*ctx["evidence"], *gathered]}
    reasoning, notes = validate(result, evidence_ids, {e["id"] for e in ctx["earlier"]}, texts)
    return {**result, **reasoning, "validator_notes": list(dict.fromkeys([*result.get("validator_notes", []), *notes])),
            "method": METHOD}


def targets(view: dict[str, Any], verdicts: tuple[str, ...] = TARGET_VERDICTS) -> list[dict[str, Any]]:
    return [f for f in view["findings"] if (f.get("audit") or {}).get("verdict") in verdicts]


# ---- clients -----------------------------------------------------------------------------------------------------
def ollama_chat(base_url: str, model: str, *, headers: dict[str, str] | None = None, timeout: float = 600,
                num_predict: int = 1600) -> Chat:
    endpoint = base_url.rstrip("/") + ("/chat" if base_url.rstrip("/").endswith("/api") else "/api/chat")

    def chat(messages: list[dict[str, str]]) -> str:
        body = {"model": model, "messages": messages, "stream": False, "think": False, "format": "json",
                "keep_alive": "30m", "options": {"temperature": 0, "num_ctx": 8192, "num_predict": num_predict}}
        req = urllib.request.Request(endpoint, data=json.dumps(body).encode(), method="POST",
                                     headers={"Content-Type": "application/json", **(headers or {})})
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            reply = json.loads(resp.read().decode("utf-8"))
        if reply.get("done_reason") == "length":
            raise ValueError("the reply was cut off at the output limit")
        return reply.get("message", {}).get("content", "")
    return chat


# ---- the layer ---------------------------------------------------------------------------------------------------
def ai_layer(results: dict[str, Any], labels: set[str]) -> dict[str, Any]:
    """Check a results file against the inquiry and keep only what the reader needs."""
    items = results.get("items") or {}
    unknown = sorted(set(items) - labels)
    if unknown:
        raise KeyError(f"items not in the inquiry: {', '.join(unknown[:5])}")
    kept = {}
    for label, r in items.items():
        if r.get("status") != "ok":
            continue
        for step in r["steps"]:
            if step["kind"] not in KINDS:
                raise ValueError(f"{label}: bad step kind {step['kind']}")
        if r["gap"] not in GAPS:
            raise ValueError(f"{label}: bad gap {r['gap']}")
        kept[label] = {k: r[k] for k in ("audit_verdict", "model", "generated_at", "steps", "gap", "still_needed",
                                         "summary", "new_evidence", "gathered", "searched", "validator_notes", "review")
                       if k in r}
    return {"method": results.get("method", METHOD), "model": results.get("model", ""),
            "run_at": results.get("run_at", ""), "scope": results.get("scope", list(TARGET_VERDICTS)),
            "note": NOTE, "attempted": len(items), "failed": sorted(k for k, r in items.items() if r.get("status") != "ok"),
            "items": kept}


def attach_ai_inference(store: InquiryStore, ref: str, results: dict[str, Any], *,
                        actor: str = "cli-attach-ai-inference") -> dict[str, Any]:
    """Put the AI-inference layer into the inquiry's presentation; touches nothing else."""
    meta = store.get(ref)
    labels = {c["label"] for c in store.items(ref, "claims").values()}
    layer = ai_layer(results, labels)
    with store.transaction(ref, actor, meta.get("revision")) as tx:
        presentation = dict(tx.meta.get("presentation", {}))
        presentation["ai_inference"] = layer
        tx.set_meta({"presentation": presentation})
    return {"inquiry": store.get(ref), "items": len(layer["items"]), "failed": layer["failed"]}
