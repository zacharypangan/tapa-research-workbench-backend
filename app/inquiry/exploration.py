"""Seed a separate, draft turmeric exploration from the paper-replication package.

This is a research agenda, not an inference engine. Original paper claims and
transcriptions remain identifiable; rival explanations require new source work.
No network access, scientific acceptance, or release is performed here.
"""
from __future__ import annotations

import csv
import hashlib
import json
from pathlib import Path
from typing import Any

from .importer import import_findings_bundle
from .models import InquiryCreate, Provenance, RecordIn, SourceRef
from .store import InquiryStore

TITLE = "Exploring turmeric: meanings, cultivation, contact and source dependence"
QUESTION = ("Which additional explanations or unresolved observations emerge when turmeric forms, meanings, "
            "places, chronology and source lineages are compared beyond the three papers' narrative?")
NOTICE = ("Exploratory working inquiry. The imported paper claims are a source baseline, not newly established "
          "findings. All hypotheses and research leads are drafts. A transcription match does not establish "
          "the cited source, cognacy, borrowing direction, plant movement or source independence.")

# Paired explanations are deliberately testable and need not exhaust the options.
# A counterpoint is an observation to investigate, not an automatic refutation.
AGENDA = (
    {
        "id": "1", "title": "Plant, product and colour senses",
        "question": "Does a strict plant/product split survive polysemy, uncertain glosses and source comparison?",
        "baseline": ("TM5", "TM7", "KU8", "KU11"),
        "hypotheses": (
            ("The *yaŋo/*deŋ(w)a distinction primarily preserves an old plant/product contrast.",
             "Check CF-11 against the exact Pohnpei ong gloss and its cited sources. A securely identified "
             "*yaŋo reflex naming powder weakens a categorical exclusion; establish whether the two senses "
             "are contemporary, same-lect senses before interpreting their history.",
             ("T5-27-product",)),
            ("Some apparent plant/product boundaries reflect polysemy, later specialisation or glossing practice.",
             "Seek independently elicited plant, rhizome, powder, application and colour senses in the same "
             "lect. Repeated exclusive senses across independent sources would weaken a glossing-only "
             "explanation. Do not infer a sense for T5-39/42/46/47 from set membership.", ("CF-11",)),
        ),
    },
    {
        "id": "2", "title": "Growth and productive cultivation",
        "question": "Does high-island restriction concern plant survival, productive rhizomes or powder supply?",
        "baseline": ("TM4", "TM6", "KU13"),
        "hypotheses": (
            ("Turmeric cannot grow on Micronesian atolls under the conditions relevant to the narrative.",
             "Verify the scope of CF-05 in Intoh and the Ifaluk report behind CF-29. A botanically confirmed "
             "atoll-grown plant contradicts an absolute growth prohibition; distinguish a planted specimen "
             "from self-sustaining cultivation and commercial production.", ("CF-29",)),
            ("Atoll constraints chiefly limit rhizome yield or powder production while permitting leaf use.",
             "Recover site, substrate, cultivation practice, rhizome yield, leaf use and observation date. "
             "Documented atoll powder production at comparable scale would weaken this restriction. "
             "Different island conditions cannot be collapsed into one ecological category.", ("CF-05",)),
        ),
    },
    {
        "id": "3", "title": "Tobi outside Sets A–E",
        "question": "Is the cawyrijong lead a distinct Tobi plant term, a compound, or a transcription/alignment artefact?",
        "baseline": ("TM2", "TM5"),
        "hypotheses": (
            ("The unverified Tobi cawyrijong lead represents a plant designation not captured by Sets A–E.",
             "Inspect Quackenbush item 472, language-row key Tobi (2), and neighbouring item 473 in the PDF "
             "image (reported PDF pp. 202–203). Confirm word boundaries and botanical referent. A shifted "
             "row, misreading or transparent compound would weaken the distinct-term interpretation.", ()),
            ("The Tobi lead is explained by a compound, row alignment or transcription issue within known material.",
             "Compare the page image, source orthography and independently recorded Tobi morphology. "
             "A confirmed simple lexical item with matching independent attestations would weaken an "
             "artefact explanation. Resemblance alone cannot assign it to a cognate set.", ()),
        ),
    },
    {
        "id": "4", "title": "Contact and inheritance",
        "question": "Which patterns distinguish sawei-mediated lexical diffusion from inheritance and sampling effects?",
        "baseline": ("TM3", "TM4", "TM5", "TM6"),
        "hypotheses": (
            ("At least part of the Set B/C distribution reflects diffusion associated with documented exchange.",
             "Compare source-balanced distributions, explicit regular correspondences, independently dated "
             "exchange evidence and alternative routes. A pattern lost when Quackenbush-derived observations "
             "are held out weakens an independent network association; distance alone gives no direction.", ()),
            ("Inheritance, parallel semantic developments and source coverage explain much of the apparent contact pattern.",
             "Test explicit correspondence rules across relevant subgroups and compare documented "
             "non-network places with equal lexical coverage. Secure shared borrowing innovations or "
             "independent historical transmission evidence would weaken an inheritance-only explanation.", ()),
        ),
    },
    {
        "id": "5", "title": "Source families and uncertain rows",
        "question": "How much corroboration survives tracing copied glosses, reused references and uncertain readings?",
        "baseline": ("KU1", "KU4", "KU6", "TM4"),
        "hypotheses": (
            ("Some apparent corroboration reflects repeated citation or copying rather than independent observations.",
             "Trace KR2007's Wolff citation and CF-18's dictionary lineage; compare Quackenbush's original "
             "rows with Table 5. Count observations by documented source family, not citing-paper count. "
             "Genuinely independent collection records would weaken the dependence explanation.", ()),
            ("The principal lexical patterns remain when only independently collected, source-verified observations are compared.",
             "Identify collectors, field dates, reuse relations and exact entries before grouping source "
             "families. Re-run after excluding uncertain rows and one source family at a time. Loss or "
             "reversal of the pattern would weaken robustness; unknown lineage stays unknown.", ("CF-18",)),
        ),
    },
    {
        "id": "6", "title": "Chronology and multiple introductions",
        "question": "Do coexisting terms require separate plant introductions or permit later lexical and sense differentiation?",
        "baseline": ("TM1", "TM3", "TM7", "TM8", "KU7"),
        "hypotheses": (
            ("Some coexisting turmeric terms reflect distinct introductions of plant material from different directions.",
             "Seek independent evidence for transported planting material and bounded dates of contact. "
             "Separate first attestation, field collection, publication, proto-language and introduction "
             "dates. If only product names or senses differ, multiple introductions remain unsupported.", ()),
            ("A plant already present acquired later borrowed names, product terms or specialised senses.",
             "Compare plant/product/ritual senses within one community and dated source chains. "
             "Independent evidence for two chronologically distinct transfers of planting material would "
             "weaken a single-introduction explanation. Co-occurrence alone establishes neither scenario.", ()),
        ),
    },
)


def _tobi_lead(bundle_path: Path) -> dict[str, Any] | None:
    """Import an existing graph/text lead without upgrading it to an attestation."""
    path = bundle_path.parent / "graph_connections" / "connections.csv"
    if not path.exists():
        return None
    with path.open(encoding="utf-8", newline="") as fh:
        for row in csv.DictReader(fh):
            if row.get("connection_id") == "GC-03" and "cawyrijong" in row.get("form_or_statement", ""):
                return row
    return None


def _external_candidates(path: Path | None) -> list[dict[str, Any]]:
    """Validate the local research manifest before creating any inquiry."""
    if path is None:
        return []
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    candidates = data.get("candidates")
    if not isinstance(candidates, list):
        raise ValueError("external candidates must contain a candidates list")
    labels = set()
    for candidate in candidates:
        if not isinstance(candidate, dict):
            raise ValueError("each external candidate must be an object")
        for field in ("id", "title", "url", "observation", "locator"):
            if not isinstance(candidate.get(field), str) or not candidate[field].strip():
                raise ValueError(f"external candidate needs {field}")
        if candidate.get("review_status") != "draft":
            raise ValueError("external candidates must remain draft")
        if candidate["id"] in labels:
            raise ValueError("duplicate external candidate id: " + candidate["id"])
        labels.add(candidate["id"])
        questions = candidate.get("questions")
        if not isinstance(questions, list) or not questions or any(q not in {"Q" + t["id"] for t in AGENDA} for q in questions):
            raise ValueError("external candidate questions must name Q1 through Q6")
        if not isinstance(candidate.get("access"), dict) or not candidate["access"].get("read_date"):
            raise ValueError("external candidate needs access.read_date")
        SourceRef(kind="web", name=candidate["title"], url=candidate["url"])
        RecordIn(label="EXP-" + candidate["id"], type="fact", fields={"text": candidate["observation"]})
    return candidates


def build_turmeric_exploration(store: InquiryStore, bundle_path: Path, *, label: str = "turmeric-exploration",
                              actor: str = "cli-explore", external_candidates: Path | None = None) -> dict[str, Any]:
    """Create once; existing labels are refused by the store without mutation.

    The original bundle/file and any existing baseline inquiry are never written.
    Imported paper claims remain paper claims; all 18 new claims start as drafts.
    """
    bundle_path = Path(bundle_path)
    payload = bundle_path.read_bytes()
    bundle = json.loads(payload)
    if bundle.get("bundle_version") != 1:
        raise ValueError("expected a findings bundle v1")
    required = {f for topic in AGENDA for f in topic["baseline"]}
    missing = required - {f.get("id") for f in bundle.get("findings", [])}
    if missing:
        raise ValueError("exploration baseline is missing findings: " + ", ".join(sorted(missing)))
    InquiryCreate(label=label, title=TITLE, type="explore", question=QUESTION)
    lead = _tobi_lead(bundle_path)
    candidates = _external_candidates(external_candidates)
    result = import_findings_bundle(store, bundle_path, label=label, title=TITLE, question=QUESTION,
                                   scope="Turmeric across Micronesia and the western Austronesian comparisons; "
                                         "other plant findings retained as a separately identifiable paper baseline.",
                                   visibility="private", actor=actor)
    ref = result["inquiry"]["inquiry_id"]
    added = {"claims": 0, "requirements": 0, "links": 0, "records": 0}
    with store.transaction(ref, actor) as tx:
        presentation = dict(tx.meta.get("presentation", {}))
        presentation["notice"] = NOTICE
        presentation["sections"] = [
            {"id": "explore-" + t["id"], "title": t["title"], "document": "Exploratory agenda"} for t in AGENDA
        ] + presentation.get("sections", [])
        tx.set_meta({"type": "explore", "presentation": presentation,
                     "source_package": {**tx.meta.get("source_package", {}),
                                        "sha256": hashlib.sha256(payload).hexdigest()},
                     "exploration": {"version": 1, "baseline_claims": result["counts"]["claims"],
                                     "source_independence": "not_established",
                                     "review_policy": "all draft; no automatic review or release"}})
        baseline = {c["label"]: c["id"] for c in tx.items("claims").values()}
        baseline_links = list(tx.items("links").values())
        records = tx.items("records")
        lead_id = None
        if lead:
            lead_id = tx.add("records", {
                "label": "EXP-LEAD-GC-03", "type": "fact",
                "fields": {"text": "Unverified research lead: inspect the reported Tobi cawyrijong reading; "
                                    "the graph/text candidate does not establish an attestation or cognacy.",
                           "epistemic_status": "research_lead", "candidate_reading": lead["form_or_statement"],
                           "source_lineage": {"package_record": "GC-03", "cited_source": lead.get("source", ""),
                                              "found_via": lead.get("found_via", ""),
                                              "independence": "not_established"}},
                "provenance": Provenance(method="imported", cited_source=lead.get("source"),
                    anchor={"material_id": lead.get("material_id") or None,
                            "document_label": lead.get("source", ""), "page": lead.get("pdf_page", ""),
                            "locator": "GC-03; item 472; Tobi (2); PDF image and row alignment need checking"},
                    verification={"status": "not_checked", "detail": "Imported graph/text candidate; "
                                  "not confirmed against the page image or an independent Tobi source."}).model_dump(),
            })
            added["records"] += 1
        for order, topic in enumerate(AGENDA):
            qlabel = "EXP-Q" + topic["id"]
            lineage = {"baseline_findings": list(topic["baseline"]),
                       "source_package_sha256": hashlib.sha256(payload).hexdigest(),
                       "source_independence": "not_established"}
            qid = tx.add("claims", {"label": qlabel, "statement": topic["question"],
                         "section": "explore-" + topic["id"], "order": -18 + order * 3,
                         "origin": {"kind": "sub_question", "source_lineage": lineage},
                         "reasoning": ["open"], "depends_on": [], "competes_with": [],
                         "evidence_summary": "Imported source statements frame this question; they are not "
                                             "independent corroboration or a resolved inference."})
            added["claims"] += 1
            hypothesis_ids = []
            target_records = {
                lk["target_id"] for lk in baseline_links
                if lk["claim_id"] in {baseline[label] for label in topic["baseline"]}
                and lk["target_kind"] == "record"
            }
            if topic["id"] == "3" and lead_id:
                target_records.add(lead_id)
            for index, (statement, prediction, counterpoints) in enumerate(topic["hypotheses"]):
                hid = tx.add("claims", {"label": "EXP-H" + topic["id"] + "AB"[index],
                             "statement": statement, "section": "explore-" + topic["id"],
                             "order": -17 + order * 3 + index,
                             "origin": {"kind": "hypothesis", "question_id": qid, "source_lineage": lineage},
                             "reasoning": ["hypothesis"], "depends_on": [qid], "competes_with": [],
                             "evidence_summary": "Candidate explanation requiring discriminating source work. "
                                                 "Paired alternatives are not exhaustive and may partly coexist."})
                hypothesis_ids.append(hid)
                added["claims"] += 1
                tx.add("requirements", {"claim_id": hid, "description": prediction,
                       "record_types": ["form", "fact", "discrepancy"], "status": "missing",
                       "notes": "Record exact quotations, source pages, collection/attestation dates and "
                                "source families. Preserve supporting and contrary observations. "
                                "Missing evidence is not evidence of absence."})
                added["requirements"] += 1
                for n, rid in enumerate(sorted(target_records, key=lambda key: (records[key]["type"], records[key]["label"]))):
                    rec = records[rid]
                    role = "counterpoint" if rec["label"] in counterpoints else (
                        "data" if rec["type"] in ("form", "reconstruction") else "caveat")
                    tx.add("links", {"claim_id": hid, "target_kind": "record", "target_id": rid, "role": role,
                           "order": n, "note": "Exploratory comparison, not adjudication. Source lineage: "
                           + ", ".join(topic["baseline"]) + " → "
                           + str(rec.get("provenance", {}).get("anchor", {}).get("document_label", ""))
                           + "; cited source: " + str(rec.get("fields", {}).get("source")
                              or rec.get("fields", {}).get("sources") or "not recorded")
                           + ". Independent source status not established."
                           + (" Plant and product records share printed row T5-27; they are not "
                              "independent observations." if rec["label"] in ("T5-27-plant", "T5-27-product") else "")})
                    added["links"] += 1
            for hid, rival in zip(hypothesis_ids, reversed(hypothesis_ids)):
                # Set both directions with stored IDs, never ambiguous labels.
                tx.update("claims", hid, {"competes_with": [rival]})
        claim_ids = {c["label"]: c["id"] for c in tx.items("claims").values()}
        for candidate in candidates:
            rid = tx.add("records", {
                "label": "EXP-" + candidate["id"], "type": "fact",
                "fields": {**candidate, "text": candidate["observation"], "kind": "context_fact",
                           "epistemic_status": "draft_context_lead",
                           "source_lineage": {"manifest": str(external_candidates), "candidate": candidate["id"],
                                              "source_url": candidate["url"], "independence": "not_established"}},
                "provenance": Provenance(method="manual", cited_source=candidate["url"],
                    anchor={"document_label": candidate["title"], "locator": candidate["locator"]},
                    verification={"status": "not_checked", "detail": "External context read on "
                                  + candidate["access"]["read_date"] + "; original observation and scientific "
                                  "interpretation remain subject to review. Publication and observation "
                                  "dates are stored separately."}).model_dump(),
            })
            added["records"] += 1
            for question in dict.fromkeys(candidate["questions"]):
                for claim_label in ("EXP-" + question, "EXP-H" + question[1:] + "A", "EXP-H" + question[1:] + "B"):
                    cid = claim_ids[claim_label]
                    order = 1 + max((lk.get("order", 0) for lk in tx.items("links").values()
                                     if lk["claim_id"] == cid), default=-1)
                    tx.add("links", {"claim_id": cid, "target_kind": "record", "target_id": rid,
                           "role": "caveat", "order": order,
                           "note": "External context for comparison; no scientific verdict. "
                                   "Source lineage: local manifest → " + candidate["url"]
                                   + ". Source independence not established."})
                    added["links"] += 1
    return {"inquiry": store.get(ref), "baseline_counts": result["counts"], "added": added,
            "release_created": False}
