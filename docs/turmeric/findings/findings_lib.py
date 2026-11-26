"""Shared helpers for the findings builders (stdlib only)."""
from __future__ import annotations

import csv
import json
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
STATUS = "draft_awaiting_review"
HAND_TABLES = ("context_fact", "figure", "route", "semantic_shift", "check")


def read_csv(path: Path) -> list[dict]:
    with path.open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def load_hand_tables() -> dict[str, dict[str, dict]]:
    return {
        "register": {r["finding_id"]: r for r in read_csv(HERE / "findings_register.csv")},
        "context_fact": {r["fact_id"]: r for r in read_csv(HERE / "context_facts.csv")},
        "figure": {r["figure_id"]: r for r in read_csv(HERE / "figures.csv")},
        "route": {r["route_id"]: r for r in read_csv(HERE / "routes.csv")},
        "semantic_shift": {r["shift_id"]: r for r in read_csv(HERE / "semantic_shifts.csv")},
    }


def finding_order(fid: str) -> tuple[str, int]:
    prefix = fid.rstrip("0123456789")
    return prefix, int(fid[len(prefix):])


def validate(spec: dict, known: dict[str, set], register: dict) -> None:
    missing = [(fid, t, i) for fid, items in spec.items() for t, i, *_ in items if i not in known[t]]
    if missing:
        raise SystemExit(f"Unknown link targets: {missing}")
    unknown = [fid for fid in spec if fid not in register]
    if unknown:
        raise SystemExit(f"Not in findings_register.csv: {unknown}")


def build_link_rows(spec: dict, dataset_of) -> list[dict]:
    """spec: finding -> [(target_type, target_id, role, note)]; key_example replaces data for the same target."""
    rows, seen = [], set()
    for fid in sorted(spec, key=finding_order):
        items = spec[fid]
        keyed = {(t, i) for t, i, r, _ in items if r == "key_example"}
        n = 0
        for t, i, r, note in items:
            if r == "data" and (t, i) in keyed:
                continue
            if (fid, t, i) in seen:
                continue
            seen.add((fid, t, i))
            n += 1
            rows.append({"link_id": f"L-{fid}-{n:03d}", "finding_id": fid, "target_type": t, "target_id": i,
                         "role": r, "target_dataset": "findings" if t in HAND_TABLES else dataset_of(t, i),
                         "note": note, "status": STATUS})
    return rows


def write_outputs(group: str, rows: list[dict], checks: list[dict], datasets: list[str]) -> None:
    with (HERE / f"evidence_links_{group}.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    (HERE / f"checks_{group}.json").write_text(
        json.dumps({"status": STATUS, "datasets": datasets, "checks": checks}, ensure_ascii=False, indent=1),
        encoding="utf-8")


def render_report(group: str, title: str, intro: str, rows: list[dict], checks: list[dict], tables: dict,
                  describe_key, source_line=None) -> None:
    register, facts = tables["register"], tables["context_fact"]
    by_check = {c["check_id"]: c for c in checks}
    out = [f"# {title}", "", intro, ""]
    for fid in sorted({r["finding_id"] for r in rows}, key=finding_order):
        reg = register[fid]
        mine = [r for r in rows if r["finding_id"] == fid]
        counts = Counter(r["target_type"] for r in mine)
        out += [f"## {fid}", "", f"> {reg['claim']}", "",
                f"*{reg['document']}, {reg['pages']}. Reasoning: {reg['reasoning_type']}.*", "",
                "Linked: " + ", ".join(f"{v} {k.replace('_', ' ')}" for k, v in sorted(counts.items())) + ".", ""]
        keys = [r for r in mine if r["role"] == "key_example"]
        if keys:
            out += ["Key examples: " + "; ".join(describe_key(r) for r in keys) + ".", ""]
        prem = [facts[r["target_id"]] for r in mine if r["target_type"] == "context_fact"]
        if prem:
            out.append("Premises:")
            out += [f"- {p['fact_id']}: {p['statement']} ({p['document']}, {p['pages']})" for p in prem]
            out.append("")
        for r in mine:
            if r["target_type"] == "check":
                c = by_check[r["target_id"]]
                out += [f"**{c['check_id']}**: {c['question']}", "", c["reading"], ""]
                if c["caveats"]:
                    out += ["Caveats: " + "; ".join(x.rstrip(".") for x in c["caveats"]) + ".", ""]
        if source_line:
            line = source_line(fid, mine)
            if line:
                out += [line, ""]
    (HERE / f"{group}_evidence_report.md").write_text("\n".join(out), encoding="utf-8")


def counts(d) -> str:
    """{'bare': 2, 'infix_in': 4} -> 'bare 2, infix in 4' for readable check readings."""
    return ", ".join(f"{str(k).replace('_', ' ')} {v}" for k, v in dict(d).items())
