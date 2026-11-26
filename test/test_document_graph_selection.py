"""Document inventory, source integrity, fallback and cache freshness regressions."""
import copy
import os
import unittest
from unittest.mock import patch

from app.repository import document_graphs
from app.repository.knowledge_pipeline.store import read_json, write_json
from test import test_graph_networks as networks


class DocumentGraphSelectionTests(unittest.TestCase):
    source = networks.GraphNetworkTests.source
    create_run = networks.GraphNetworkTests.create_run

    def setUp(self):
        networks.GraphNetworkTests.setUp(self)
        self.stack.enter_context(patch.object(document_graphs, "_store", return_value=self.runs))
        for name in ("_summaries", "_graphs", "_composed", "_unusable", "_signature_memo"):
            self.stack.enter_context(patch.dict(getattr(document_graphs, name), clear=True))
        # Tests rewrite run files within milliseconds; production reuses signatures briefly.
        self.stack.enter_context(patch.object(document_graphs, "SIGNATURE_TTL_SECONDS", 0))

    def created_at(self, run_id, value):
        path = self.runs.path(run_id) / "inputs.json"
        inputs = read_json(path)
        write_json(path, {**inputs, "created_at": value})

    def newer_run(self, material, file_id, original, graph, day=26):
        locator = f"workbench:material/{material}/file/{file_id}"
        run_id = self.runs.create([{"path": original, "title": "newer", "locator": locator}],
                                  {"ontology": {"version": "newer"}}, "test")["run_id"]
        path = self.runs.path(run_id)
        write_json(path / "graph_input.json", copy.deepcopy(graph))
        self.runs.state(path, "awaiting_review", "release")
        self.created_at(run_id, f"2026-11-{day:02}T00:00:00Z")
        return run_id

    def test_released_graph_without_draft_is_visible_and_refreshes(self):
        run_id, material, _, _, graph = self.create_run()
        path = self.runs.path(run_id)
        release = path / "release" / "graph.json"
        write_json(release, graph)
        self.runs.state(path, "released", "release", release_path="release")
        (path / "graph_input.json").unlink()
        listing = document_graphs.documents()["documents"][0]
        self.assertEqual((listing["status"], listing["concepts"]), ("ready", 2))
        self.assertEqual(len(document_graphs.compose([material], join=False)["entities"]), 2)
        graph["entities"][0]["label_original"] = "updated release concept"
        write_json(release, graph)
        self.assertEqual(document_graphs.search([material], "updated release", join=False)[0]["label_original"],
                         "updated release concept")

    def test_changed_original_invalidates_cached_graph_and_inventory(self):
        run_id, material, _, original, _ = self.create_run()
        document_graphs.compose([material], join=False)
        original.write_text("The registered original has been replaced.")
        view = document_graphs.compose([material], join=False)
        self.assertEqual(view["entities"], [])
        self.assertIn(run_id, {row["run_id"] for row in view["runs_skipped"]})
        self.assertEqual(document_graphs.documents()["documents"][0]["concepts"], 0)

    def test_changed_snapshot_invalidates_cached_run_and_falls_back(self):
        older, material, file_id, original, graph = self.create_run()
        self.created_at(older, "2026-11-20T00:00:00Z")
        newer = self.newer_run(material, file_id, original, graph)
        self.assertEqual(document_graphs.compose([material], join=False)["runs_used"][0]["run_id"], newer)
        path = self.runs.path(newer)
        snapshot = path / read_json(path / "inputs.json")["documents"][0]["input_path"]
        before = snapshot.stat()
        text = snapshot.read_text()
        snapshot.write_text("X" + text[1:])
        os.utime(snapshot, ns=(before.st_atime_ns, before.st_mtime_ns))
        view = document_graphs.compose([material], join=False)
        self.assertEqual([row["run_id"] for row in view["runs_used"]], [older])

    def test_deleted_registration_invalidates_cached_graph(self):
        _, material, file_id, _, _ = self.create_run()
        document_graphs.compose([material], join=False)
        from app.api import repository
        with repository.get_connection() as connection:
            connection.execute("DELETE FROM files WHERE id=?", (file_id,))
        self.assertEqual(document_graphs.compose([material], join=False)["entities"], [])

    def test_inputs_metadata_change_recomputes_selected_run(self):
        older, material, file_id, original, graph = self.create_run()
        self.created_at(older, "2026-11-20T00:00:00Z")
        newer = self.newer_run(material, file_id, original, graph)
        self.assertEqual(document_graphs.compose([material], join=False)["runs_used"][0]["run_id"], newer)
        self.created_at(older, "2026-11-27T00:00:00Z")
        self.assertEqual(document_graphs.compose([material], join=False)["runs_used"][0]["run_id"], older)

    def test_checkpoint_content_rewrite_refreshes_completed_run(self):
        run_id, material, _, _, graph = self.create_run()
        artifact = self.runs.path(run_id) / "processed" / "additional.json"
        extra = {**graph["entities"][1], "entity_id": "E3", "label_original": "third"}
        write_json(artifact, {"entities": [extra]})
        self.assertEqual(document_graphs.documents()["documents"][0]["concepts"], 3)
        document_graphs.compose([material], join=False)
        before = artifact.stat()
        artifact.write_text(artifact.read_text().replace('"third"', '"other"'))
        os.utime(artifact, ns=(before.st_atime_ns, before.st_mtime_ns))
        self.assertEqual(document_graphs.search([material], "other", join=False)[0]["label_original"], "other")
        self.assertEqual(document_graphs.search([material], "third", join=False), [])

    def test_malformed_newer_graph_does_not_abort_inventory_or_view(self):
        older, material, file_id, original, graph = self.create_run()
        self.created_at(older, "2026-11-20T00:00:00Z")
        newer = self.newer_run(material, file_id, original, graph)
        (self.runs.path(newer) / "graph_input.json").write_text("{")
        listing = document_graphs.documents()["documents"][0]
        self.assertEqual(listing["files"][0]["run_id"], older)
        view = document_graphs.compose([material], join=False)
        self.assertEqual([row["run_id"] for row in view["runs_used"]], [older])
        self.assertIn(newer, {row["run_id"] for row in view["runs_skipped"]})
        write_json(self.runs.path(newer) / "graph_input.json", graph)
        self.assertEqual(document_graphs.compose([material], join=False)["runs_used"][0]["run_id"], newer)

    def test_fallback_exhausts_bad_candidates_beyond_four(self):
        older, material, file_id, original, graph = self.create_run()
        self.created_at(older, "2026-11-10T00:00:00Z")
        bad = {self.newer_run(material, file_id, original, graph, day) for day in range(20, 26)}
        summaries = document_graphs._run_summaries()
        load = document_graphs._saved_graph

        def fail_newer(run_id):
            if run_id in bad:
                raise ValueError("Changed after inventory was read")
            return load(run_id)

        with patch.object(document_graphs, "_run_summaries", return_value=summaries), \
                patch.object(document_graphs, "_saved_graph", side_effect=fail_newer):
            view = document_graphs.compose([material], join=False)
        self.assertEqual([row["run_id"] for row in view["runs_used"]], [older])
        self.assertEqual({row["run_id"] for row in view["runs_skipped"]}, bad)

    def test_composed_results_cannot_mutate_cached_graph(self):
        _, material, _, _, _ = self.create_run()
        first = document_graphs.compose([material], join=False)
        first["entities"][0]["label_original"] = "caller mutation"
        first["entities"][0]["scope"]["place_id"] = "missing"
        first["runs_used"].clear()
        second = document_graphs.compose([material], join=False)
        self.assertEqual(second["entities"][0]["label_original"], "stone beater")
        self.assertEqual(len(second["runs_used"]), 1)
        self.assertNotEqual(second["entities"][0]["scope"]["place_id"], "missing")

    def test_excluded_candidates_do_not_inflate_selection_counts(self):
        older, material, file_id, original, graph = self.create_run()
        self.created_at(older, "2026-11-20T00:00:00Z")
        newer = self.newer_run(material, file_id, original, graph)
        write_json(self.runs.path(newer) / "decisions.json", [
            {"candidate_id": row["entity_id"], "decision": "reject", "at": "2026-11-27T00:00:00Z"}
            for row in graph["entities"]])
        self.assertEqual(document_graphs.documents()["documents"][0]["files"][0]["run_id"], older)
        self.assertEqual(document_graphs.compose([material], join=False)["runs_used"][0]["run_id"], older)

    def test_excluded_context_does_not_broaden_scoped_claims(self):
        run_id, material, _, _, _ = self.create_run()
        write_json(self.runs.path(run_id) / "decisions.json", [
            {"candidate_id": "E2", "decision": "reject", "at": "2026-11-27T00:00:00Z"}])
        view = document_graphs.compose([material], join=False)
        self.assertEqual(view["entities"], [])  # E1's declared place is the excluded E2.
        self.assertEqual(view["assertions"], [])

    def test_empty_running_run_preserves_document_processing_status(self):
        run_id, _, _, _, _ = self.create_run()
        path = self.runs.path(run_id)
        (path / "graph_input.json").unlink()
        self.runs.state(path, "running", "extraction")
        listing = document_graphs.documents()["documents"][0]
        self.assertEqual(listing["status"], "processing")
        self.assertEqual(listing["concepts"], 0)


if __name__ == "__main__":
    unittest.main()
