"""The K2010 claim audit: a complete, resolvable package becomes a private, all-draft inquiry."""
import csv
import hashlib
import importlib.util
import json
import re
import shutil
import tempfile
import unittest
from pathlib import Path

from app.inquiry.paper_audit import FILES, VERDICTS, attach_paper, build_paper_audit, load_package
from app.inquiry.release import build_view
from app.inquiry.store import InquiryStore
from app.inquiry.view_extras import add_exploration_fields

ROOT = Path(__file__).resolve().parent.parent
PACKAGE = ROOT / "docs" / "turmeric" / "k2010-audit"


def rows(name):
    with (PACKAGE / name).open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def package_digest():
    return hashlib.sha256(b"".join((PACKAGE / name).read_bytes() for name in sorted(FILES))).hexdigest()


class PaperAuditPackageTests(unittest.TestCase):
    def test_every_item_has_a_verdict_and_every_link_resolves(self):
        data = load_package(PACKAGE)
        claim_ids = {c["id"] for c in data["claims"]}
        self.assertEqual(len(claim_ids), 148)
        self.assertEqual({v["item_id"] for v in data["verdicts"]}, claim_ids)
        items = claim_ids | {f["item_id"] for f in data["figures"]} | {t["item_id"] for t in data["tables"]}
        self.assertEqual(len(data["figures"]), 16)
        self.assertEqual(len(data["tables"]), 6)
        findings = PACKAGE.parent / "findings"
        known = set(items)
        known |= {r["extract_id"] for r in data["source_extracts"]}
        known |= {"check:" + c["id"] for c in data["checks"]}
        known |= {r["disc_id"] for r in data["discrepancies"]}
        known |= {"ref:" + r["ref_id"] for r in data["references"]}
        for path, key in (("k2010/discrepancies.csv", "disc_id"), ("context_facts.csv", "fact_id"),
                          ("figure_checks/differences.csv", "diff_id"), ("k2010/forms.csv", "ID"),
                          ("k2010/protoforms.csv", "ID")):
            with (findings / path).open(encoding="utf-8", newline="") as handle:
                known |= {r[key] for r in csv.DictReader(handle)}
        unresolved = [(r["item_id"], r["target"]) for r in data["trace"] if r["target"] not in known]
        self.assertEqual(unresolved, [])
        for row in data["verdicts"]:
            self.assertIn(row["verdict"], VERDICTS)
            if row["verdict"] in ("leap", "not_checkable"):
                self.assertTrue(row["missing_step"] or row["would_settle"], row["item_id"])
            if row["verdict"] not in ("framing", "author_speculation", "not_checkable"):
                self.assertTrue(row["evidence"], row["item_id"])

    def test_excerpts_are_short_and_checks_are_current(self):
        self.assertTrue(all(len(r["excerpt"]) <= 300 for r in rows("source_extracts.csv")))
        spec = importlib.util.spec_from_file_location("k2010_audit_checks", PACKAGE / "checks.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        expected = json.dumps(module.build(), ensure_ascii=False, indent=1) + "\n"
        self.assertEqual((PACKAGE / "checks.json").read_text(encoding="utf-8"), expected)


class PaperAuditBuildTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.store = InquiryStore(Path(self.tmp.name) / "a")

    def test_builds_a_private_draft_inquiry_and_makes_no_release(self):
        before = package_digest()
        result = build_paper_audit(self.store, PACKAGE)
        inquiry = result["inquiry"]
        self.assertEqual((inquiry["label"], inquiry["visibility"], inquiry["type"]), ("k2010-claim-audit", "private", "replicate"))
        self.assertFalse(result["release_created"])
        ref = inquiry["inquiry_id"]
        claims = self.store.items(ref, "claims")
        self.assertEqual(len(claims), 148 + 16 + 6)
        for collection in ("claims", "records", "links"):
            self.assertTrue(all(i["review"]["status"] == "draft" for i in self.store.items(ref, collection).values()))
        self.assertFalse((self.store.path(ref) / "releases").exists())
        verdicts = {r["item_id"]: r["verdict"] for r in rows("verdicts.csv")}
        for claim in claims.values():
            self.assertTrue(claim["evidence_summary"].startswith("Verdict: "))
            if claim["label"] in verdicts:
                self.assertEqual(claim["audit"]["verdict"], verdicts[claim["label"]])
        self.assertEqual(package_digest(), before)

    def test_the_sentence_named_in_the_request_is_traced(self):
        ref = build_paper_audit(self.store, PACKAGE)["inquiry"]["inquiry_id"]
        claims = {c["label"]: c for c in self.store.items(ref, "claims").values()}
        records = self.store.items(ref, "records")
        links = self.store.items(ref, "links").values()

        def linked(label):
            return {(records[l["target_id"]]["label"], l["role"]) for l in links if l["claim_id"] == claims[label]["id"]}

        self.assertEqual(claims["K10-p06-03"]["audit"]["verdict"], "supported_held")
        self.assertIn(("X01", "key_example"), linked("K10-p06-03"))
        self.assertEqual(claims["K10-p06-04a"]["audit"]["verdict"], "follows_if")
        self.assertIn(("E08", "caveat"), linked("K10-p06-04a"))
        self.assertEqual(claims["K10-p06-04b"]["audit"]["verdict"], "partly_supported")
        self.assertIn(("E03", "counterpoint"), linked("K10-p06-04b"))
        analysis = claims["K10-p06-04b"]["analysis"]
        self.assertEqual(analysis["assessment"], "unresolved")
        self.assertTrue(analysis["discriminating_evidence"])
        self.assertEqual(claims["K10-p06-04a"]["depends_on"], [claims["K10-p06-03"]["id"]])

    def test_existing_label_is_refused_without_mutation(self):
        ref = build_paper_audit(self.store, PACKAGE)["inquiry"]["inquiry_id"]
        path = self.store.path(ref)
        before = {p.name: p.read_bytes() for p in path.iterdir() if p.is_file()}
        with self.assertRaises(ValueError):
            build_paper_audit(self.store, PACKAGE)
        self.assertEqual({p.name: p.read_bytes() for p in path.iterdir() if p.is_file()}, before)

    def test_incomplete_package_fails_before_creating_an_inquiry(self):
        broken = Path(self.tmp.name) / "broken"
        shutil.copytree(PACKAGE, broken)
        with (broken / "verdicts.csv").open(encoding="utf-8") as handle:
            lines = handle.readlines()
        (broken / "verdicts.csv").write_text("".join(lines[:-1]), encoding="utf-8")
        (broken / "paper.json").write_text(
            (PACKAGE / "paper.json").read_text(encoding="utf-8").replace('"../findings"', json.dumps(str(PACKAGE.parent / "findings"))),
            encoding="utf-8")
        with self.assertRaises(ValueError):
            build_paper_audit(self.store, broken)
        self.assertEqual(self.store.list(), [])

    def test_rebuild_is_reproducible(self):
        def snapshot(store):
            ref = build_paper_audit(store, PACKAGE)["inquiry"]["inquiry_id"]
            claims = store.items(ref, "claims")
            records = store.items(ref, "records")
            label = {k: v["label"] for k, v in claims.items()}
            rlabel = {k: f'{v["type"]}:{v["label"]}' for k, v in records.items()}
            return (sorted((c["label"], c["statement"], c["evidence_summary"], json.dumps(c["audit"], sort_keys=True),
                            tuple(label[d] for d in c["depends_on"])) for c in claims.values()),
                    sorted((rlabel[k], json.dumps(r["fields"], sort_keys=True, ensure_ascii=False)) for k, r in records.items()),
                    sorted((label[l["claim_id"]], rlabel[l["target_id"]], l["role"]) for l in store.items(ref, "links").values()))

        self.assertEqual(snapshot(self.store), snapshot(InquiryStore(Path(self.tmp.name) / "b")))

    def test_a_local_release_view_carries_every_item(self):
        ref = build_paper_audit(self.store, PACKAGE)["inquiry"]["inquiry_id"]
        view = add_exploration_fields(build_view(self.store, ref, True), self.store, ref, True)
        release = self.store.save_release(ref, view, "test", True)
        snapshot = self.store.release_view(ref, release["release_id"])
        text = json.dumps(snapshot, ensure_ascii=False)
        for label in ("K10-p06-03", "K10-F13", "K10-T5", "K10-fn12"):
            self.assertIn(label, text)
        self.assertIn("Verdict: Partly supported.", text)


    def test_the_paper_and_its_boxes_reach_the_edition(self):
        ref = build_paper_audit(self.store, PACKAGE)["inquiry"]["inquiry_id"]
        anchors = json.loads((PACKAGE / "anchors.json").read_text(encoding="utf-8"))
        result = attach_paper(self.store, ref, anchors, material_id="mat-1", file_id="file-1",
                              pdf_sha256=anchors["pdf_sha256"])
        self.assertEqual((result["placed"], result["unplaced"]), (170, []))
        view = add_exploration_fields(build_view(self.store, ref, True), self.store, ref, True)
        snapshot = self.store.release_view(ref, self.store.save_release(ref, view, "test", True)["release_id"])
        paper = snapshot["paper"]
        self.assertEqual((paper["material_id"], paper["file_id"], paper["page_count"]), ("mat-1", "file-1", 20))
        findings = {f["id"]: f for f in snapshot["findings"]}
        self.assertEqual(set(paper["items"]), set(findings))
        for label, item in paper["items"].items():
            self.assertEqual(item["verdict"], findings[label]["audit"]["verdict"])
            self.assertEqual(item["kind"], "figure" if re.fullmatch(r"K10-F\d+", label)
                             else "table" if re.fullmatch(r"K10-T\d+", label) else "statement")
            for page, x0, y0, x1, y1 in item["rects"]:
                self.assertTrue(1 <= page <= 20 and 0 <= x0 < x1 <= 1 and 0 <= y0 < y1 <= 1)
        # Coordinates and verdicts only: no sentence of the paper travels with the boxes.
        boxes = json.dumps(paper, ensure_ascii=False)
        for row in rows("claims.csv"):
            self.assertNotIn(row["starts_with"][:30], boxes)

    def test_bad_boxes_are_refused_without_mutation(self):
        ref = build_paper_audit(self.store, PACKAGE)["inquiry"]["inquiry_id"]
        revision = self.store.get(ref)["revision"]
        good = json.loads((PACKAGE / "anchors.json").read_text(encoding="utf-8"))
        stranger = json.loads(json.dumps(good))
        stranger["items"]["K10-p99-01"] = stranger["items"]["K10-p01-01"]
        off_page = json.loads(json.dumps(good))
        off_page["items"]["K10-p01-01"]["rects"] = [[21, 0.1, 0.1, 0.2, 0.2]]
        for anchors, sha in ((stranger, None), (off_page, None), (good, "0" * 64)):
            with self.assertRaises(ValueError):
                attach_paper(self.store, ref, anchors, material_id="m", file_id="f", pdf_sha256=sha)
        self.assertEqual(self.store.get(ref)["revision"], revision)
        self.assertNotIn("paper", self.store.get(ref)["presentation"])


if __name__ == "__main__":
    unittest.main()
