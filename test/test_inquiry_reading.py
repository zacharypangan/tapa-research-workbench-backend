"""The paper reader's reading-tools layer: tree depths, tree placement rules, parsers, and the layer itself."""
import copy
import json
import tempfile
import unittest
from pathlib import Path

from app.inquiry.paper_audit import build_paper_audit
from app.inquiry.reading import (acd_groups, acd_point, attach_reading, newick_children, place_on_tree, reading_layer,
                                 tree_depths)
from app.inquiry.release import build_view
from app.inquiry.store import InquiryStore

PACKAGE = Path(__file__).resolve().parent.parent / "docs" / "turmeric" / "k2010-audit"
READING = json.loads((PACKAGE / "reading.json").read_text(encoding="utf-8"))
FIG1 = [{"node_id": "AN", "parent_id": ""}, {"node_id": "RUK", "parent_id": "AN"}, {"node_id": "EF", "parent_id": "AN"},
        {"node_id": "EXF", "parent_id": "EF"}, {"node_id": "WMP", "parent_id": "EXF"}, {"node_id": "PHI", "parent_id": "WMP"},
        {"node_id": "CEMP", "parent_id": "EXF"}, {"node_id": "CMP", "parent_id": "CEMP"}, {"node_id": "EMP", "parent_id": "CEMP"},
        {"node_id": "OC", "parent_id": "EMP"}]
RULES = {"glottolog": {"RUK": "Rukai", "EMP": "Eastern Malayo-Polynesian", "OC": "Oceanic"}, "acd": {"CMP": "CMP"},
         "area": {"Philippines": ["PHI", "Malayo-Polynesian"]},
         "fallback": [{"node": "WMP", "within": "Malayo-Polynesian", "basis": "dotted group"}]}


class TreeTests(unittest.TestCase):
    def test_depths_follow_the_parents(self):
        depth = {n["node_id"]: n["depth"] for n in tree_depths(FIG1)}
        self.assertEqual((depth["AN"], depth["RUK"], depth["PHI"], depth["OC"]), (0, 1, 4, 5))

    def test_a_broken_tree_is_refused(self):
        for rows in ([{"node_id": "A", "parent_id": ""}, {"node_id": "B", "parent_id": ""}],
                     [{"node_id": "A", "parent_id": "B"}, {"node_id": "B", "parent_id": "A"}],
                     [{"node_id": "A", "parent_id": ""}, {"node_id": "B", "parent_id": "Z"}]):
            with self.assertRaises(ValueError):
                tree_depths(rows)

    def test_languages_go_to_the_deepest_named_node_by_the_first_rule_that_applies(self):
        depth = {n["node_id"]: n["depth"] for n in tree_depths(FIG1)}
        mp = ["Austronesian", "Malayo-Polynesian"]
        cases = {
            "tongan": ({"lineage": mp + ["Eastern Malayo-Polynesian", "Oceanic", "Tongan"]}, "OC", "glottolog"),
            "rukai": ({"lineage": ["Austronesian", "Rukai", "Tona"]}, "RUK", "glottolog"),
            "bima": ({"lineage": mp + ["Bima-Lembata"], "acd_group": "CMP"}, "CMP", "acd"),
            "isneg": ({"lineage": mp + ["Northern Luzon"], "acd_group": "WMP", "area": "Philippines"}, "PHI", "area"),
            "sasak": ({"lineage": mp + ["Bali-Sasak-Sumbawa"], "acd_group": "WMP", "area": "Indonesia"}, "WMP", "fallback"),
        }
        for name, (language, node, rule) in cases.items():
            placed = place_on_tree(language, RULES, depth)
            self.assertEqual((placed["node"], placed["rule"]), (node, rule), name)
        self.assertIsNone(place_on_tree({"lineage": ["Sino-Tibetan"]}, RULES, depth))


class ParserTests(unittest.TestCase):
    def test_glottolog_newick_children(self):
        newick = "(('A [aaaa1234]':1,'B [bbbb1234][abc]-l-':1)'Group [grou1234]':1,'Matu''uwal [mayr1237]':1)'Top [topp1234]':1;"
        self.assertEqual(newick_children(newick), [("Group", "grou1234"), ("Matu'uwal", "mayr1237")])

    def test_acd_groups_and_points(self):
        page = ('<a class="language Language" href="u1" title="Rukai">x</a>'
                '<td style="font-weight: bold" colspan="3">WMP</td><a class="language Language" href="u2" title="Isneg">x</a>'
                '<td colspan="3">CMP</td><a class="language Language" href="u3" title="Bimanese">x</a>')
        self.assertEqual(acd_groups(page), {"Rukai": "Formosan", "Isneg": "WMP", "Bimanese": "CMP"})
        self.assertEqual(acd_point('"latitude": 16.2176, "longitude": 121.878'), (16.2176, 121.878))


class BuiltDataTests(unittest.TestCase):
    """reading.json, as built from the package and open databases."""

    def test_fig1_matches_the_figure(self):
        tree = READING["trees"]["K10-F1"]
        self.assertEqual(tree["max_depth"], 6)
        by_id = {n["id"]: n for n in tree["nodes"]}
        self.assertEqual([by_id[k]["kind"] for k in ("AN-ETC", "AN-X", "WMP", "OC-X1")], ["ellipsis", "unlabelled", "geographic", "unlabelled"])
        filled = {f["node"]: f for f in tree["fill_ins"]}
        self.assertEqual(sorted(filled), ["AN", "EF", "OC"])
        self.assertIn("Atayalic", [a["name"] for a in filled["AN"]["added"]])

    def test_every_mapped_row_has_a_point_a_node_and_a_trail(self):
        rows = [r for k in ("K10-T1", "K10-T3", "K10-T4") for r in READING["tables"][k]["rows"]]
        self.assertEqual(len(rows), 40)
        for r in rows + READING["tables"]["K10-T5"]["rows"]:
            self.assertTrue(r["place"] and r["place"]["basis"], r["id"])
            self.assertTrue(r["trail"]["cited"]["source"], r["id"])
        for r in rows:
            self.assertTrue(r["node"] and r["node"]["basis"], r["id"])
        node = {r["label"]: r["node"]["id"] for r in rows}
        # The placements Ohya-sensei made by hand in his elevation chart, and the one this data changes (Sangil).
        self.assertEqual({k: node[k] for k in ("Rukai (Tona)", "Toba Batak", "Cebuano", "Bima", "Hawaiian", "Sangil")},
                         {"Rukai (Tona)": "AN-RUK", "Toba Batak": "WMP", "Cebuano": "WMP-PHI", "Bima": "CMP",
                          "Hawaiian": "OC", "Sangil": "WMP"})
        self.assertEqual(READING["tables"]["K10-T2"]["rows"], [])
        self.assertEqual(len(READING["tables"]["K10-T2"]["unmapped"]), 9)

    def test_fig8_and_fig9_carry_the_reconstructions_and_the_borrowing_arrows(self):
        tree = READING["trees"]["K10-F8"]
        by_id = {n["id"]: n for n in tree["nodes"]}
        self.assertEqual(tree["max_depth"], 3)
        self.assertEqual({k: [f["form"] for f in by_id[k]["forms"]] for k in ("POC-ADM", "POC-MIC", "POC-PN")},
                         {"POC-ADM": ["*pulak"], "POC-MIC": ["*pʷulaka"], "POC-PN": ["*pulaka"]})
        # The earlier Proto-Oceanic proposals sit on the root, marked as not printed in the figure.
        self.assertEqual([(f["form"], f["in_figure"]) for f in by_id["POC"]["forms"]],
                         [("*(m)pulaka", False), ("*bulaka", False), ("*buRaka", False)])
        filled = {f["node"]: f for f in tree["fill_ins"]}
        self.assertEqual(sorted(filled), ["POC", "POC-X2"])
        self.assertIn("side by side under Oceanic", filled["POC"]["differences"][0])
        fig9 = READING["trees"]["K10-F9"]
        self.assertEqual((fig9["same_tree_as"], fig9["nodes"]), ("K10-F8", tree["nodes"]))
        self.assertEqual([(a["from"], a["to"], a["route"]) for a in fig9["arrows"]],
                         [("POC-MIC", "POC-ADM", "R-CY3a"), ("POC-MIC", "POC-PN", "R-CY3b")])

    def test_table5_rows_carry_their_set_citations_and_source_checks(self):
        t5 = READING["tables"]["K10-T5"]
        self.assertEqual((len(t5["rows"]), len({r["row"] for r in t5["rows"]})), (61, 53))
        self.assertEqual(sorted({r["etymon"] for r in t5["rows"]}), ["A", "B", "C", "D", "E"])
        by_id = {r["id"]: r for r in t5["rows"]}
        # A row citing two works keeps both; 'Hidikata' and 'Sofus' are found under Hijikata and Christiansen.
        cited = {r["trail"]["cited"]["source"]: r["trail"]["cited"]["ref_id"] for r in t5["rows"]}
        self.assertEqual((cited["Hidikata 1984"], cited["Sofus 1975"]), ("hijikata1984", "sofus1975"))
        self.assertTrue(any(r["trail"]["also_cited"] for r in t5["rows"]))
        self.assertEqual([c["verdict"] for c in by_id["T5-02"]["trail"]["checks"]], ["supports"])
        # Places without a Glottolog languoid stay on the map but off the tree, and the table says so.
        unplaced = {r["label"] for r in t5["rows"] if not r["node"]}
        self.assertEqual(unplaced, {"Murilo", "Nama", "Papua New Guinea", "Philippines", "Pulusuk"})
        self.assertEqual([n["id"] for n in t5["notes"]][:2], ["Elevation", "Not on the tree"])
        # Look-ups that name no row (a protoform or a whole set) stay with the table.
        self.assertTrue(any(n["id"] == "Look-up" and "Bender" in n["text"] for n in t5["notes"]))
        for key, count in (("K10-F6", 23), ("K10-T6", 10)):
            self.assertEqual((READING["tables"][key]["rows"], len(READING["tables"][key]["unmapped"])), ([], count))

    def test_sections_hold_their_own_items_on_a_shared_page(self):
        sections = {s["id"]: s for s in READING["sections"]}
        alocasia, cyrtosperma = set(sections["alocasia"]["items"]), set(sections["cyrtosperma"]["items"])
        # Page 8 is shared: Table 4 and footnote 7 close Alocasia, footnote 8 and the next heading open Cyrtosperma.
        self.assertTrue({"K10-T4", "K10-T4-n1", "K10-fn07", "K10-p08-03"} <= alocasia)
        self.assertTrue({"K10-p08-h2", "K10-fn08"} <= cyrtosperma)
        self.assertFalse(alocasia & cyrtosperma)
        self.assertIn("K10-F1", sections["introduction"]["items"])
        self.assertEqual(sections["first-part"]["pages"], [1, 8])
        self.assertTrue({"K10-F1", "K10-T1", "K10-T4"} <= set(sections["first-part"]["items"]))
        self.assertTrue({"K10-F6", "K10-F8", "K10-F9"} <= cyrtosperma)
        self.assertTrue({"K10-T5", "K10-T6"} <= set(sections["turmeric"]["items"]))


class LayerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = InquiryStore(Path(self.tmp.name) / "inquiries")
        self.ref = build_paper_audit(self.store, PACKAGE)["inquiry"]["inquiry_id"]

    def tearDown(self):
        self.tmp.cleanup()

    def test_the_layer_reaches_the_view_and_changes_no_evidence(self):
        before = build_view(self.store, self.ref, True)
        result = attach_reading(self.store, self.ref, READING)
        self.assertEqual((result["trees"], result["tables"], result["rows"]), (3, 7, 101))
        after = build_view(self.store, self.ref, True)
        self.assertEqual(sorted(after["reading"]["tables"]), ["K10-F6", "K10-T1", "K10-T2", "K10-T3", "K10-T4", "K10-T5", "K10-T6"])
        self.assertEqual(sorted(after["reading"]["trees"]), ["K10-F1", "K10-F8", "K10-F9"])
        self.assertEqual(after["reading"]["elevation_tree"], "K10-F1")
        self.assertIn("Nothing here was written by a model", after["reading"]["note"])
        for old, new in zip(before["findings"], after["findings"]):
            self.assertEqual((old["evidence"], old.get("audit"), old["review"]), (new["evidence"], new.get("audit"), new["review"]))

    def test_bad_data_is_refused_without_change(self):
        revision = self.store.get(self.ref)["revision"]
        bad_item = {**READING, "tables": {"K10-T99": {"rows": []}}}
        bad_node = copy.deepcopy(READING)
        bad_node["tables"]["K10-T1"]["rows"][0]["node"]["id"] = "NOPE"
        bad_point = copy.deepcopy(READING)
        bad_point["tables"]["K10-T1"]["rows"][0]["place"]["lat"] = 123
        bad_section = copy.deepcopy(READING)
        bad_section["sections"][0]["items"].append("K10-NOPE")
        bad_arrow = copy.deepcopy(READING)
        bad_arrow["trees"]["K10-F9"]["arrows"][0]["to"] = "NOPE"
        for bad in (bad_item, bad_section):
            with self.assertRaises(KeyError):
                attach_reading(self.store, self.ref, bad)
        for bad in (bad_node, bad_point, bad_arrow):
            with self.assertRaises(ValueError):
                attach_reading(self.store, self.ref, bad)
        self.assertEqual(self.store.get(self.ref)["revision"], revision)
        labels = {i for s in READING["sections"] for i in s["items"]}
        self.assertEqual(reading_layer(READING, labels)["method"], "paper-reading-tools/1")


if __name__ == "__main__":
    unittest.main()
