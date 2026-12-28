"""Postgres integration on an isolated temporary schema; never touches production tables."""
import json, os, threading, unittest, uuid
from pathlib import Path
from tempfile import TemporaryDirectory
from concurrent.futures import ThreadPoolExecutor
from urllib.request import Request, urlopen
from urllib.error import HTTPError
from http.server import ThreadingHTTPServer
from unittest.mock import patch
from app import Desk, Handler, fallback

TEST_URL=os.getenv('AGRIDESK_TEST_DATABASE_URL','')
DIRECT_URL=os.getenv('DATABASE_URL_UNPOOLED','')

@unittest.skipUnless(TEST_URL,'set AGRIDESK_TEST_DATABASE_URL to exercise real Postgres')
class PostgresWorkflowTests(unittest.TestCase):
    def test_postgres_http_workflows_and_persistence(self):
        schema='agridesk_test_'+uuid.uuid4().hex[:12]
        with TemporaryDirectory() as d:
            desk=Desk(Path(d)/'unused.db',TEST_URL,DIRECT_URL or None,schema)
            self.addCleanup(desk.pg.cleanup_test_schema)
            desk.seed();desk.seed_ops()
            class TestHandler(Handler):
                access_token='local-test-token-only'
                allowed_origin=''
                def log_message(self,*_):pass
            TestHandler.desk=desk
            server=ThreadingHTTPServer(('127.0.0.1',0),TestHandler)
            thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
            base='http://127.0.0.1:'+str(server.server_address[1])
            def call(path,p=None,auth=True):
                headers={'Content-Type':'application/json'}
                if auth:headers['Authorization']='Bearer local-test-token-only'
                req=Request(base+path,data=None if p is None else json.dumps(p).encode(),headers=headers)
                try:
                    with urlopen(req,timeout=25) as resp:return resp.status,json.load(resp)
                except HTTPError as exc:return exc.code,json.load(exc)
            try:
                self.assertEqual(call('/healthz',auth=False),(200,{'status':'ok','service':'AgriDesk','storage':'postgres'}))
                self.assertEqual(call('/api/state',auth=False)[0],401)
                _,state=call('/api/state');self.assertEqual(state['storage'],'Neon Postgres')
                row=state['items'][0];i=row['id'];v=row['version']
                with patch('app.make_draft',side_effect=fallback), patch.dict(os.environ,{},clear=True):
                    status,row=call('/api/draft',{'id':i,'version':v});self.assertEqual(status,200)
                self.assertEqual(call('/api/action',{'id':i,'version':row['version'],'action':'APPROVE'})[0],409)
                status,row=call('/api/action',{'id':i,'version':row['version'],'action':'APPROVE','verified':True});self.assertEqual(status,200)
                status,row=call('/api/action',{'id':i,'version':row['version'],'action':'PUBLISH','channel':'Website'});self.assertEqual(status,200)
                event={'event_id':'DEMO-EVENT-PG1','payload':{'kind':'DELEGATE_REQUEST','reference':'DEMO-PG-1','region':'Rajasthan','title':'Synthetic Postgres request','details':'Fictional event request with no personal data.','source':'https://krishijagran.com/','inbound':'Demo WhatsApp'}}
                with ThreadPoolExecutor(max_workers=2) as pool:
                    results=list(pool.map(lambda x:call('/api/ops/webhook',event),range(2)))
                self.assertEqual([x[0] for x in results],[200,200]);rr=[x[1] for x in results]
                self.assertEqual(rr[0]['record_id'],rr[1]['record_id']);self.assertEqual({r['replay'] for r in rr},{True,False})
                _,state=call('/api/state');self.assertEqual(state['operations_metrics']['unique_events'],1);self.assertEqual(state['operations_metrics']['replays'],1)
                newdesk=Desk(Path(d)/'unused.db',TEST_URL,DIRECT_URL or None,schema)
                self.assertEqual(newdesk.snapshot()['outbox'],state['outbox'])
                self.assertEqual(newdesk.snapshot()['operations_metrics']['unique_events'],1)
                self.assertEqual(newdesk.snapshot()['operations_metrics']['replays'],1)
                print('POSTGRES E2E PASS: health/auth, editorial draft/approval/staging, concurrent webhook replay and persisted records after reconnect',flush=True)
            finally:
                server.shutdown();server.server_close();thread.join()
