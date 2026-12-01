"""An edition preserves conditional reasoning without promoting its review state."""
import os
import tempfile
import unittest
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api import inquiries
from app.inquiry.store import InquiryStore

TOKEN = "s" * 40
OWNER = {"X-Workbench-Admin-Token": TOKEN}
BASE = "/api/v1/inquiries/demo"


class ReasoningReleaseTests(unittest.TestCase):
    def setUp(self):
        self.stack = ExitStack()
        self.store = InquiryStore(Path(self.stack.enter_context(tempfile.TemporaryDirectory())))
        self.stack.enter_context(patch.dict(os.environ, {"MODEL_GATEWAY_TOKEN": TOKEN}))
        self.stack.enter_context(patch.object(inquiries, "get_store", return_value=self.store))
        app = FastAPI()
        app.include_router(inquiries.router, prefix="/api/v1")
        self.client = self.stack.enter_context(TestClient(app))
        self.client.post('/api/v1/inquiries', headers=OWNER, json={'label':'demo','title':'Snapshot test','visibility':'public'}).raise_for_status()
        self.records = []
        for label in ('first', 'second'):
            response = self.client.post(BASE+'/records', headers=OWNER, json={'label':label,'type':'form',
                'fields':{'language':label,'form':'oŋ','gloss':'plant'},
                'provenance':{'anchor':{'document_label':'Dictionary','page':'3'},'verification':{'status':'matched'}}})
            response.raise_for_status()
            self.records.append(response.json())
        response = self.client.post(BASE+'/reasoning', headers=OWNER, json={
            'statement':'Inheritance is one possible explanation.', 'note':'Keep competing possibilities open.',
            'analysis':{'observations':[{'record_id':r['id'],'role':'observation','note':''} for r in self.records],
                'assumptions':[{'id':'tree','title':'Working subgrouping','kind':'language_tree','statement':'Assume tree T for this analysis.','source':'Test reference','version':'T1','status':'assumed'}],
                'conditional_conclusion':'Under T1, inheritance remains possible.'}})
        response.raise_for_status()
        self.claim = response.json()

    def tearDown(self):
        self.stack.close()

    def release(self, include=True):
        response = self.client.post(BASE+'/releases', headers=OWNER, json={'include_drafts':include})
        response.raise_for_status()
        return self.client.get(BASE+'/releases/'+response.json()['release_id']+'/view').json()

    def review(self, collection, target):
        self.client.post(BASE+'/review', headers=OWNER, json={'items':[{'collection':collection,'target':target,'status':'owner_reviewed','note':'General item review only.'}]}).raise_for_status()

    def test_reviewed_edition_keeps_scientific_dimensions_unreviewed_and_omits_draft_input(self):
        self.review('claims', self.claim['id'])
        self.review('records', self.records[0]['id'])
        view = self.release(False)
        finding = view['findings'][0]
        self.assertEqual(finding['review']['status'], 'owner_reviewed')
        self.assertEqual(finding['analysis']['reviews']['grouping']['status'], 'unreviewed')
        self.assertEqual(finding['analysis']['reviews']['interpretation']['status'], 'unreviewed')
        self.assertEqual(finding['analysis_omitted_records'], 1)
        self.assertEqual([r['id'] for r in finding['analysis_records']], [self.records[0]['id']])
        self.assertEqual(finding['analysis_records'][0]['provenance']['verification']['status'], 'matched')

    def test_saved_argument_and_readings_remain_frozen_after_working_edits(self):
        first = self.release()
        old_id = first['release']['release_id']
        record = self.records[0]
        self.client.patch(BASE+'/comparison/'+record['id'], headers=OWNER,
                          json={'gloss':'pigment','note':'A revised source reading.'}).raise_for_status()
        current = self.release()['findings'][0]
        self.assertEqual(current['analysis_inputs_changed'], [record['id']])
        old = self.client.get(BASE+'/releases/'+old_id+'/view').json()['findings'][0]
        self.assertEqual(old['analysis_inputs_changed'], [])
        self.assertEqual(old['analysis_records'][0]['fields']['gloss'], 'plant')
        self.assertEqual(old['analysis']['assumptions'][0]['version'], 'T1')

    def test_rejected_input_is_not_republished_as_an_analysis_record(self):
        target = self.records[1]['id']
        self.client.post(BASE+'/review', headers=OWNER, json={'items':[{'collection':'records','target':target,'status':'rejected','note':'Withhold this reading.'}]}).raise_for_status()
        finding = self.release()['findings'][0]
        self.assertEqual(finding['analysis_omitted_records'], 1)
        self.assertNotIn(target, [r['id'] for r in finding['analysis_records']])

    def test_reviewed_source_comparison_does_not_review_the_historical_interpretation(self):
        response = self.client.post(BASE+'/source-checks', headers=OWNER, json={
            'record':self.records[0]['id'], 'source':{'kind':'cited_reference','name':'Original dictionary','url':'https://example.org/dictionary'},
            'verdict':'supports', 'found_value':'oŋ', 'detail':'The form matches this entry.'})
        response.raise_for_status()
        self.review('source_checks', response.json()['id'])
        finding = self.release()['findings'][0]
        self.assertEqual(finding['analysis_source_checks'][0]['review']['status'], 'owner_reviewed')
        self.assertEqual(finding['analysis']['reviews']['interpretation']['status'], 'unreviewed')


if __name__ == '__main__':
    unittest.main()
