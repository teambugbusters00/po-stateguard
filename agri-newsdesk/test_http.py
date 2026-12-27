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
        for path in ('/','/style.css','/ui.js','/config.js'):
            with urlopen(self.base+path,timeout=3) as r:
                self.assertEqual(r.status,200);self.assertGreater(len(r.read()),100)

if __name__=='__main__': unittest.main()

