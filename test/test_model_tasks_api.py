"""Authenticated gateway/worker round trips using only an in-process ASGI app."""
import asyncio
import base64
import copy
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from fastapi import FastAPI
import httpx

from app.api import model_tasks as api
from app.repository.knowledge_pipeline.ontologies import ontology_template
from app.repository.knowledge_pipeline.processing import extraction_schema
from app.repository.model_tasks import LEASE_SECONDS, ModelTaskStore


GATEWAY = "fixture-gateway-" + "g" * 32
WORKER = "fixture-worker-" + "w" * 32
ROOT = "/api/v1"


class ModelTaskApiTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.now = 1000.0
        self.store = ModelTaskStore(Path(self.temporary.name) / "tasks", clock=lambda: self.now)
        self.environment = patch.dict(os.environ, {"MODEL_GATEWAY_TOKEN": GATEWAY, "MODEL_WORKER_TOKEN": WORKER})
        self.environment.start()
        self.store_patch = patch.object(api, "get_model_task_store", return_value=self.store)
        self.store_patch.start()
        self.poll_patch = patch.object(api, "POLL_SECONDS", 0.001)
        self.poll_patch.start()
        application = FastAPI()
        application.include_router(api.router, prefix=ROOT)
        self.client = httpx.AsyncClient(transport=httpx.ASGITransport(app=application, raise_app_exceptions=False),
                                        base_url="http://fixture.invalid")

    async def asyncTearDown(self):
        await self.client.aclose()
        self.poll_patch.stop()
        self.store_patch.stop()
        self.environment.stop()
        self.temporary.cleanup()

    async def post(self, path, body, token=WORKER):
        return await self.client.post(ROOT + path, json=body, headers={"Authorization": "Bearer " + token})

    async def claim(self, model="qwen3:8b", worker="fixture-worker"):
        return await self.post("/model-workers/claim", {"worker_id": worker, "capabilities": {"models": [model]}})

    async def enqueue(self, model="qwen3:8b", operation="chat", **kwargs):
        original = {"model": model, **({"messages": [{"role": "user", "content": "Private synthetic passage"}]} if operation == "chat" else kwargs)}
        if operation == "chat":
            original.update(kwargs)
        effective, timeout, audit = api.prepare_gateway_request(operation, original)
        return self.store.enqueue(operation, effective, timeout_seconds=timeout, request_audit=audit)

    @staticmethod
    def result_payload(task, result):
        return {"task_id": task["id"], "worker_id": task["worker_id"],
                "lease_token": task["lease_token"], "request_hash": task["request_hash"], "result": result}

    async def test_tokens_are_independent_and_both_required_to_enable_service(self):
        claim = {"worker_id": "fixture-worker", "capabilities": {"models": ["qwen3:8b"]}}
        self.assertEqual((await self.post("/model-workers/claim", claim, GATEWAY)).status_code, 401)
        self.assertEqual((await self.client.get(ROOT + "/model-workers/status", headers={"Authorization": "Bearer " + WORKER})).status_code, 401)
        self.assertEqual((await self.client.post(ROOT + "/model-workers/claim", json=claim)).status_code, 401)
        for changes in ({"MODEL_GATEWAY_TOKEN": ""}, {"MODEL_WORKER_TOKEN": "short"}, {"MODEL_WORKER_TOKEN": GATEWAY}):
            with self.subTest(changes=list(changes)), patch.dict(os.environ, changes):
                self.assertEqual((await self.post("/model-workers/claim", claim)).status_code, 503)

    async def test_no_worker_returns_503_without_queueing_or_echoing_input(self):
        response = await self.post("/model-gateway/api/chat", {"model": "qwen3:8b", "messages": [{"role": "user", "content": "Private synthetic passage"}]}, GATEWAY)
        self.assertEqual(response.status_code, 503)
        self.assertNotIn("Private synthetic passage", response.text)
        self.assertEqual(self.store.status()["pending_count"], 0)

    async def test_authenticated_health_reads_proof_without_submitting_inference(self):
        headers = {"Authorization": "Bearer " + GATEWAY}
        path = ROOT + "/model-gateway/health"
        self.assertEqual((await self.client.get(path)).status_code, 401)
        self.assertEqual((await self.client.get(path, headers={"Authorization": "Bearer " + WORKER})).status_code, 401)
        empty = await self.client.get(path, headers=headers)
        self.assertEqual(empty.status_code, 200)
        self.assertEqual(empty.headers["cache-control"], "no-store")
        self.assertFalse(empty.json()["models"]["qwen3:8b"]["ready"])
        self.assertEqual(self.store.status()["pending_count"], 0)
        await self.enqueue()
        task = (await self.claim()).json()["task"]
        result = {"model": "qwen3:8b", "done": True, "message": {"content": "Private fixture answer"}}
        self.assertEqual((await self.post("/model-workers/result", self.result_payload(task, result))).status_code, 200)
        await self.enqueue()
        before = self.store.status()["pending_count"]
        health = await self.client.get(path, headers=headers)
        self.assertTrue(health.json()["models"]["qwen3:8b"]["ready"])
        self.assertFalse(health.json()["models"]["qwen3-vl:8b-instruct"]["ready"])
        self.assertEqual(health.json()["models"]["qwen3:8b"]["last_success_at"], self.now)
        self.assertEqual(self.store.status()["pending_count"], before)
        self.assertNotIn("Private fixture answer", health.text)
        self.assertNotIn("Private synthetic passage", health.text)
        self.assertNotIn(task["lease_token"], health.text)

    async def test_duplicate_keys_nonfinite_and_unknown_fields_are_rejected(self):
        for raw in ('{"worker_id":"one","worker_id":"two"}', '{"worker_id":NaN}', '[]'):
            response = await self.client.post(ROOT + "/model-workers/claim", content=raw,
                headers={"Authorization": "Bearer " + WORKER, "Content-Type": "application/json"})
            self.assertEqual(response.status_code, 400)
        response = await self.post("/model-workers/claim", {"worker_id": "fixture-worker", "capabilities": {"models": ["qwen3:8b"]}, "url": "http://unexpected.invalid"})
        self.assertEqual(response.status_code, 422)

    async def test_claim_heartbeat_and_exact_acknowledgement_replay(self):
        await self.enqueue()
        task = (await self.claim()).json()["task"]
        heartbeat = await self.post("/model-workers/heartbeat", {"task_id": task["id"], "worker_id": task["worker_id"], "lease_token": task["lease_token"]})
        self.assertEqual(heartbeat.status_code, 200)
        self.assertEqual(set(heartbeat.json()), {"status", "lease_until", "deadline_at", "server_time"})
        result = {"model": "qwen3:8b", "done": True, "message": {"role": "assistant", "content": "Synthetic answer"}}
        payload = self.result_payload(task, result)
        self.assertEqual((await self.post("/model-workers/result", payload)).json(), {"status": "succeeded"})
        self.assertIsNone(self.store.get(task["id"])["body"])
        self.assertEqual((await self.post("/model-workers/result", payload)).status_code, 200)
        changed = copy.deepcopy(payload)
        changed["result"]["message"]["content"] = "Changed answer"
        self.assertEqual((await self.post("/model-workers/result", changed)).status_code, 409)
        status = await self.client.get(ROOT + "/model-workers/status", headers={"Authorization": "Bearer " + GATEWAY})
        self.assertEqual(status.status_code, 200)
        self.assertNotIn("Private synthetic passage", status.text)
        self.assertNotIn("Synthetic answer", status.text)
        self.assertNotIn(task["lease_token"], status.text)

    async def test_claim_and_heartbeat_replies_carry_the_backend_clock(self):
        """Workers measure leases from server_time, not their own wall clock (job 149: ~27 s steps)."""
        await self.enqueue()
        claim = (await self.claim()).json()
        task = claim["task"]
        self.assertEqual(claim["server_time"], self.now)
        self.assertEqual(task["lease_until"] - claim["server_time"], LEASE_SECONDS)
        self.now += 7
        heartbeat = (await self.post("/model-workers/heartbeat", {"task_id": task["id"], "worker_id": task["worker_id"],
                                                                  "lease_token": task["lease_token"]})).json()
        self.assertEqual(heartbeat["server_time"], self.now)
        self.assertEqual(heartbeat["lease_until"] - heartbeat["server_time"], LEASE_SECONDS)
        idle = (await self.claim(worker="fixture-other-worker")).json()
        self.assertEqual(idle, {"task": None, "poll_after_seconds": 2, "server_time": self.now})

    async def test_result_hash_stale_lease_and_terminal_tasks_are_conflicts(self):
        await self.enqueue()
        task = (await self.claim()).json()["task"]
        result = {"model": "qwen3:8b", "done": True, "message": {"content": "Synthetic answer"}}
        payload = self.result_payload(task, result)
        self.assertEqual((await self.post("/model-workers/result", {**payload, "request_hash": "0" * 64})).status_code, 409)
        self.assertEqual((await self.post("/model-workers/result", {**payload, "lease_token": "wrong-token-" + "x" * 32})).status_code, 409)
        self.now += 81
        self.assertEqual((await self.post("/model-workers/result", payload)).status_code, 409)
        await self.enqueue()
        failed = (await self.claim()).json()["task"]
        self.store.fail(failed["id"], failed["worker_id"], failed["lease_token"], "worker_error")
        self.assertEqual((await self.post("/model-workers/result", self.result_payload(failed, result))).status_code, 409)

    async def test_all_worker_failure_categories_are_accepted_by_broker(self):
        for category in sorted(api.FAILURE_CATEGORIES):
            with self.subTest(category=category):
                await self.enqueue()
                task = (await self.claim()).json()["task"]
                payload = {key: value for key, value in self.result_payload(task, {}).items() if key not in {"result", "request_hash"}}
                response = await self.post("/model-workers/failure", {**payload, "category": category})
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.json()["status"], "failed")

    async def test_gateway_embedding_roundtrip_preserves_input_hash_and_scrubs_payload(self):
        model = "qwen3-embedding:0.6b"
        await self.claim(model)
        original = {"model": model, "input": ["First private sentence", "Second private sentence"], "dimensions": 2}
        pending = asyncio.create_task(self.post("/model-gateway/api/embed", original, GATEWAY))
        try:
            task = None
            for _ in range(100):
                task = (await self.claim(model)).json()["task"]
                if task:
                    break
                await asyncio.sleep(0.005)
            self.assertIsNotNone(task)
            self.assertFalse(task["body"]["truncate"])
            result = {"model": model, "embeddings": [[1.0, 0.0], [0.0, 1.0]]}
            payload = self.result_payload(task, result)
            self.assertEqual((await self.post("/model-workers/result", payload)).status_code, 200)
            self.assertEqual((await self.post("/model-workers/result", payload)).status_code, 200)
            response = await asyncio.wait_for(pending, 2)
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.json()["embeddings"], result["embeddings"])
            audit = response.json()["workbench_model_audit"]
            self.assertEqual(audit["effective_request_sha256"], task["request_hash"])
            self.assertEqual(audit["requested_request_sha256"], api._digest("embed", original))
            self.assertIsNone(self.store.get(task["id"])["body"])
        finally:
            if not pending.done():
                pending.cancel()
                await asyncio.gather(pending, return_exceptions=True)

    async def gateway_failure(self, retryable, category="provider_http_error"):
        await self.claim()
        pending = asyncio.create_task(self.post("/model-gateway/api/chat", {"model": "qwen3:8b", "messages": [{"role": "user", "content": "Private synthetic passage"}]}, GATEWAY))
        try:
            task = None
            for _ in range(100):
                task = (await self.claim()).json()["task"]
                if task:
                    break
                await asyncio.sleep(0.005)
            self.assertIsNotNone(task)
            for attempt in range(3 if retryable else 1):
                if attempt:
                    self.now += 10  # past the retry backoff
                    task = None
                    for _ in range(100):
                        task = (await self.claim()).json()["task"]
                        if task:
                            break
                        await asyncio.sleep(0.005)
                failure = {"task_id": task["id"], "worker_id": task["worker_id"], "lease_token": task["lease_token"],
                           "category": category, "retryable": retryable}
                self.assertEqual((await self.post("/model-workers/failure", failure)).status_code, 200)
            return await asyncio.wait_for(pending, 2)
        finally:
            if not pending.done():
                pending.cancel()
                await asyncio.gather(pending, return_exceptions=True)

    async def test_permanent_worker_failure_is_422_so_callers_move_on(self):
        response = await self.gateway_failure(retryable=False)
        self.assertEqual(response.status_code, 422)
        self.assertNotIn("Private synthetic passage", response.text)

    async def test_admission_refusal_is_not_called_permanent(self):
        # A task whose deadline ran out in the queue is refused by the worker's admission check;
        # older workers report that as request_rejected, which a later attempt can fix.
        self.assertEqual((await self.gateway_failure(retryable=False, category="request_rejected")).status_code, 502)

    async def test_transient_worker_failure_stays_502(self):
        self.assertEqual((await self.gateway_failure(retryable=True)).status_code, 502)

    async def test_bad_vectors_truncation_and_wrong_model_are_rejected(self):
        await self.enqueue(model="qwen3-embedding:0.6b", operation="embed", input=["one", "two"], dimensions=2)
        task = (await self.claim("qwen3-embedding:0.6b")).json()["task"]
        for vectors in ([[1, 0]], [[1, 0], [1]], [[0, 0], [1, 0]], [[True, 0], [1, 0]], [[10**1000, 0], [1, 0]]):
            with self.subTest(vector_count=len(vectors)):
                response = await self.post("/model-workers/result", self.result_payload(task, {"model": "qwen3-embedding:0.6b", "embeddings": vectors}))
                self.assertEqual(response.status_code, 422)
        await self.enqueue()
        chat = (await self.claim(worker="fixture-chat-worker")).json()["task"]
        for result in ({"model": "qwen3:8b", "done": True, "done_reason": "length", "message": {"content": "Truncated"}},
                       {"model": "other", "done": True, "message": {"content": "Wrong model"}}):
            self.assertEqual((await self.post("/model-workers/result", self.result_payload(chat, result))).status_code, 422)

    async def test_a_label_request_may_accept_an_answer_cut_at_the_output_limit(self):
        vision = "qwen3-vl:8b-instruct"
        image = base64.b64encode(b"\x89PNG\r\n\x1a\nfixture").decode()
        messages = [{"role": "user", "content": "Label this", "images": [image]}]
        original = {"model": vision, "messages": messages, "options": {"num_predict": 256}}
        cut = {"model": vision, "done": True, "done_reason": "length",
               "message": {"role": "assistant", "content": "map; palau; scale"}}
        self.assertNotIn("accept_output_limit", api.prepare_gateway_request("chat", original)[2]["effective_policy"])
        embed = api.prepare_gateway_request("embed", {"model": "qwen3-embedding:0.6b", "input": ["x"]}, accept_output_limit=True)
        self.assertNotIn("accept_output_limit", embed[2]["effective_policy"])
        await self.claim(vision)
        pending = asyncio.create_task(self.client.post(ROOT + "/model-gateway/api/chat", json=original, headers={
            "Authorization": "Bearer " + GATEWAY, api.OUTPUT_LIMIT_HEADER: "1"}))
        try:
            task = None
            for _ in range(100):
                task = (await self.claim(vision)).json()["task"]
                if task:
                    break
                await asyncio.sleep(0.005)
            self.assertIsNotNone(task)
            self.assertIs(self.store.get(task["id"])["request_audit"]["effective_policy"]["accept_output_limit"], True)
            self.assertEqual((await self.post("/model-workers/result", self.result_payload(task, cut))).status_code, 200)
            response = await pending
        finally:
            pending.cancel()
        self.assertEqual(response.status_code, 200)
        self.assertEqual((response.json()["done_reason"], response.json()["message"]["content"]), ("length", "map; palau; scale"))
        # The same answer to a request that did not opt in is still incomplete.
        await self.enqueue(model=vision, messages=messages)
        strict = (await self.claim(vision)).json()["task"]
        self.assertEqual((await self.post("/model-workers/result", self.result_payload(strict, cut))).status_code, 422)
        self.assertEqual((await self.post("/model-workers/result", self.result_payload(strict, {**cut, "done_reason": ["length"]}))).status_code, 422)

    async def test_malformed_typed_inputs_produce_422_not_server_errors(self):
        for original in ({"model": [], "messages": []},
                         {"model": "qwen3:8b", "messages": [{"role": "user", "content": "Fixture"}], "options": {"num_ctx": 10**1000}}):
            self.assertEqual((await self.post("/model-gateway/api/chat", original, GATEWAY)).status_code, 422)
        response = await self.post("/model-workers/failure", {"category": []})
        self.assertEqual(response.status_code, 422)

    async def test_only_instruct_vision_model_and_approved_operations_are_accepted(self):
        image = base64.b64encode(b"\x89PNG\r\n\x1a\nfixture").decode()
        original = {"model": "qwen3-vl:8b-instruct", "messages": [{"role": "user", "content": "Describe", "images": [image]}]}
        effective, timeout, _ = api.prepare_gateway_request("chat", original)
        self.assertEqual(timeout, 50)
        self.assertFalse(effective["think"])
        for model in ("qwen3-vl:8b", "qwen3:8b", "unknown"):
            with self.subTest(model=model):
                response = await self.post("/model-gateway/api/chat", {**original, "model": model}, GATEWAY)
                self.assertEqual(response.status_code, 422)
        self.assertEqual((await self.post("/model-gateway/api/pull", {"model": "qwen3:8b"}, GATEWAY)).status_code, 404)

    async def test_oneof_branches_inherit_required_so_the_grammar_enforces_it(self):
        branch = lambda span: {"properties": {"span_id": {"const": span}, "start_token": {"type": "integer"},
                                              "end_token": {"type": "integer"}}}
        relation = [{"required": ["object"], "not": {"required": ["value"]}},
                    {"required": ["value"], "not": {"required": ["object"]}}]
        schema = {"type": "object", "required": ["mentions", "relations"], "properties": {
            "mentions": {"type": "array", "items": {
                "type": "object", "additionalProperties": False, "required": ["span_id", "start_token", "end_token"],
                "properties": {"span_id": {"type": "string"}, "start_token": {"type": "integer"}, "end_token": {"type": "integer"}},
                "oneOf": [branch("S1"), branch("S2")]}},
            "relations": {"type": "array", "items": {"type": "object", "required": ["subject"],
                                                     "properties": {"subject": {"type": "string"}}, "oneOf": relation}}}}
        original = {"model": "qwen3:8b", "messages": [{"role": "user", "content": "Synthetic"}], "format": schema}
        before = copy.deepcopy(original)
        effective, _, audit = api.prepare_gateway_request("chat", original)
        self.assertEqual(original, before)
        for item in effective["format"]["properties"]["mentions"]["items"]["oneOf"]:
            self.assertEqual(item["required"], ["span_id", "start_token", "end_token"])
            self.assertEqual((item["type"], item["additionalProperties"]), ("object", False))
        self.assertEqual(effective["format"]["properties"]["relations"]["items"]["oneOf"], relation)
        self.assertEqual(audit["effective_policy"]["schema_branch_required"], 2)
        plain, _, plain_audit = api.prepare_gateway_request("chat", {"model": "qwen3:8b", "messages": [{"role": "user", "content": "x"}]})
        self.assertNotIn("schema_branch_required", plain_audit["effective_policy"])

    async def test_partial_branches_preserve_valid_parent_properties(self):
        # {"kind": "a", "detail": "kept"} satisfies the original schema. A
        # closed partial branch would incorrectly reject the parent's detail.
        schema = {"type": "object", "required": ["kind", "detail"], "additionalProperties": False,
                  "properties": {"kind": {"type": "string"}, "detail": {"type": "string"}},
                  "oneOf": [{"properties": {"kind": {"const": "a"}}},
                            {"properties": {"kind": {"const": "b"}}}]}
        for variant in (schema,
                        {**schema, "properties": {"kind": {"type": "string"}}, "additionalProperties": True},
                        {**schema, "patternProperties": {"^extra_": {"type": "string"}},
                         "oneOf": [{"properties": schema["properties"]}]}):
            with self.subTest(schema=variant):
                before = copy.deepcopy(variant)
                effective, _, audit = api.prepare_gateway_request("chat", {
                    "model": "qwen3:8b", "messages": [{"role": "user", "content": "Synthetic"}], "format": variant})
                self.assertEqual(effective["format"], before)
                self.assertNotIn("schema_branch_required", audit["effective_policy"])

    async def test_schema_keyword_traversal_preserves_literal_payloads(self):
        literal = {"type": "object", "required": ["kind"], "additionalProperties": False,
                   "properties": {"kind": {"type": "string"}},
                   "oneOf": [{"properties": {"kind": {"const": "a"}}}]}
        schema = {"type": "object", "$defs": {"choice": copy.deepcopy(literal)},
                  "properties": {"payload": {"const": literal, "enum": [literal],
                                               "default": literal, "examples": [literal]}}}
        before = copy.deepcopy(schema)
        effective, _, audit = api.prepare_gateway_request("chat", {
            "model": "qwen3:8b", "messages": [{"role": "user", "content": "Synthetic"}], "format": schema})
        self.assertEqual(schema, before)
        self.assertEqual(effective["format"]["properties"], before["properties"])
        self.assertEqual(effective["format"]["$defs"]["choice"]["oneOf"][0]["required"], ["kind"])
        self.assertEqual(audit["effective_policy"]["schema_branch_required"], 1)

    async def test_bounded_graph_policy_changes_only_effective_request_with_audit(self):
        original = {"model": "qwen3:8b", "messages": [{"role": "user", "content": "Quoted source evidence"}],
                    "format": extraction_schema(ontology_template("general")),
                    "options": {"num_ctx": 65536, "num_predict": 8192}, "think": True}
        before = copy.deepcopy(original)
        effective, timeout, audit = api.prepare_gateway_request("chat", original)
        self.assertEqual(original, before)
        self.assertEqual(timeout, 80)
        self.assertEqual(effective["options"]["num_ctx"], 16384)
        self.assertEqual(effective["options"]["num_predict"], 4096)
        self.assertFalse(effective["think"])
        self.assertEqual(effective["keep_alive"], 0)
        with patch.dict(os.environ, {"MODEL_GATEWAY_KEEP_ALIVE_SECONDS": "600"}):
            retained, _, retained_audit = api.prepare_gateway_request("chat", original)
        self.assertEqual(retained["keep_alive"], 600)
        self.assertEqual(retained_audit["effective_policy"]["keep_alive"], 600)
        for unsafe in ("901", "-5", "ten"):
            with patch.dict(os.environ, {"MODEL_GATEWAY_KEEP_ALIVE_SECONDS": unsafe}):
                self.assertEqual(api.prepare_gateway_request("chat", original)[0]["keep_alive"], 0)
        for key in ("entities", "assertions"):
            definition = effective["format"]["properties"][key]
            self.assertEqual(definition["maxItems"], 6)
            evidence = definition["items"]["properties"]["evidence"]
            self.assertEqual(evidence["maxItems"], 2)
            self.assertEqual(set(evidence["items"]["required"]), {"unit_id", "span_id"})
        self.assertEqual(audit["requested_request_sha256"], api._digest("chat", original))
        self.assertEqual(audit["effective_request_sha256"], api._digest("chat", effective))
        self.assertNotEqual(audit["requested_request_sha256"], audit["effective_request_sha256"])


if __name__ == "__main__":
    unittest.main()
