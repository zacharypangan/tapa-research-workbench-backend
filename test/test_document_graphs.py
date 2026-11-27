"""One current graph per document, on-demand composition and joining similar concepts (TUR-G3)."""
import copy
import unittest
from unittest.mock import patch

from app.repository import concept_matching, document_graphs
from app.repository.knowledge_pipeline.store import write_json
from test import test_graph_networks as networks


def summary(run_id, created, count, *, cancelled=False, status="awaiting_review", key=("m1", "f1")):
    return {"run_id": run_id, "created_at": created, "cancelled": cancelled, "status": status,
            "files": [key], "concepts": {key: count}}


class ChooseRunTests(unittest.TestCase):
    def test_newest_working_run_wins_unless_it_is_much_smaller(self):
        rows = [summary("old", "2026-11-15", 100), summary("new", "2026-11-26", 60)]
        self.assertEqual(document_graphs.choose_runs(rows)[("m1", "f1")]["run_id"], "new")
        rows = [summary("old", "2026-11-15", 100), summary("tiny", "2026-11-26", 2)]
        self.assertEqual(document_graphs.choose_runs(rows)[("m1", "f1")]["run_id"], "old")

    def test_cancelled_and_empty_runs_are_never_chosen(self):
        rows = [summary("old", "2026-11-15", 10), summary("dup", "2026-11-26", 50, cancelled=True),
                summary("empty", "2026-11-27", 0)]
        self.assertEqual(document_graphs.choose_runs(rows)[("m1", "f1")]["run_id"], "old")


def entity(entity_id, label, kind="Concept", run="r1"):
    return {"entity_id": entity_id, "entity_type": kind, "label_original": label, "source_id": run + ":S",
            "origin_run_id": run, "evidence_ids": [entity_id + ":ev"]}


class ConceptMatchingTests(unittest.TestCase):
    def test_names_join_across_documents_ignoring_case_and_diacritics(self):
        graph = {"entities": [entity("a", "Kúnij"), entity("b", "kunij", run="r2"), entity("c", "kunij", run="r1"),
                              entity("d", "Yap", "Place", run="r2")], "assertions": []}
        groups = concept_matching.concept_groups(graph)
        self.assertEqual(len(groups), 1)
        self.assertEqual(groups[0]["entity_ids"], ["a", "b", "c"])
        self.assertEqual(groups[0]["reasons"], ["same name"])

    def test_word_forms_join_only_in_the_same_language(self):
        entities = [entity("f1", "rang", "WordForm"), entity("f2", "rang", "WordForm", run="r2"),
                    entity("f3", "rang", "WordForm", run="r3"),
                    entity("l1", "Woleaian", "Language"), entity("l2", "Woleai", "Language", run="r2"),
                    entity("l3", "Yapese", "Language", run="r3")]
        assertions = [{"subject_id": "f1", "predicate": "attested_in_variety", "object_id": "l1"},
                      {"subject_id": "f2", "predicate": "attested_in_variety", "object_id": "l2"},
                      {"subject_id": "f3", "predicate": "attested_in_variety", "object_id": "l3"}]
        groups = concept_matching.concept_groups({"entities": entities, "assertions": assertions})
        forms = [g for g in groups if g["entity_type"] == "WordForm"]
        self.assertEqual([g["entity_ids"] for g in forms], [["f1", "f2"]])
        self.assertIn(["l1", "l2"], [g["entity_ids"] for g in groups])

    def test_form_without_language_joins_only_when_known_languages_agree(self):
        entities = [entity("y", "reng", "WordForm"), entity("p", "reng", "WordForm", run="r2"),
                    entity("u", "reng", "WordForm", run="r3"), entity("k", "kesol", "WordForm"),
                    entity("k2", "kesol", "WordForm", run="r3"),
                    entity("ly", "Yap", "Language"), entity("lp", "Palau", "Language", run="r2"),
                    entity("lp2", "PALAU", "Language")]
        assertions = [{"subject_id": "y", "predicate": "attested_in_variety", "object_id": "ly"},
                      {"subject_id": "p", "predicate": "attested_in_variety", "object_id": "lp"},
                      {"subject_id": "k", "predicate": "attested_in_variety", "object_id": "lp2"}]
        groups = {tuple(g["entity_ids"]) for g in concept_matching.concept_groups({"entities": entities, "assertions": assertions})
                  if g["entity_type"] == "WordForm"}
        self.assertEqual(groups, {("k", "k2")})  # reng: Yapese and Palauan disagree, so nothing joins

    def test_dictionary_language_codes_match_names(self):
        self.assertEqual(concept_matching.normalize_language("CHK"), concept_matching.normalize_language("Trukese"))
        self.assertEqual(concept_matching.normalize_language("Woleaian (Faraulep dialect)"), "woleaian")
        for ambiguous in ("MAL", "TBB", "NGD"):
            self.assertEqual(concept_matching.normalize_language(ambiguous), ambiguous.lower())

    def test_near_identical_spellings_join_but_short_names_do_not(self):
        graph = {"entities": [entity("a", "Alexanderson", "Person"), entity("b", "Alexandersson", "Person", run="r2"),
                              entity("c", "taro"), entity("d", "tara", run="r2")], "assertions": []}
        groups = concept_matching.concept_groups(graph)
        self.assertEqual([g["entity_ids"] for g in groups], [["a", "b"]])
        self.assertEqual(groups[0]["reasons"], ["near-identical spelling"])

    def test_join_graph_merges_nodes_and_preserves_source_assertions_including_self_loops(self):
        graph = {"sources": [{"source_id": "r1:S", "title": "Doc one"}, {"source_id": "r2:S", "title": "Doc two"}],
                 "entities": [entity("a", "turmeric"), entity("b", "Turmeric", run="r2"),
                              entity("x", "Yap", "Place"), entity("y", "Palau", "Place", run="r2")],
                 "assertions": [{"assertion_id": "1", "subject_id": "a", "predicate": "found_in", "object_id": "x"},
                                {"assertion_id": "2", "subject_id": "b", "predicate": "found_in", "object_id": "y"},
                                {"assertion_id": "3", "subject_id": "a", "predicate": "same", "object_id": "b"}],
                 "alignments": []}
        joined = concept_matching.join_graph(graph, concept_matching.concept_groups(graph))
        node = next(e for e in joined["entities"] if e.get("joined"))
        self.assertEqual({row["source_title"] for row in node["joined_from"]}, {"Doc one", "Doc two"})
        self.assertEqual(sorted(e["entity_id"] for e in joined["entities"] if not e.get("joined")), ["x", "y"])
        self.assertEqual([(r["subject_id"], r["object_id"]) for r in joined["assertions"]],
                         [(node["entity_id"], "x"), (node["entity_id"], "y"), (node["entity_id"], node["entity_id"])])
        self.assertEqual(joined["assertions"][2]["origin_subject_id"], "a")
        self.assertEqual(joined["assertions"][2]["origin_object_id"], "b")
        self.assertEqual({row["source_id"] for row in node["joined_from"]}, {"r1:S", "r2:S"})
        self.assertEqual({row["origin_run_id"] for row in node["joined_from"]}, {"r1", "r2"})
        self.assertEqual(joined["joined_groups"], 1)
        self.assertNotIn("joined", graph["entities"][0])  # the source graph is untouched

    def test_distinct_types_and_taxonomic_ranks_never_collapse_on_a_name(self):
        kinds = ("Concept", "Sense", "Referent", "Material", "Taxon", "Plant", "Species", "ActivityType")
        entities = [entity(f"{kind}:{run}", "turmeric", kind, run=run) for kind in kinds for run in ("r1", "r2")]
        groups = concept_matching.concept_groups({"entities": entities})
        self.assertEqual({tuple(group["entity_ids"]) for group in groups},
                         {(f"{kind}:r1", f"{kind}:r2") for kind in kinds})
        a, b = entity("a", "Curcuma", "Taxon"), entity("b", "Curcuma", "Taxon", run="r2")
        a["scope"], b["scope"] = {"taxon_rank": "genus"}, {"rank": "species"}
        self.assertEqual(concept_matching.concept_groups({"entities": [a, b]}), [])

    def test_physical_objects_contexts_and_event_records_remain_source_local(self):
        for kind in ("ToolInstance", "Artifact", "ArchaeologicalObject", "Assemblage", "FindContext", "RecoveryRecord",
                     "ProductionCase", "Observation", "EventRecord", "Activity", "MaterialBatch", "LinguisticAttestation"):
            with self.subTest(kind=kind):
                rows = [entity("a", "same reported name", kind), entity("b", "same reported name", kind, run="r2")]
                self.assertEqual(concept_matching.concept_groups({"entities": rows}), [])
        for kind in ("ToolForm", "ActivityType"):
            rows = [entity("a", "same category", kind), entity("b", "same category", kind, run="r2")]
            self.assertEqual(concept_matching.concept_groups({"entities": rows})[0]["entity_ids"], ["a", "b"])

    def test_fuzzy_taxonomic_or_generic_names_are_not_joined(self):
        for kind in ("Taxon", "Plant", "Species", "PlantTaxon", "Concept", "Activity"):
            with self.subTest(kind=kind):
                rows = [entity("a", "Curcuma domestica", kind), entity("b", "Curcuma domestics", kind, run="r2")]
                self.assertEqual(concept_matching.concept_groups({"entities": rows}), [])

    def test_word_form_keys_preserve_phonemic_and_reconstruction_marks(self):
        spellings = ("reng", "réng", "reŋ", "rengʔ", "rengː", "*reng", "reng’", "reng'", "rengʷ")
        rows = [entity(str(index), spelling, "WordForm", run=f"r{index}") for index, spelling in enumerate(spellings)]
        rows.append(entity("decomposed", "re\u0301ng", "WordForm", run="r20"))
        rows.append(entity("language", "Yapese", "Language"))
        assertions = [{"subject_id": row["entity_id"], "predicate": "attested_in_variety", "object_id": "language"}
                      for row in rows if row["entity_type"] == "WordForm"]
        groups = concept_matching.concept_groups({"entities": rows, "assertions": assertions})
        self.assertEqual([group["entity_ids"] for group in groups], [["1", "decomposed"]])

    def test_unknown_languages_require_a_compatible_unambiguous_known_anchor(self):
        unknown = [entity("u1", "kesol", "WordForm"), entity("u2", "kesol", "WordForm", run="r2")]
        self.assertEqual(concept_matching.concept_groups({"entities": unknown}), [])
        known = entity("known", "kesol", "WordForm", run="r3")
        known["scope"] = {"place": "Palau"}
        for row in unknown:
            row["scope"] = {"place": "Yap"}
        graph = {"entities": unknown + [known, entity("language", "Palauan", "Language")],
                 "assertions": [{"subject_id": "known", "predicate": "attested_in_variety", "object_id": "language"}]}
        self.assertEqual(concept_matching.concept_groups(graph), [])
        graph["entities"] += [entity("known2", "kesol", "WordForm", run="r4"), entity("language2", "Yapese", "Language")]
        graph["assertions"].append({"subject_id": "known2", "predicate": "attested_in_variety", "object_id": "language2"})
        self.assertEqual(concept_matching.concept_groups(graph), [])

    def test_guchol_and_kesol_match_without_guessing_ambiguous_dictionary_codes(self):
        rows = [entity("g1", "guchol", "WordForm"), entity("g2", "guchol", "WordForm", run="r2"),
                entity("k1", "kesol", "WordForm"), entity("k2", "kesol", "WordForm", run="r2"),
                entity("y1", "YAP", "Language"), entity("y2", "Yapese", "Language", run="r2"),
                entity("p1", "Palau", "Language")]
        assertions = [{"subject_id": "g1", "predicate": "attested_in_variety", "object_id": "y1"},
                      {"subject_id": "g2", "predicate": "attested_in_variety", "object_id": "y2"},
                      {"subject_id": "k1", "predicate": "attested_in_variety", "object_id": "p1"}]
        groups = concept_matching.concept_groups({"entities": rows, "assertions": assertions})
        self.assertEqual({tuple(group["entity_ids"]) for group in groups if group["entity_type"] == "WordForm"},
                         {("g1", "g2"), ("k1", "k2")})
        mal1, mal2 = entity("mal1", "MAL", "Language"), entity("mal2", "MAL", "Language", run="r2")
        mal1["label_en"], mal2["label_en"] = "Malay", "Malayalam"
        self.assertEqual(concept_matching.concept_groups({"entities": [mal1, mal2]}), [])

    def test_repeated_mentions_in_one_document_become_one_node(self):
        rows = [entity(f"g{i}", "Guam", "Language") for i in range(3)] + [entity("p", "Guam", "Place")]
        groups = concept_matching.concept_groups({"entities": rows})
        self.assertEqual([g["entity_ids"] for g in groups], [["g0", "g1", "g2"]])
        self.assertEqual((groups[0]["account_count"], groups[0]["reasons"]), (1, ["the same name repeated in this source"]))
        joined = concept_matching.join_graph({"entities": rows, "assertions": [], "sources": []}, groups)
        self.assertEqual((joined["shared_groups"], joined["repeat_groups"], len(joined["entities"])), (0, 1, 2))

    def test_same_spelling_in_different_languages_stays_apart_inside_one_document(self):
        rows = [entity("t", "ango", "WordForm"), entity("s", "ango", "WordForm"),
                entity("lt", "Tongan", "Language"), entity("ls", "Samoan", "Language")]
        assertions = [{"subject_id": "t", "predicate": "attested_in_variety", "object_id": "lt"},
                      {"subject_id": "s", "predicate": "attested_in_variety", "object_id": "ls"}]
        groups = concept_matching.concept_groups({"entities": rows, "assertions": assertions})
        self.assertFalse(any({"t", "s"} <= set(g["entity_ids"]) for g in groups))

    def test_ocr_digits_hyphens_and_homonym_numbers_do_not_split_a_word_form(self):
        pairs = [("goco1", "gocol"), ("ga1owA", "galowA"), ("damu-damu", "damudamu"), ("rang1", "rang")]
        for left, right in pairs:
            with self.subTest(pair=(left, right)):
                rows = [entity("a", left, "WordForm"), entity("b", right, "WordForm", run="r2"),
                        entity("l", "Woleaian", "Language")]
                assertions = [{"subject_id": m, "predicate": "attested_in_variety", "object_id": "l"} for m in ("a", "b")]
                groups = concept_matching.concept_groups({"entities": rows, "assertions": assertions})
                self.assertEqual([g["entity_ids"] for g in groups], [["a", "b"]])
        rows = [entity("p", "*aŋo", "WordForm"), entity("r", "aŋo", "WordForm", run="r2"), entity("l", "POc", "Language")]
        assertions = [{"subject_id": m, "predicate": "attested_in_variety", "object_id": "l"} for m in ("p", "r")]
        self.assertEqual(concept_matching.concept_groups({"entities": rows, "assertions": assertions}), [])

    def test_accounts_are_documents_even_when_the_run_is_shared(self):
        a, b = entity("a", "turmeric"), entity("b", "turmeric")
        a["source_id"], b["source_id"] = "document-a", "document-b"
        self.assertEqual(concept_matching.concept_groups({"entities": [a, b]})[0]["account_count"], 2)
        b["source_id"], b["origin_run_id"] = "document-a", "another-run"
        # Two runs over one document merge for viewing but count as one account, never corroboration.
        same_document = concept_matching.concept_groups({"entities": [a, b]})
        self.assertEqual([(g["account_count"], g["reasons"]) for g in same_document], [(1, ["the same name repeated in this source"])])
        b.pop("source_id")
        self.assertEqual(concept_matching.concept_groups({"entities": [a, b]}), [])

    def test_conflicting_scope_time_or_place_cannot_be_bridged_by_an_unscoped_entity(self):
        for key in ("place_id", "time_id", "case_id", "period"):
            with self.subTest(key=key):
                a, bridge, b = entity("a", "same"), entity("bridge", "same", run="r2"), entity("b", "same", run="r3")
                a["scope"], b["scope"] = {key: "scope-a"}, {key: "scope-b"}
                groups = concept_matching.concept_groups({"entities": [a, bridge, b]})
                self.assertEqual(len(groups), 1)
                self.assertFalse({"a", "b"}.issubset(groups[0]["entity_ids"]))

    def test_scope_references_compare_reported_names_and_retain_conflicting_parent_scopes(self):
        a, b = entity("a", "same"), entity("b", "same", run="r2")
        p1, p2 = entity("p1", "Yap", "Place"), entity("p2", "Yap", "Place", run="r2")
        a["scope"], b["scope"] = {"place_id": "p1"}, {"place_id": "p2"}
        graph = {"entities": [a, b, p1, p2]}
        self.assertIn(["a", "b"], [group["entity_ids"] for group in concept_matching.concept_groups(graph)])
        p1["scope"], p2["scope"] = {"country": "Federated States of Micronesia"}, {"country": "another country"}
        self.assertEqual(concept_matching.concept_groups(graph), [])

    def test_explicit_nonidentity_and_negative_relations_block_transitive_joins(self):
        rows = [entity("a", "same"), entity("bridge", "same", run="r2"), entity("b", "same", run="r3")]
        for statement in ({"predicate": "different_from"}, {"predicate": "contradicts"},
                          {"predicate": "same_as", "polarity": "negative"}):
            with self.subTest(statement=statement):
                statement = {**statement, "subject_id": "a", "object_id": "b"}
                groups = concept_matching.concept_groups({"entities": rows, "assertions": [statement]})
                self.assertEqual(len(groups), 1)
                self.assertFalse({"a", "b"}.issubset(groups[0]["entity_ids"]))

    def test_joined_view_remaps_nested_entity_and_statement_scope_and_keeps_provenance(self):
        a, b, observer = entity("a", "same"), entity("b", "same", run="r2"), entity("observer", "other thing")
        a["original_id"], b["original_id"] = "original-a", "original-b"
        scope = {"entity_id": "a", "nested": {"participant_ids": ["a", "b"]}, "literal": "a"}
        observer["scope"] = copy.deepcopy(scope)
        statement = {"assertion_id": "source-assertion", "subject_id": "a", "object_id": "b", "predicate": "same",
                     "scope": copy.deepcopy(scope), "polarity": "positive", "evidence_ids": ["quoted-evidence"], "rationale": "source wording"}
        graph = {"entities": [a, b, observer], "assertions": [statement], "alignments": [copy.deepcopy(statement)],
                 "inferences": [copy.deepcopy(statement)], "supported_relationships": [copy.deepcopy(statement)]}
        original = copy.deepcopy(graph)
        joined = concept_matching.join_graph(graph, concept_matching.concept_groups(graph))
        node = next(row for row in joined["entities"] if row.get("joined"))
        expected_scope = {"entity_id": node["entity_id"], "nested": {"participant_ids": [node["entity_id"], node["entity_id"]]}, "literal": "a"}
        self.assertEqual(next(row for row in joined["entities"] if row["entity_id"] == "observer")["scope"], expected_scope)
        self.assertEqual({row["original_id"] for row in node["joined_from"]}, {"original-a", "original-b"})
        for field in ("assertions", "alignments", "inferences", "supported_relationships"):
            self.assertEqual(len(joined[field]), 1)
            row = joined[field][0]
            self.assertEqual(row["scope"], expected_scope)
            self.assertEqual(row["origin_scope"], scope)
            self.assertEqual((row["origin_subject_id"], row["origin_object_id"]), ("a", "b"))
            self.assertEqual(row["evidence_ids"], ["quoted-evidence"])
        self.assertEqual(graph, original)
        joined["assertions"][0]["evidence_ids"].append("view-only")
        self.assertEqual(graph, original)


class DocumentGraphTests(unittest.TestCase):
    setUp = networks.GraphNetworkTests.setUp
    source = networks.GraphNetworkTests.source
    create_run = networks.GraphNetworkTests.create_run

    def setUp(self):  # noqa: F811 - extend the borrowed fixture
        networks.GraphNetworkTests.setUp(self)
        self.stack.enter_context(patch.object(document_graphs, "_store", return_value=self.runs))
        for cache in ("_summaries", "_graphs", "_composed", "_unusable", "_signature_memo"):
            self.stack.enter_context(patch.dict(getattr(document_graphs, cache), clear=True))
        # Tests rewrite run files within milliseconds; production reuses signatures briefly.
        self.stack.enter_context(patch.object(document_graphs, "SIGNATURE_TTL_SECONDS", 0))

    def test_listing_shows_each_document_with_its_current_graph(self):
        run_id, material, file, _, _ = self.create_run()
        self.client.post("/api/v1/repository/materials", json={"title": "Reference only"})
        response = self.client.get("/api/v1/graph-networks/documents")
        self.assertEqual(response.status_code, 200, response.text)
        rows = {row["title"]: row for row in response.json()["documents"]}
        self.assertEqual(rows["Barkcloth paper"]["status"], "ready")
        self.assertEqual(rows["Barkcloth paper"]["files"][0]["run_id"], run_id)
        self.assertEqual(rows["Barkcloth paper"]["concepts"], 2)
        self.assertEqual(rows["Reference only"]["status"], "no_document")

    def test_owner_cancelled_newer_run_does_not_replace_the_working_graph(self):
        run_id, material, file, original, graph = self.create_run()
        locator = f"workbench:material/{material}/file/{file}"
        duplicate = self.runs.create([{"path": original, "title": "dup", "locator": locator}], {"ontology": {"version": "dup"}}, "test")["run_id"]
        write_json(self.runs.path(duplicate) / "graph_input.json", graph)
        self.runs.state(self.runs.path(duplicate), "failed", "ingest", cancelled=True)
        rows = self.client.get("/api/v1/graph-networks/documents").json()["documents"]
        self.assertEqual(rows[0]["files"][0]["run_id"], run_id)

    def test_two_documents_share_a_joined_concept(self):
        _, first, *_ = self.create_run("Barkcloth paper")
        _, second, *_ = self.create_run("Second paper")
        url = f"/api/v1/graph-networks/documents/view?material_id={first}&material_id={second}"
        joined = self.client.get(url).json()
        separate = self.client.get(url + "&join=false").json()
        self.assertEqual(len(separate["entities"]), 4)
        self.assertEqual(len(joined["entities"]), 2)  # stone beater and barkcloth, each from both papers
        self.assertTrue(all(row["joined"] for row in joined["entities"]))
        self.assertEqual(joined["joined_groups"], 2)
        self.assertEqual(len(joined["assertions"]), 4)  # both papers' statements now meet on the joined nodes
        self.assertTrue(joined["read_only"])
        hits = self.client.get(f"/api/v1/graph-networks/documents/search?material_id={first}&material_id={second}&q=BARK").json()
        self.assertEqual([hit["label_original"] for hit in hits["items"]], ["barkcloth"])

    def test_unreadable_chosen_run_falls_back_to_the_previous_one(self):
        older, material, file, original, graph = self.create_run()
        locator = f"workbench:material/{material}/file/{file}"
        newer = self.runs.create([{"path": original, "title": "newer", "locator": locator}], {"ontology": {"version": "v2"}}, "test")["run_id"]
        write_json(self.runs.path(newer) / "graph_input.json", copy.deepcopy(graph))
        self.runs.state(self.runs.path(newer), "awaiting_review", "release")
        snapshot = next(p for p in self.runs.path(newer).rglob("*") if p.is_file() and p.parent.name == "inputs")
        snapshot.write_text("altered")
        view = self.client.get(f"/api/v1/graph-networks/documents/view?material_id={material}").json()
        self.assertEqual([row["run_id"] for row in view["runs_used"]], [older])
        self.assertEqual(view["runs_skipped"][0]["run_id"], newer)

    def test_run_signature_is_reused_briefly_within_a_request(self):
        run_id, *_ = self.create_run()
        path = self.runs.path(run_id)
        with patch.object(document_graphs, "SIGNATURE_TTL_SECONDS", 60), \
                patch.object(document_graphs, "_compute_signature", wraps=document_graphs._compute_signature) as compute:
            first = document_graphs._signature(path)
            self.assertEqual(document_graphs._signature(path), first)
        self.assertEqual(compute.call_count, 1)

    def test_rejects_too_many_or_duplicate_documents(self):
        response = self.client.get("/api/v1/graph-networks/documents/view?material_id=a&material_id=a")
        self.assertEqual(response.status_code, 422)


if __name__ == "__main__":
    unittest.main()
