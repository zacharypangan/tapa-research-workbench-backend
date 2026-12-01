"""Authored argument pages preserve selections, semantics and known editions."""
from contextlib import ExitStack
from pathlib import Path
import os
import tempfile
import unittest
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api import inquiries
from app.inquiry.store import InquiryStore

TOKEN = 'p' * 40
OWNER = {'X-Workbench-Admin-Token':TOKEN}
BASE = '/api/v1/inquiries/demo'


class CompositionTests(unittest.TestCase):
    def setUp(self):
        self.stack = ExitStack()
        self.store = InquiryStore(Path(self.stack.enter_context(tempfile.TemporaryDirectory())))
        self.stack.enter_context(patch.dict(os.environ, {'MODEL_GATEWAY_TOKEN':TOKEN}))
        self.stack.enter_context(patch.object(inquiries,'get_store',return_value=self.store))
        app = FastAPI(); app.include_router(inquiries.router,prefix='/api/v1')
        self.client = self.stack.enter_context(TestClient(app))
        self.client.post('/api/v1/inquiries',headers=OWNER,json={'label':'demo','title':'Authored argument','visibility':'public'}).raise_for_status()
        response = self.client.post(BASE+'/records',headers=OWNER,json={'label':'f1','type':'form','fields':{'language':'Example','form':'ong','gloss':'plant','group':'D'}})
        response.raise_for_status(); self.form = response.json()

    def tearDown(self):
        self.stack.close()

    def context(self):
        response = self.client.post(BASE+'/context-observations',headers=OWNER,json={'statement':'The source reports cultivation at this locality.',
            'kind':'productive_cultivation','place':'Example','latitude':6.8,'longitude':158.2,
            'location_note':'Representative locality; exact field location unavailable.',
            'time_frame':'observation_date','time_value':'1970','time_basis':'Date explicitly reported in the source.',
            'source_title':'Ethnographic account','source_page':'3','note':'Provisional manual reading.'})
        response.raise_for_status(); return response.json()

    def page(self, blocks=None):
        body = {'title':'A conditional historical argument','blocks':blocks or [
            {'id':'intro','kind':'text','text':'These observations motivate several possible histories.'},
            {'id':'table','kind':'table','record_ids':[self.form['id']]}], 'note':'Initial authored page.'}
        response = self.client.post(BASE+'/composition/pages',headers=OWNER,json=body)
        response.raise_for_status(); return response.json()

    def release(self, include=True):
        response = self.client.post(BASE+'/releases',headers=OWNER,json={'include_drafts':include}); response.raise_for_status()
        return self.client.get(BASE+'/releases/'+response.json()['release_id']+'/view').json()

    def test_context_observation_is_separate_from_a_word_form_and_stays_unverified(self):
        context = self.context()
        self.assertEqual(context['type'],'fact')
        self.assertEqual(context['fields']['context']['kind'],'productive_cultivation')
        self.assertEqual(context['fields']['context']['time_frame'],'observation_date')
        self.assertEqual(context['provenance']['anchor']['page'],'3')
        self.assertEqual(context['provenance']['verification']['status'],'not_checked')
        self.assertEqual(self.store.items('demo','records')[self.form['id']]['fields']['gloss'],'plant')

    def test_lexical_presence_cannot_be_relabelled_as_cultivation(self):
        revision = self.store.get('demo')['revision']
        response = self.client.post(BASE+'/composition/pages',headers=OWNER,json={'title':'Bad inference','note':'Test rejection.',
            'blocks':[{'id':'map','kind':'map','record_ids':[self.form['id']],
                       'map_layers':[{'record_id':self.form['id'],'layer':'productive_cultivation','basis':'A plant word exists.'}]}]})
        self.assertEqual(response.status_code,422)
        self.assertEqual(self.store.get('demo')['revision'],revision)

    def test_distinct_spatial_layers_and_relative_chronology_round_trip(self):
        context = self.context()
        page = self.page([{'id':'map','kind':'map','record_ids':[self.form['id'],context['id']],
            'map_layers':[{'record_id':self.form['id'],'layer':'lexical_attestation'},
                          {'record_id':context['id'],'layer':'productive_cultivation','basis':'Ethnographic account p. 3'}]},
            {'id':'time','kind':'chronology','chronology':[{'id':'order','label':'Proposed semantic change','frame':'relative_order',
                'relation':'after','relative_to':'the stated sound change','basis':'A comparative argument, not an absolute date.',
                'record_ids':[self.form['id']]}]}])
        self.assertEqual(page['blocks'][0]['map_layers'][1]['layer'],'productive_cultivation')
        self.assertEqual(page['blocks'][1]['chronology'][0]['value'],'')
        self.assertEqual(page['blocks'][1]['chronology'][0]['frame'],'relative_order')
        self.assertEqual(page['impact']['status'],'current')

    def test_relative_order_requires_a_comparison_and_basis(self):
        response = self.client.post(BASE+'/composition/pages',headers=OWNER,json={'title':'Time','note':'Test rejection.',
            'blocks':[{'id':'t','kind':'chronology','chronology':[{'id':'e','frame':'relative_order','relation':'after'}]}]})
        self.assertEqual(response.status_code,422)

    def test_all_chronological_frames_need_an_inspectable_basis(self):
        for frame in ('document_date','observation_date','proposed_event'):
            response = self.client.post(BASE+'/composition/pages',headers=OWNER,json={
                'title':'Unsupported date','note':'Reject an ungrounded chronological assertion.',
                'blocks':[{'id':'t','kind':'chronology','chronology':[{'id':'e','label':'Event','frame':frame,'value':'1000 CE'}]}]})
            self.assertEqual(response.status_code,422)

    def test_page_versions_preserve_block_order_and_do_not_modify_source_records(self):
        before = self.store.items('demo','records')
        page = self.page()
        response = self.client.put(BASE+'/composition/pages/'+page['id'],headers=OWNER,json={
            'title':page['title'],'blocks':list(reversed(page['blocks'])),'note':'Present the table before the interpretation.'})
        response.raise_for_status(); updated = response.json()
        self.assertEqual(updated['version'],2)
        self.assertEqual(updated['blocks'][0]['kind'],'table')
        self.assertEqual(updated['history'][0]['blocks'][0]['kind'],'text')
        self.assertEqual(self.store.items('demo','records'),before)

    def test_source_revision_affects_working_page_and_old_edition_stays_frozen(self):
        page = self.page(); original = self.release()
        self.client.patch(BASE+'/comparison/'+self.form['id'],headers=OWNER,json={'gloss':'pigment','note':'Revised reading.'}).raise_for_status()
        current = self.client.get(BASE+'/composition').json()['pages'][0]
        self.assertEqual(current['impact']['status'],'needs_reconsideration')
        old = self.client.get(BASE+'/releases/'+original['release']['release_id']+'/view').json()['authored_pages'][0]
        self.assertEqual(old['records'][0]['fields']['gloss'],'plant')
        self.assertEqual(old['impact']['status'],'current')
        self.assertEqual(old['version'],page['version'])

    def test_stale_page_cannot_be_reviewed_or_republished_as_current_reviewed_page(self):
        page = self.page(); url = BASE+'/composition/pages/'+page['id']+'/review'
        self.client.post(url,headers=OWNER,json={'status':'reviewed','note':'Reviewed the page.'}).raise_for_status()
        self.client.patch(BASE+'/comparison/'+self.form['id'],headers=OWNER,json={'gloss':'pigment','note':'Revised reading.'}).raise_for_status()
        self.assertEqual(self.client.post(url,headers=OWNER,json={'status':'reviewed','note':'Try reviewing stale page.'}).status_code,422)
        self.assertEqual(self.release(False)['authored_pages'],[])

    def test_frozen_page_omits_unreviewed_inputs_when_drafts_are_excluded(self):
        page = self.page()
        self.client.post(BASE+'/composition/pages/'+page['id']+'/review',headers=OWNER,json={'status':'reviewed','note':'Reviewed layout; source status remains explicit.'}).raise_for_status()
        frozen = self.release(False)['authored_pages'][0]
        self.assertEqual(frozen['records'],[])
        self.assertEqual(frozen['omitted'],1)
        self.assertNotIn('history',frozen)

    def test_frozen_reasoning_carries_impact_without_working_argument_history(self):
        claim = self.client.post(BASE+'/reasoning',headers=OWNER,json={
            'statement':'An inherited explanation remains conditional.',
            'analysis':{'observations':[{'record_id':self.form['id'],'role':'observation'}]},
            'note':'Initial explanation.'})
        claim.raise_for_status(); claim = claim.json()
        revised = self.client.patch(BASE+'/reasoning/'+claim['id'],headers=OWNER,json={
            'statement':'A revised conditional explanation.',
            'analysis':{'observations':[{'record_id':self.form['id'],'role':'observation'}]},
            'note':'Reconsider the wording.'})
        revised.raise_for_status()
        self.page([{'id':'argument','kind':'reasoning','claim_ids':[claim['id']]}])
        self.client.patch(BASE+'/comparison/'+self.form['id'],headers=OWNER,json={'gloss':'pigment','note':'Revised source reading.'}).raise_for_status()
        working = self.client.get(BASE+'/composition').json()['claims'][0]
        self.assertEqual(working['analysis_impact']['status'],'needs_reconsideration')
        frozen = self.release()['authored_pages'][0]['claims'][0]
        self.assertEqual(frozen['analysis_impact']['status'],'needs_reconsideration')
        self.assertNotIn('analysis_history',frozen)
        self.assertIn(self.form['id'],frozen['analysis_inputs_changed'])

    def test_page_tracks_only_selected_place_and_source_context(self):
        with self.store.transaction('demo','test') as tx:
            tx.update('records',self.form['id'],{'fields':{**self.form['fields'],'place':'Selected island'}})
            selected = tx.add('records',{'label':'Selected island','type':'language_ref','fields':{'name':'Selected island','lat':1,'lon':2}})
            other = tx.add('records',{'label':'Other island','type':'language_ref','fields':{'name':'Other island','lat':3,'lon':4}})
        page = self.page()
        with self.store.transaction('demo','test') as tx:
            tx.update('records',other,{'fields':{'name':'Other island','lat':30,'lon':40}})
            tx.set_meta({'source_lineage':{'version':1,'nodes':[{'id':'unassigned','title':'Unassigned source'}],'edges':[],'assignments':[]}})
        working = self.client.get(BASE+'/composition').json()['pages'][0]
        self.assertEqual(working['impact']['status'],'current')
        with self.store.transaction('demo','test') as tx:
            tx.update('records',selected,{'fields':{'name':'Selected island','lat':10,'lon':20}})
        working = self.client.get(BASE+'/composition').json()['pages'][0]
        self.assertEqual(working['impact']['status'],'needs_reconsideration')
        self.assertIn('The location registry changed',working['impact']['reasons'])

    def test_authored_areas_and_environment_are_frozen_with_the_page(self):
        record = self.client.post(BASE+'/records',headers=OWNER,json={'label':'Example','type':'language_ref','fields':{'name':'Example','lat':0,'lon':0,'environment':{'island_type':'unknown'}}}).json()
        area={'id':'a','label':'Approximate comparison area','latitude':0,'longitude':0,'radius_km':100,
              'basis':'Researcher proposal; no inferred historical boundary.','group':'D','uncertainty':'Illustrative extent only.'}
        page=self.page([{'id':'map','kind':'map','record_ids':[self.form['id']], 'areas':[area]}])
        original=self.release()
        with self.store.transaction('demo','test') as tx:
            fields={**tx.items('records')[record['id']]['fields'],'environment':{'island_type':'high_island'}}
            tx.update('records',record['id'],{'fields':fields})
        frozen=self.client.get(BASE+'/releases/'+original['release']['release_id']+'/view').json()['authored_pages'][0]
        self.assertEqual(frozen['blocks'][0]['areas'][0]['radius_km'],100)
        self.assertEqual(frozen['places']['Example']['environment']['island_type'],'unknown')
        self.assertEqual(self.client.get(BASE+'/composition').json()['pages'][0]['impact']['status'],'needs_reconsideration')

    def test_page_write_is_authorized_and_revision_checked(self):
        self.assertEqual(self.client.post(BASE+'/composition/pages',json={'title':'No','note':'No'}).status_code,403)
        self.assertEqual(self.client.post(BASE+'/composition/pages',headers={**OWNER,'If-Match':'1'},json={'title':'Stale','note':'No'}).status_code,409)
        page = self.page()
        self.assertEqual(self.client.get(BASE+'/composition').json()['pages'][0]['id'],page['id'])


if __name__ == '__main__':
    unittest.main()
