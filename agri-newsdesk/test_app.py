import tempfile, unittest
from pathlib import Path
from unittest.mock import patch
from app import Desk, Conflict, Invalid, fallback, similarity

class WorkflowTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.d=Desk(Path(self.temp.name)/'test.db')
        self.i=self.d.ingest('Sample farm training event','This fictional training workshop covers record keeping and soil health. Verify with organizers.','https://example.com/source')
    def tearDown(self):self.temp.cleanup()
    def draft(self):
        with patch.dict('os.environ',{},clear=True):return self.d.draft(self.i['id'],1)
    def approve(self):
        x=self.draft();return self.d.action(x['id'],x['version'],'APPROVE',True)
    def test_ingestion_duplicate(self):
        self.assertTrue(self.d.ingest(self.i['title'],self.i['body'],self.i['source'])['blocked']);self.assertEqual(len(self.d.snapshot()['items']),1)
    def test_near_duplicate(self):
        self.assertTrue(self.d.ingest('Different title',self.i['body']+' today',self.i['source'])['blocked'])
    def test_bad_url(self):
        with self.assertRaises(Invalid): self.d.ingest('test','a'*30,'javascript:alert(1)')
    def test_approval_required(self):
        with self.assertRaisesRegex(Conflict,'approval'):self.d.action(self.i['id'],1,'PUBLISH')
    def test_stale_draft(self):
        self.draft()
        with self.assertRaisesRegex(Conflict,'Stale'):self.d.draft(self.i['id'],1)
    def test_verification_required(self):
        r=self.draft()
        with self.assertRaisesRegex(Conflict,'verification'):self.d.action(r['id'],r['version'],'APPROVE')
    def test_end_to_end(self):
        a=self.approve();p=self.d.action(a['id'],a['version'],'PUBLISH',channel='Website');self.assertEqual(p['status'],'STAGED');self.assertEqual(len(self.d.snapshot()['outbox']),1)
    def test_duplicate_delivery(self):
        a=self.approve();p=self.d.action(a['id'],a['version'],'PUBLISH');
        with self.assertRaisesRegex(Conflict,'Duplicate'):self.d.action(p['id'],p['version'],'PUBLISH')
        self.assertEqual(len(self.d.snapshot()['outbox']),1)
    def test_stale_delivery(self):
        a=self.approve()
        with self.assertRaisesRegex(Conflict,'Stale'):self.d.action(a['id'],a['version']-1,'PUBLISH')
        self.assertEqual(len(self.d.snapshot()['outbox']),0)
    def test_revise_invalidates_approval(self):
        a=self.approve();r=self.d.action(a['id'],a['version'],'REVISE');self.assertFalse(r['verified']);self.assertIsNone(r['draft'])
    def test_number_punctuation_and_regional_digits(self):
        from app import numbers
        self.assertEqual(numbers('150 farmers.'),numbers('१५०. ১৫০, ૧૫૦'))
        self.assertNotEqual(numbers('150'),numbers('151'))
        self.assertNotEqual(numbers('150.5'),numbers('150'))
        self.assertEqual(numbers('1,50,000'),numbers('150000'))
        self.assertEqual(numbers('2,350.'),numbers('2350'))
    def test_unsupported_number(self):
        d=fallback(self.i['title'],self.i['body']);d['summary']='Invented 999 participants'
        with patch('app.make_draft',return_value=d):r=self.d.draft(self.i['id'],1)
        self.assertIn('999',r['draft']['numeric_flags'])
        with self.assertRaisesRegex(Conflict,'unsupported numbers'):self.d.action(r['id'],r['version'],'APPROVE',True)
    def test_audit_blocked(self):
        with self.assertRaises(Conflict):self.d.action(self.i['id'],1,'PUBLISH')
        self.assertEqual(self.d.snapshot()['audit'][0]['result'],'BLOCKED')
    def test_multiple_channels(self):
        a=self.approve();p=self.d.action(a['id'],a['version'],'PUBLISH');self.d.action(p['id'],p['version'],'PUBLISH',channel='Social');self.assertEqual(len(self.d.snapshot()['outbox']),2)

    def test_assignment_and_stale_guard(self):
        i=self.d.update_metadata(self.i['id'],1,'Desk editor','Urgent','2027-01-01','Verify official notice')
        self.assertEqual((i['assignee'],i['priority'],i['due'],i['version']),('Desk editor','Urgent','2027-01-01',2))
        with self.assertRaisesRegex(Conflict,'Stale'):self.d.update_metadata(i['id'],1,'Other')
        self.assertEqual(self.d.snapshot()['metrics']['blocked'],1)
    def test_invalid_assignment(self):
        with self.assertRaises(Invalid):self.d.update_metadata(self.i['id'],1,priority='unknown')
        with self.assertRaises(Invalid):self.d.update_metadata(self.i['id'],1,due='2027-02-31')
    def test_copy_edit_recomputes_numeric_guard(self):
        i=self.draft()
        edited=self.d.edit_copy(i['id'],i['version'],'summary','Invented 999 participants')
        self.assertTrue(edited['draft']['editor_modified'])
        self.assertIn('999',edited['draft']['numeric_flags'])
        with self.assertRaisesRegex(Conflict,'unsupported numbers'):self.d.action(i['id'],edited['version'],'APPROVE',True)
        corrected=self.d.edit_copy(i['id'],edited['version'],'summary','Source-supported correction without figures.')
        self.assertEqual(corrected['draft']['numeric_flags'],[])
        a=self.d.action(i['id'],corrected['version'],'APPROVE',True)
        with self.assertRaises(Conflict):self.d.edit_copy(i['id'],a['version'],'summary','Cannot edit approved copy')
    def test_stale_copy_edit(self):
        i=self.draft()
        edited=self.d.edit_copy(i['id'],i['version'],'headline','Corrected headline')
        with self.assertRaises(Conflict):self.d.edit_copy(i['id'],i['version'],'headline','Old headline')
        self.assertEqual(self.d.snapshot()['items'][0]['version'],edited['version'])


class GeminiTests(unittest.TestCase):
    def setUp(self):
        from app import DRAFT_FIELDS
        self.obj={k:'Source-supported editorial draft' for k in DRAFT_FIELDS}
        self.obj['category_suggestion']='Events'
    def valid_response(self):
        import json, io
        return io.BytesIO(json.dumps({'candidates':[{'finishReason':'STOP','content':{'parts':[{'text':json.dumps(self.obj)}]}}],'modelVersion':'gemini-test'}).encode())
    def test_native_gemini_request_and_schema(self):
        import json
        from app import gemini_draft, DRAFT_FIELDS
        with patch('app.urlopen',return_value=self.valid_response()) as mocked:
            out=gemini_draft('Test headline','Test source text','dummy-test-key','gemini-test')
            req=mocked.call_args.args[0];sent=json.loads(req.data)
            self.assertEqual(req.full_url,'https://generativelanguage.googleapis.com/v1beta/models/gemini-test:generateContent')
            self.assertIn('dummy-test-key',req.headers.values());self.assertNotIn('dummy-test-key',req.full_url)
            self.assertEqual(set(sent['generationConfig']['responseJsonSchema']['required']),set(DRAFT_FIELDS))
            self.assertIn('Gemini',out['mode']); self.assertTrue(out['hindi'])
    def test_gemini_preferred_over_openai_compatible(self):
        from app import make_draft
        with patch.dict('os.environ',{'GEMINI_API_KEY':'dummy','GEMINI_MODEL':'gemini-test','LLM_API_KEY':'other'},clear=True),patch('app.urlopen',return_value=self.valid_response()):
            self.assertIn('Gemini ·',make_draft('Title','Body text')['mode'])
    def test_gemini_failure_fallback_visible(self):
        from app import make_draft
        with patch.dict('os.environ',{'GEMINI_API_KEY':'dummy'},clear=True),patch('app.urlopen',side_effect=TimeoutError()):
            self.assertIn('offline fallback',make_draft('Title','Body text')['mode'])
    def test_malformed_gemini_fails_closed(self):
        import io
        from app import make_draft
        with patch.dict('os.environ',{'GEMINI_API_KEY':'dummy'},clear=True),patch('app.urlopen',return_value=io.BytesIO(b'{"candidates":[]}')):
            self.assertIn('offline fallback',make_draft('Title','Body text')['mode'])
    def test_groq_fallback_after_gemini_error(self):
        from app import make_draft
        env={'GEMINI_API_KEY':'dummy','GROQ_API_KEY':'dummy','GROQ_MODEL':'groq-test'}
        with patch.dict('os.environ',env,clear=True),patch('app.gemini_draft',side_effect=TimeoutError()),patch('app.groq_draft',return_value={'mode':'Groq test',**self.obj}) as groq:
            self.assertIn('Fallback from Gemini',make_draft('Title','Body text')['mode'])
            groq.assert_called_once()
    def test_token_budget_and_wall_clock(self):
        from app import output_budget,make_draft
        self.assertLess(output_budget('brief'),output_budget('x'*4000))
        with patch.dict('os.environ',{},clear=True):
            result=make_draft('Title','A source text with sufficient length.')
            self.assertGreaterEqual(result['total_generation_ms'],0)
    def test_groq_responses_schema(self):
        import json,io
        from app import groq_draft
        response={'choices':[{'finish_reason':'stop','message':{'content':json.dumps(self.obj)}}],'model':'groq-test'}
        with patch('app.urlopen',return_value=io.BytesIO(json.dumps(response).encode())) as mock:
            self.assertIn('Groq',groq_draft('Title','Body text','dummy','groq-test')['mode'])
            req=mock.call_args.args[0]
            self.assertEqual(req.full_url,'https://api.groq.com/openai/v1/chat/completions')
            self.assertEqual(json.loads(req.data)['response_format']['type'],'json_object')
    def test_generic_provider_fallback_after_gemini_error(self):
        import json,io
        from app import make_draft
        env={'GEMINI_API_KEY':'dummy','LLM_API_KEY':'dummy','LLM_BASE_URL':'https://example.com/v1','LLM_MODEL':'other-test'}
        response={'choices':[{'finish_reason':'stop','message':{'content':json.dumps(self.obj)}}]}
        with patch.dict('os.environ',env,clear=True),patch('app.gemini_draft',side_effect=TimeoutError()),patch('app.urlopen',return_value=io.BytesIO(json.dumps(response).encode())):
            self.assertIn('Fallback from Gemini',make_draft('Title','Body text')['mode'])
    def test_offline_website_preserves_source_not_only_summary(self):
        from app import fallback
        body='Sentence one. Sentence two. Sentence three.'
        self.assertIn('Sentence three.',fallback('Title',body)['website'])
    def test_invalid_category_schema(self):
        import json
        from app import parse_draft
        self.obj['category_suggestion']='Unauthorized category'
        with self.assertRaises(ValueError):parse_draft(json.dumps(self.obj))

class GeminiStartupProbeTests(unittest.TestCase):
    def test_disabled_probe_does_not_call_provider(self):
        from app import verify_gemini_startup
        with patch.dict('os.environ',{},clear=True),patch('app.gemini_draft') as mock:
            self.assertEqual(verify_gemini_startup(),'skipped');mock.assert_not_called()
    def test_opt_in_probe_calls_provider_without_storing_draft(self):
        from app import verify_gemini_startup
        with patch.dict('os.environ',{'GEMINI_VERIFY_UNTIL':'9999999999','GEMINI_API_KEY':'dummy-test-key'},clear=True),patch('app.gemini_draft',return_value={'generation_ms':123,'total_tokens':250}) as mock,patch('builtins.print') as log:
            self.assertEqual(verify_gemini_startup(),'passed');self.assertEqual(mock.call_count,1)
            self.assertIn('PASS',log.call_args.args[0]);self.assertNotIn('dummy-test-key',log.call_args.args[0])
    def test_failed_probe_does_not_crash_startup(self):
        from app import verify_gemini_startup
        with patch.dict('os.environ',{'GEMINI_VERIFY_UNTIL':'9999999999','GEMINI_API_KEY':'dummy-test-key'},clear=True),patch('app.gemini_draft',side_effect=TimeoutError()),patch('builtins.print') as log:
            self.assertEqual(verify_gemini_startup(),'failed');self.assertIn('FAIL',log.call_args.args[0])

if __name__=='__main__':unittest.main()

