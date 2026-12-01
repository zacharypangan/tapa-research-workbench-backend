"""A contribution link grants one inquiry's research edits, never operator access."""
import unittest
from test import test_inquiry_composition as fixture
BASE, OWNER = fixture.BASE, fixture.OWNER


class ParticipationTests(unittest.TestCase):
    setUp = fixture.CompositionTests.setUp
    tearDown = fixture.CompositionTests.tearDown
    def invite(self):
        response = self.client.post(BASE+'/contribution-link',headers=OWNER)
        response.raise_for_status()
        return {'X-Inquiry-Contribution-Key':response.json()['key']}

    def test_contributor_edits_without_operator_token_and_key_does_not_leak(self):
        headers = self.invite()
        meta = self.client.get(BASE,headers=headers).json()
        self.assertTrue(meta['can_contribute'])
        self.assertNotIn('contribution_access',meta)
        anonymous = self.client.get(BASE).json()
        self.assertFalse(anonymous['can_contribute'])
        self.assertEqual(self.client.post(BASE+'/reasoning',headers=headers,json={
            'statement':'Conditional participant account','analysis':{'mechanisms':['contact','human_migration','lexical_replacement']},'note':'Contributor hypothesis.'}).status_code,201)
        self.assertEqual(self.client.post(BASE+'/composition/pages',headers=headers,json={'title':'Participant page','blocks':[],'note':'Draft account.'}).status_code,201)
        self.assertEqual(self.client.get(BASE+'/source-lineage',headers=headers).status_code,200)
        self.assertEqual(self.client.post(BASE+'/composition/pages',json={'title':'Anonymous','note':'No key.'}).status_code,403)

    def test_contribution_is_scoped_revocable_and_never_operator(self):
        headers=self.invite()
        self.client.post('/api/v1/inquiries',headers=OWNER,json={'label':'other','title':'Other','visibility':'private'}).raise_for_status()
        self.assertEqual(self.client.get('/api/v1/inquiries/other',headers=headers).status_code,404)
        self.assertEqual(self.client.post('/api/v1/inquiries/other/composition/pages',headers=headers,json={'title':'Bad','note':'Wrong inquiry.'}).status_code,403)
        self.assertEqual(self.client.patch(BASE,headers=headers,json={'visibility':'public'}).status_code,403)
        self.assertEqual(self.client.post(BASE+'/releases',headers=headers,json={'include_drafts':True}).status_code,403)
        self.assertEqual(self.client.post(BASE+'/contribution-link',headers=headers).status_code,403)
        self.assertEqual(self.client.post(BASE+'/review',headers=headers,json={'items':[{'collection':'records','target':self.form['id'],'status':'author_confirmed','note':'No authority.'}]}).status_code,403)
        self.client.delete(BASE+'/contribution-link',headers=OWNER).raise_for_status()
        self.assertEqual(self.client.post(BASE+'/composition/pages',headers=headers,json={'title':'Revoked','note':'Old key.'}).status_code,403)

    def test_unauthorized_stale_writes_reveal_no_private_revision(self):
        headers=self.invite()
        self.client.delete(BASE+'/contribution-link',headers=OWNER).raise_for_status()
        for supplied in ({},headers,{'X-Inquiry-Contribution-Key':'wrong'}):
            response=self.client.post(BASE+'/composition/pages',headers={**supplied,'If-Match':'1'},json={'title':'No','note':'Unauthorized stale attempt.'})
            self.assertEqual(response.status_code,403)
            self.assertNotIn('revision',response.text)

    def test_private_read_and_stale_revision_remain_protected(self):
        headers=self.invite()
        self.client.patch(BASE,headers=OWNER,json={'visibility':'private'}).raise_for_status()
        self.assertEqual(self.client.get(BASE,headers=headers).status_code,200)
        self.assertEqual(self.client.get(BASE).status_code,404)
        self.assertEqual(self.client.get(BASE,headers={'X-Inquiry-Contribution-Key':'wrong'}).status_code,404)
        self.assertEqual(self.client.post(BASE+'/composition/pages',headers={**headers,'If-Match':'1'},json={'title':'Stale','note':'Conflict.'}).status_code,409)
