"""Integration-level tests of the real HTTP handler using an isolated SQLite DB."""
import json
import tempfile
import threading
import unittest
from pathlib import Path
from urllib.request import Request, urlopen
from urllib.error import HTTPError
from unittest.mock import patch
from http.server import ThreadingHTTPServer
from app import Desk, Handler, fallback


class HTTPWorkflowTests(unittest.TestCase):
    def setUp(self):
        # Deployment tests must never use provider credentials or share rate counters.
        env=patch.dict('os.environ',{},clear=True);env.start();self.addCleanup(env.stop)
        for attr,value in [('last_draft',0.0),('draft_count',0)]:
            reset=patch.object(Handler,attr,value);reset.start();self.addCleanup(reset.stop)
        self.tmp=tempfile.TemporaryDirectory()
        self.desk=Desk(Path(self.tmp.name)/'http.db');self.desk.seed()
        # Test subclass avoids modifying the actual runtime configuration.
        class TestHandler(Handler):
            desk=self.desk
            access_token='test-only-password'
            allowed_origin='https://demo.example'
            def log_message(self,*_):pass
        self.server=ThreadingHTTPServer(('127.0.0.1',0),TestHandler)
        self.thread=threading.Thread(target=self.server.serve_forever,daemon=True);self.thread.start()
        self.base='http://127.0.0.1:'+str(self.server.server_address[1])
    def tearDown(self):
        self.server.shutdown();self.server.server_close();self.thread.join();self.tmp.cleanup()
    def call(self,path,payload=None,auth=True,origin=None):
        headers={'Content-Type':'application/json'}
        if auth:headers['Authorization']='Bearer test-only-password'
        if origin:headers['Origin']=origin
        req=Request(self.base+path,data=None if payload is None else json.dumps(payload).encode(),headers=headers)
        try:
            with urlopen(req,timeout=3) as r:return r.status,json.load(r),r.headers
        except HTTPError as e:return e.code,json.load(e),e.headers
    def test_research_http_auth_and_read_only(self):
        from test_research import fixture
        import research
        research._recent.clear()
        p={'topic':'Rajasthan wheat','category':'Markets','days':'7','language':'English'}
        before=self.call('/api/state')[1]
        with patch('research.fetch_feed',return_value=fixture()) as fetch:
            self.assertEqual(self.call('/api/research/search',p,auth=False)[0],401)
            fetch.assert_not_called()
            self.assertEqual(self.call('/api/research/search',{'topic':'x'})[0],400)
            fetch.assert_not_called()
            status,result,_=self.call('/api/research/search',p)
            self.assertEqual(status,200)
            self.assertEqual(len(result['results']),1)
            self.assertEqual(self.call('/api/research/search',p)[0],429)
        after=self.call('/api/state')[1]
        for key in ('items','outbox','audit','operations'):
            self.assertEqual(before[key],after[key])
        research._recent.clear()
        with patch('research.fetch_feed',side_effect=TimeoutError):
            self.assertEqual(self.call('/api/research/search',p)[0],503)

    def test_health_and_auth(self):
        self.assertEqual(self.call('/healthz',auth=False)[0],200)
        self.assertEqual(self.call('/api/state',auth=False)[0],401)
        self.assertEqual(self.call('/api/intake',{'title':'x'},auth=False)[0],401)
    def test_cors_restricts_unapproved_origins(self):
        self.assertEqual(self.call('/api/state',origin='https://demo.example')[2]['Access-Control-Allow-Origin'],'https://demo.example')
        self.assertIsNone(self.call('/api/state',origin='https://other.example')[2]['Access-Control-Allow-Origin'])
    def test_complete_http_workflow_with_mock_gemini(self):
        _,state,_=self.call('/api/state');item=state['items'][0];i=item['id'];v=item['version']
        draft=fallback(item['title'],item['body']);draft['mode']='Gemini · mock response (unverified draft)';draft['hindi']='संपादकीय परीक्षण'
        with patch('app.gemini_draft',return_value=draft),patch.dict('os.environ',{'GEMINI_API_KEY':'mock-test-only'}):
            status,d,_=self.call('/api/draft',{'id':i,'version':v});self.assertEqual(status,200);self.assertEqual(d['draft']['hindi'],draft['hindi'])
        v=d['version'];path='/api/action'
        self.assertEqual(self.call(path,{'id':i,'version':v,'action':'APPROVE'})[0],409)
        status,a,_=self.call(path,{'id':i,'version':v,'action':'APPROVE','verified':True});self.assertEqual(status,200)
        status,p,_=self.call(path,{'id':i,'version':a['version'],'action':'PUBLISH','channel':'Website'});self.assertEqual(status,200)
        self.assertEqual(self.call(path,{'id':i,'version':p['version'],'action':'PUBLISH','channel':'Website'})[0],409)
        self.assertEqual(self.call(path,{'id':i,'version':p['version']-1,'action':'PUBLISH','channel':'Social'})[0],409)
        self.assertEqual(self.call('/api/intake',{'title':item['title'],'body':item['body'],'source':item['source']})[0],409)
        _,out,_=self.call('/api/state');self.assertEqual(len(out['outbox']),1);self.assertEqual(sum(x['result']=='BLOCKED' for x in out['audit']),4)
    def test_metadata_and_editor_http(self):
        _,state,_=self.call('/api/state');i=state['items'][0]
        p={'id':i['id'],'version':i['version'],'assignee':'Editor','priority':'High','due':'2027-01-01','notes':'Source check'}
        self.assertEqual(self.call('/api/metadata',p,auth=False)[0],401)
        status,updated,_=self.call('/api/metadata',p);self.assertEqual(status,200);self.assertEqual(updated['priority'],'High')
        self.assertEqual(self.call('/api/metadata',p)[0],409)
        with patch('app.make_draft',return_value=fallback(i['title'],i['body'])),patch.dict('os.environ',{'GEMINI_API_KEY':'','LLM_API_KEY':''}):
            status,d,_=self.call('/api/draft',{'id':i['id'],'version':updated['version']})
        self.assertEqual(status,200)
        status,e,_=self.call('/api/edit',{'id':i['id'],'version':d['version'],'field':'headline','content':'Editorial correction'})
        self.assertEqual(status,200);self.assertEqual(e['draft']['headline'],'Editorial correction')
        self.assertEqual(self.call('/api/edit',{'id':i['id'],'version':d['version'],'field':'headline','content':'Stale correction'})[0],409)
    def test_static_app_files(self):
        for path in ('/','/style.css','/ui.js','/config.js','/login-field.webp'):
            with urlopen(self.base+path,timeout=3) as r:
                self.assertEqual(r.status,200);self.assertGreater(len(r.read()),100)
                if path.endswith('.webp'):self.assertEqual(r.headers.get_content_type(),'image/webp')


    def test_operations_http_auth_and_guards(self):
        payload={'kind':'FIELD_REPORT','reference':'DEMO-FTJ-99','region':'Rajasthan','title':'Synthetic field report','details':'Fictional report for testing only. Editorial review is required.','source':'https://krishijagran.com/ftj/','inbound':'Demo WhatsApp'}
        self.assertEqual(self.call('/api/ops/intake',payload,auth=False)[0],401)
        status,row,_=self.call('/api/ops/intake',payload);self.assertEqual(status,200)
        self.assertEqual(self.call('/api/ops/intake',payload)[0],409)
        path='/api/ops/action';i=row['id'];v=row['version']
        self.assertEqual(self.call(path,{'id':i,'version':v,'action':'STAGE'})[0],409)
        self.assertEqual(self.call(path,{'id':i,'version':v,'action':'REVIEW'},auth=False)[0],401)
        status,row,_=self.call(path,{'id':i,'version':v,'action':'REVIEW'});self.assertEqual(status,200)
        self.assertEqual(self.call(path,{'id':i,'version':v,'action':'VERIFY','verified':True})[0],409)
        self.assertEqual(self.call(path,{'id':i,'version':row['version'],'action':'VERIFY'})[0],409)
        status,row,_=self.call(path,{'id':i,'version':row['version'],'action':'VERIFY','verified':True});self.assertEqual(status,200)
        status,row,_=self.call(path,{'id':i,'version':row['version'],'action':'STAGE'});self.assertEqual(status,200);self.assertTrue(row['receipt'].startswith('SIM-'))
        self.assertEqual(self.call(path,{'id':i,'version':row['version'],'action':'STAGE'})[0],409)
        _,state,_=self.call('/api/state');self.assertEqual(len(state['operations']),1);self.assertEqual(state['operations'][0]['status'],'STAGED');self.assertEqual(len(state['outbox']),0)
        self.assertTrue(any(x['action']=='OPS_STAGE' and x['result']=='BLOCKED' for x in state['audit']))
    def test_operations_demo_ref_and_clarification(self):
        payload={'kind':'DELEGATE_REQUEST','reference':'real-contact','region':'Delhi','title':'Synthetic delegate','details':'Fictional event intake requiring confirmation.','source':'https://krishijagran.com/','inbound':'Form'}
        self.assertEqual(self.call('/api/ops/intake',payload)[0],400)
        payload['reference']='DEMO-PASS-42'
        status,row,_=self.call('/api/ops/intake',payload);self.assertEqual(status,200)
        i=row['id'];path='/api/ops/action'
        _,row,_=self.call(path,{'id':i,'version':row['version'],'action':'REVIEW'})
        status,row,_=self.call(path,{'id':i,'version':row['version'],'action':'REQUEST_INFO'});self.assertEqual(status,200);self.assertEqual(row['status'],'NEEDS_INFO')
        self.assertEqual(self.call(path,{'id':i,'version':row['version'],'action':'VERIFY','verified':True})[0],409)
        status,row,_=self.call(path,{'id':i,'version':row['version'],'action':'REVIEW'});self.assertEqual(status,200);self.assertEqual(row['status'],'REVIEW')
    def test_operations_seed_isolated_and_idempotent(self):
        _,before,_=self.call('/api/state');self.desk.seed_ops();self.desk.seed_ops()
        _,state,_=self.call('/api/state');self.assertEqual(len(state['operations']),4);self.assertEqual(len(state['items']),len(before['items']))
        self.assertEqual(len({x['kind'] for x in state['operations']}),4)


    def test_operations_webhook_idempotency_and_metrics(self):
        from concurrent.futures import ThreadPoolExecutor
        payload={'event_id':'DEMO-EVENT-RETRY1','payload':{'kind':'DELEGATE_REQUEST','reference':'DEMO-PASS-RETRY1','region':'Delhi','title':'Synthetic retry record','details':'A fictional registration delivered twice for testing.','source':'https://krishijagran.com/','inbound':'Demo WhatsApp'}}
        path='/api/ops/webhook'
        self.assertEqual(self.call(path,payload,auth=False)[0],401)
        with ThreadPoolExecutor(max_workers=2) as pool:
            results=list(pool.map(lambda _:self.call(path,payload),range(2)))
        self.assertEqual([r[0] for r in results],[200,200])
        first,second=[r[1] for r in results]
        self.assertEqual(first['record_id'],second['record_id']);self.assertEqual({first['replay'],second['replay']},{True,False})
        changed={'event_id':payload['event_id'],'payload':{**payload['payload'],'title':'Changed synthetic title'}}
        self.assertEqual(self.call(path,changed)[0],409)
        other={'event_id':'DEMO-EVENT-RETRY2','payload':payload['payload']}
        self.assertEqual(self.call(path,other)[0],409)
        bad={'event_id':'DEMO-EVENT-WRONG','payload':{**payload['payload'],'inbound':'Form'}}
        self.assertEqual(self.call(path,bad)[0],400)
        _,state,_=self.call('/api/state');self.assertEqual(len(state['operations']),1)
        m=state['operations_metrics'];self.assertEqual(m['total'],1);self.assertEqual(m['pending'],1);self.assertEqual(m['unique_events'],1);self.assertEqual(m['replays'],1);self.assertEqual(m['blocked'],2)
        self.assertEqual(m['by_kind'],{'DELEGATE_REQUEST':1})

if __name__=='__main__': unittest.main()

