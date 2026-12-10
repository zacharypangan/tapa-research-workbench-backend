"""The Workbench is open to read; changing the Library, graph runs, editions, networks or using the chat proxy
needs the owner token. Observations also accept an enabled inquiry contribution link for a named inquiry
(app/api/library_guard.py)."""
from contextlib import ExitStack
import os
from pathlib import Path
import re
import tempfile
import unittest
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient

from app.api import (chat, data, graph_networks, inquiries, model_tasks, processing, repository, research_runs, tiles,
                     translations)
from app.inquiry.store import InquiryStore

TOKEN = 'o' * 40
OWNER = {'X-Workbench-Admin-Token': TOKEN}
MATERIAL = '/api/v1/repository/materials/m1'


WORKBENCH_ROUTERS = (tiles, chat, data, repository, research_runs, processing, translations, graph_networks, model_tasks,
                     inquiries)  # as main.py mounts them
# Write routes with no guard dependency, and why that is safe.
CHECKED_IN_HANDLER = {  # owner or contribution-link checks inside the handler, covered by the inquiry suites
    'app.api.inquiries', 'app.api.inquiry_composition', 'app.api.inquiry_revision', 'app.api.inquiry_spatial',
    'app.api.model_tasks',  # model worker / gateway tokens (_authorize)
}
OPEN_ON_PURPOSE = {
    'cancel_run', 'prepare_library',  # owner token checked inside the handler
    'ask_corpus', 'generate_ai_evidence_report', 'multimodal_search', 'semantic_search', 'generate_search_report',  # reads
}


def guarded(app: FastAPI, name: str) -> list[APIRoute]:
    return [r for r in app.routes if isinstance(r, APIRoute)
            and any(getattr(d.call, '__name__', '') == name for d in r.dependant.dependencies)]


class LibraryGuardTests(unittest.TestCase):
    def setUp(self):
        self.stack = ExitStack()
        self.addCleanup(self.stack.close)
        root = Path(self.stack.enter_context(tempfile.TemporaryDirectory()))
        for symbol, value in {'STORAGE_ROOT': root, 'FILES_ROOT': root / 'files', 'IMAGES_ROOT': root / 'images',
                              'DB_PATH': root / 'repository.sqlite'}.items():
            self.stack.enter_context(patch.object(repository, symbol, str(value)))
        repository.init_repository_db()
        with repository.get_connection() as con:
            con.execute("""INSERT INTO materials (id, title, source_type, status, created_at, updated_at)
                VALUES ('m1', 'K2010', 'pdf', 'uploaded', 'test', 'test')""")
        self.store = InquiryStore(root / 'inquiries')
        self.stack.enter_context(patch.dict(os.environ, {'MODEL_GATEWAY_TOKEN': TOKEN}))
        self.stack.enter_context(patch.object(inquiries, 'get_store', return_value=self.store))
        self.app = FastAPI()
        for module in (repository, processing, translations, inquiries):
            self.app.include_router(module.router, prefix='/api/v1')
        self.client = self.stack.enter_context(TestClient(self.app))
        for label in ('demo', 'other'):
            self.client.post('/api/v1/inquiries', headers=OWNER, json={'label': label, 'title': label, 'visibility': 'public'}).raise_for_status()

    def invite(self, label='demo'):
        response = self.client.post(f'/api/v1/inquiries/{label}/contribution-link', headers=OWNER)
        response.raise_for_status()
        return {'X-Inquiry-Contribution-Key': response.json()['key'], 'X-Inquiry-Workspace': label}

    def exists(self) -> bool:
        return self.client.get(MATERIAL).status_code == 200

    def test_every_library_change_is_refused_without_the_owner_token(self):
        routes = guarded(self.app, 'require_library_owner') + guarded(self.app, 'require_observation_writer')
        self.assertEqual(len(routes), 17)
        for route in routes:
            path = re.sub(r'\{[^}]+\}', 'm1', route.path)
            for method in route.methods:
                for headers in ({}, {'X-Workbench-Admin-Token': 'wrong'}):
                    response = self.client.request(method, path, headers=headers, json={})
                    self.assertEqual(response.status_code, 403, f'{method} {path} with {headers}')
        self.assertTrue(self.exists(), 'refused requests leave the material in place')

    def test_runs_editions_networks_and_chat_need_the_owner_token(self):
        app = FastAPI()
        for module in (research_runs, graph_networks, chat):
            app.include_router(module.router, prefix='/api/v1')
        client = self.stack.enter_context(TestClient(app))
        routes = guarded(app, 'require_owner')
        self.assertEqual(len(routes), 20)  # 11 research-run, 6 turmeric edition, 2 graph-network routes and chat
        for route in routes:
            path = re.sub(r'\{[^}]+\}', 'r1', route.path)
            for method in route.methods:
                for headers in ({}, {'X-Workbench-Admin-Token': 'wrong'}):
                    response = client.request(method, path, headers=headers, json={})
                    self.assertEqual(response.status_code, 403, f'{method} {path} with {headers}')
                    self.assertIn("owner's sign-in", response.json()['detail'])

    def test_every_write_route_is_guarded_or_explained(self):
        app = FastAPI()
        for module in WORKBENCH_ROUTERS:
            app.include_router(module.router, prefix='/api/v1')
        guards = {'require_library_owner', 'require_owner', 'require_observation_writer'}
        unexplained = sorted(f'{",".join(sorted(r.methods))} {r.path}' for r in app.routes
                             if isinstance(r, APIRoute) and r.methods - {'GET', 'HEAD'}
                             and not guards & {getattr(d.call, '__name__', '') for d in r.dependant.dependencies}
                             and r.endpoint.__module__ not in CHECKED_IN_HANDLER and r.endpoint.__name__ not in OPEN_ON_PURPOSE)
        self.assertEqual(unexplained, [], 'add a guard dependency, or explain the route in this test')

    def test_the_owner_token_still_changes_the_library(self):
        self.assertEqual(self.client.patch(MATERIAL, headers=OWNER, json={'title': 'K2010 manuscript'}).status_code, 200)
        self.assertEqual(self.client.get(MATERIAL).json()['title'], 'K2010 manuscript')
        self.assertEqual(self.client.delete(MATERIAL, headers=OWNER).status_code, 200)
        self.assertFalse(self.exists())

    def test_reading_and_searching_stay_open(self):
        self.assertEqual(self.client.get('/api/v1/repository/materials').status_code, 200)
        self.assertEqual(self.client.get(MATERIAL + '/observations').status_code, 200)
        unguarded = {(m, r.path) for r in self.app.routes if isinstance(r, APIRoute) for m in r.methods}
        for search in ('/api/v1/repository/search/report', '/api/v1/repository/ai/ask', '/api/v1/repository/ai/semantic-search'):
            self.assertIn(('POST', search), unguarded)
            self.assertNotIn(search, {r.path for r in guarded(self.app, 'require_library_owner')})

    def test_a_contribution_link_saves_observations_for_its_own_inquiry_only(self):
        contributor = self.invite()
        body = {'observation_type': 'term', 'observed_text': 'yango'}
        created = self.client.post(MATERIAL + '/observations', headers=contributor, json=body)
        self.assertEqual(created.status_code, 200, created.text)
        observation = created.json()['id']
        self.assertEqual(self.client.patch(f'{MATERIAL}/observations/{observation}', headers=contributor, json={'notes': 'Table 5'}).status_code, 200)
        refused = [
            {},  # no credential
            {'X-Inquiry-Contribution-Key': contributor['X-Inquiry-Contribution-Key']},  # no inquiry named
            {**contributor, 'X-Inquiry-Workspace': 'other'},  # another inquiry, which has no link
            {**contributor, 'X-Inquiry-Workspace': 'missing'},  # no such inquiry
            {**contributor, 'X-Inquiry-Contribution-Key': 'wrong'},
        ]
        for headers in refused:
            self.assertEqual(self.client.post(MATERIAL + '/observations', headers=headers, json=body).status_code, 403, headers)
        # The link opens observations, nothing else in the Library.
        self.assertEqual(self.client.delete(MATERIAL, headers=contributor).status_code, 403)
        self.assertEqual(self.client.patch(MATERIAL, headers=contributor, json={'title': 'x'}).status_code, 403)
        self.assertTrue(self.exists())
        # Revoking the link closes observations again.
        self.client.delete('/api/v1/inquiries/demo/contribution-link', headers=OWNER).raise_for_status()
        self.assertEqual(self.client.post(MATERIAL + '/observations', headers=contributor, json=body).status_code, 403)
        self.assertEqual(self.client.delete(f'{MATERIAL}/observations/{observation}', headers=contributor).status_code, 403)
        self.assertEqual(self.client.delete(f'{MATERIAL}/observations/{observation}', headers=OWNER).status_code, 200)


if __name__ == '__main__':
    unittest.main()
