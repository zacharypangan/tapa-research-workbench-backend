"""Environment covariates remain sourced and missing evidence stays missing."""
from contextlib import ExitStack
import csv
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import zipfile

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api import inquiries, inquiry_spatial
from app.inquiry.importer import import_findings_bundle
from app.inquiry.spatial import model_table, resolve_place, place_rows
from app.inquiry.store import InquiryStore

TOKEN = 's' * 40
OWNER = {'X-Workbench-Admin-Token':TOKEN}
BASE = '/api/v1/inquiries/demo'


class SpatialTests(unittest.TestCase):
    def setUp(self):
        self.stack = ExitStack()
        self.store = InquiryStore(Path(self.stack.enter_context(tempfile.TemporaryDirectory())))
        self.stack.enter_context(patch.dict(os.environ, {'MODEL_GATEWAY_TOKEN':TOKEN}))
        self.stack.enter_context(patch.object(inquiries, 'get_store', return_value=self.store))
        app = FastAPI(); app.include_router(inquiries.router, prefix='/api/v1')
        if not any(route.path.endswith('/{ref}/spatial') for route in app.routes):
            app.include_router(inquiry_spatial.router, prefix='/api/v1/inquiries')
        self.client = self.stack.enter_context(TestClient(app))
        self.client.post('/api/v1/inquiries', headers=OWNER,
                         json={'label':'demo','title':'Sourced spatial inputs','visibility':'public'}).raise_for_status()
        self.a = self.record('Place A','language_ref',{'name':'Island A','lat':0,'lon':0,'note':'Representative point, not collection site.'})
        self.b = self.record('Place B','language_ref',{'name':'Island B','lat':0,'lon':0})
        self.form = self.record('first','form',{'language':'Lect A','place':'Place A','form':'ong','gloss':'plant; pigment','group':'paper-set',
            'comparison':{'primary_group':'kasol-like','alternative_groups':['yango-like'],'senses':['plant','pigment'],'coverage':'attested'}})

    def tearDown(self):
        self.stack.close()

    def record(self, label, kind, fields):
        response = self.client.post(BASE+'/records',headers=OWNER,json={'label':label,'type':kind,'fields':fields,
            'provenance':{'anchor':{'document_label':'Synthetic dictionary','page':'3'},'cited_source':'Synthetic collection'}})
        response.raise_for_status();return response.json()

    def annotation(self, **changes):
        return {'environment':{'island_type':'atoll','elevation_m':0,'elevation_datum':'metres above mean sea level',
            'elevation_scope':'Representative point only; not maximum island elevation.',
            'island_source':{'citation':'Synthetic geological account','page':'5','note':'Explicit source description.'},
            'elevation_source':{'citation':'Synthetic survey','page':'6','as_reported_date':'1970','note':'Rounded value.'},**changes},
            'note':'Record the source description; no ecological inference.'}

    def test_environment_is_source_attributed_and_zero_coordinates_and_elevation_survive(self):
        response = self.client.patch(BASE+'/spatial/places/'+self.a['id'],headers=OWNER,json=self.annotation())
        response.raise_for_status();place=response.json()
        self.assertEqual((place['latitude'],place['longitude']),(0,0))
        self.assertEqual(place['environment']['elevation_m'],0)
        self.assertEqual(place['environment']['island_source']['page'],'5')
        self.assertEqual(place['environment']['elevation_source']['as_reported_date'],'1970')
        fields=self.store.items('demo','records')[self.a['id']]['fields']
        self.assertEqual(fields['name'],'Island A');self.assertEqual(len(fields['environment_history']),1)
        self.assertEqual(place['review']['status'],'draft')

    def test_known_environment_requires_sources_and_elevation_datum_scope(self):
        for env in ({'island_type':'volcanic'}, {'elevation_m':1}, {'elevation_m':1,'elevation_source':{'citation':'Survey'}},
                    {'island_type':'atoll','island_source':{'url':'javascript:alert(1)'}}):
            response=self.client.patch(BASE+'/spatial/places/'+self.a['id'],headers=OWNER,json={'environment':env,'note':'Reject unsupported metadata.'})
            self.assertEqual(response.status_code,422,response.text)
        result=self.client.get(BASE+'/spatial').json()['places']
        self.assertTrue(all(place['environment']['island_type']=='unknown' for place in result))

    def test_high_island_is_not_assigned_volcanic(self):
        self.client.patch(BASE+'/spatial/places/'+self.a['id'],headers=OWNER,json=self.annotation(island_type='high_island')).raise_for_status()
        place=self.client.get(BASE+'/spatial').json()['places'][0]
        self.assertEqual(place['environment']['island_type'],'high_island')

    def test_missing_cells_are_unknown_not_absent_and_colocated_places_remain_separate(self):
        table=self.client.get(BASE+'/spatial/model-table').json()
        observed=next(row for row in table['rows'] if row['place_id']==self.a['id'])
        missing=next(row for row in table['rows'] if row['place_id']==self.b['id'])
        self.assertEqual(observed['attestation_status'],'observed')
        self.assertEqual(missing['attestation_status'],'unobserved')
        self.assertEqual(missing['coverage_statuses'],['not_recorded'])
        self.assertFalse(missing['absence_documented'])
        self.assertNotEqual(observed['place_id'],missing['place_id'])
        self.assertEqual(missing['elevation_m'],None)
        self.assertEqual(table['manifest']['place_count'],2)

    def test_explicit_negative_coverage_is_distinct_from_not_elicited(self):
        self.record('negative','form',{'language':'Lect B','place':'Place B','form':'—','comparison':{'primary_group':'kasol-like',
            'coverage':'documented_absence','coverage_note':'Synthetic source explicitly reports no equivalent for the elicited prompt.'}})
        self.record('unelicited','form',{'language':'Lect B','place':'Place B','form':'—','comparison':{'primary_group':'teik-like','coverage':'not_elicited'}})
        rows=self.client.get(BASE+'/spatial/model-table').json()['rows']
        negative=next(row for row in rows if row['place_id']==self.b['id'] and row['set']=='kasol-like')
        unelicited=next(row for row in rows if row['place_id']==self.b['id'] and row['set']=='teik-like')
        self.assertEqual(negative['attestation_status'],'documented_absence')
        self.assertTrue(negative['absence_documented']);self.assertTrue(negative['coverage_notes'])
        self.assertEqual(unelicited['attestation_status'],'unobserved')
        self.assertEqual(unelicited['coverage_statuses'],['not_elicited'])
        self.assertFalse(unelicited['absence_documented'])

    def test_alternative_memberships_paper_sets_and_polysemy_are_explicit_scenarios(self):
        primary=self.client.get(BASE+'/spatial/model-table?basis=primary').json()
        working=self.client.get(BASE+'/spatial/model-table?basis=all_working').json()
        paper=self.client.get(BASE+'/spatial/model-table?basis=paper').json()
        self.assertEqual({row['set'] for row in primary['rows']},{'kasol-like'})
        alt=next(row for row in working['rows'] if row['place_id']==self.a['id'] and row['set']=='yango-like')
        self.assertEqual(alt['membership_roles'],['alternative'])
        self.assertEqual(alt['sense_readings'],['pigment','plant'])
        self.assertEqual(alt['gloss_readings'],['plant; pigment'])
        self.assertEqual({row['set'] for row in paper['rows']},{'paper-set'})

    def test_duplicate_citations_do_not_become_independent_sources(self):
        self.record('second','form',{'language':'Lect A','place':'Place A','form':'ong2','comparison':{'primary_group':'kasol-like'}})
        row=next(row for row in self.client.get(BASE+'/spatial/model-table').json()['rows'] if row['place_id']==self.a['id'])
        self.assertEqual(row['record_count'],2)
        self.assertEqual(row['source_label_count'],1)
        self.assertEqual(row['source_independence'],'not_established')

    def test_export_retains_reviewed_source_families_without_asserting_independence(self):
        second=self.record('second','form',{'language':'Lect A','place':'Place A','form':'other','comparison':{'primary_group':'kasol-like'}})
        with self.store.transaction('demo','test') as tx:
            tx.set_meta({'source_lineage':{'nodes':[{'id':'a','title':'Original','kind':'collection_event'},
                {'id':'b','title':'Copy','kind':'publication'}],
                'edges':[{'id':'copy','from_node':'b','to_node':'a','relation':'copied_from','review':{'status':'reviewed'}}],
                'assignments':[{'record_id':self.form['id'],'node_id':'a'},{'record_id':second['id'],'node_id':'b'}]}})
        table=self.client.get(BASE+'/spatial/model-table').json()
        row=next(row for row in table['rows'] if row['place_id']==self.a['id'])
        self.assertEqual(len(row['source_family_ids']),1)
        self.assertEqual(row['source_independence'],'not_established')
        self.assertEqual(row['unassigned_source_record_ids'],[])
        self.assertEqual(len(table['manifest']['source_families']),1)

    def test_unmatched_and_ambiguous_place_names_are_not_guessed(self):
        self.record('unknown','form',{'language':'Unknown lect','form':'root','comparison':{'primary_group':'kasol-like'}})
        self.record('duplicate name','language_ref',{'name':'Island A','lat':1,'lon':1})
        ambiguous=self.record('ambiguous','form',{'language':'Lect C','place':'Island A','form':'root','comparison':{'primary_group':'kasol-like'}})
        table=self.client.get(BASE+'/spatial/model-table').json()
        self.assertIn(ambiguous['id'],table['manifest']['ambiguous_place_matches'])
        self.assertEqual(len(table['manifest']['unmatched_record_ids']),2)

    def test_archive_has_literal_data_manifest_and_revision(self):
        self.client.patch(BASE+'/spatial/places/'+self.a['id'],headers=OWNER,json=self.annotation()).raise_for_status()
        response=self.client.get(BASE+'/spatial/export?basis=all_working');response.raise_for_status()
        with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
            manifest=json.loads(archive.read('manifest.json'))
            rows=list(csv.DictReader(io.StringIO(archive.read('place-set-inputs.csv').decode('utf-8-sig'))))
        self.assertEqual(manifest['group_basis'],'all_working')
        self.assertEqual(len(rows),4)
        self.assertTrue(all(int(row['dataset_revision'])==manifest['revision'] for row in rows))
        self.assertIn('no statistical model',manifest['model_status'])
        self.assertIn('mean sea level',next(row for row in rows if row['place_id']==self.a['id'])['elevation_datum'])

    def test_areas_are_authored_approximations_with_source_basis(self):
        body={'areas':[{'id':'west','label':'Approximate western area','latitude':7,'longitude':140,'radius_km':500,
            'basis':'Synthetic source figure; approximate drawn envelope.','uncertainty':'Not a surveyed boundary.','group':'kasol-like'}],
            'note':'Keep the researcher-drawn area separate from attestation points.'}
        response=self.client.put(BASE+'/spatial/areas',headers=OWNER,json=body);response.raise_for_status()
        self.assertEqual(self.client.get(BASE+'/spatial').json()['areas'][0]['uncertainty'],'Not a surveyed boundary.')
        body['areas'][0]['basis']=' '
        self.assertEqual(self.client.put(BASE+'/spatial/areas',headers=OWNER,json=body).status_code,422)

    def test_owner_and_revision_guards_apply_and_unrelated_records_rejected(self):
        url=BASE+'/spatial/places/'+self.a['id']
        self.assertEqual(self.client.patch(url,json=self.annotation()).status_code,403)
        self.assertEqual(self.client.patch(url,headers={**OWNER,'If-Match':'1'},json=self.annotation()).status_code,409)
        self.assertEqual(self.client.patch(BASE+'/spatial/places/'+self.form['id'],headers=OWNER,json=self.annotation()).status_code,422)
        self.client.patch('/api/v1/inquiries/demo',headers=OWNER,json={'visibility':'private'}).raise_for_status()
        self.assertEqual(self.client.get(BASE+'/spatial').status_code,404)

    def test_real_turmeric_forms_resolve_without_merging_places(self):
        path=Path(__file__).resolve().parent.parent/'docs/turmeric/findings/findings_bundle.json'
        import_findings_bundle(self.store,path,label='real-turmeric',title='Real imported package',question='Inspect coverage')
        with self.store.transaction('real-turmeric','test') as tx:
            table=model_table(tx,'paper')
            places=place_rows(tx)
            forms=[record for record in tx.items('records').values() if record['type']=='form']
            self.assertFalse([record['id'] for record in forms if resolve_place(record,places)[0] is None])
            self.assertEqual(len(places),160)
            self.assertFalse(table['manifest']['unmatched_record_ids'])


if __name__=='__main__':unittest.main()
