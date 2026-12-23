import unittest, tempfile, os, threading
from dataclasses import replace
from guard import Gate
from replay import BASE,PO,run
class TestGuard(unittest.TestCase):
    def test_replay(self):
        r=run();self.assertEqual(r["case_count"],r["guard_exact"]);self.assertEqual(0,r["guard_unsafe"])
    def test_concurrent_same_event(self):
        with tempfile.TemporaryDirectory() as d:
            path=os.path.join(d,"test.db");g=Gate(path);g.set_po(**PO);g.close()
            barrier=threading.Barrier(2);out=[]
            def worker():
                a=Gate(path);barrier.wait();out.append(a.commit(BASE)[0]);a.close()
            ts=[threading.Thread(target=worker) for _ in range(2)]
            for t in ts:t.start()
            for t in ts:t.join(5)
            self.assertCountEqual(out,["ACCEPT","DUPLICATE"])
    def test_concurrent_distinct_events(self):
        with tempfile.TemporaryDirectory() as d:
            path=os.path.join(d,"test.db");g=Gate(path);g.set_po(**PO);g.close()
            barrier=threading.Barrier(2);out=[]
            def worker(e):
                a=Gate(path);barrier.wait();out.append(a.commit(e)[0]);a.close()
            ts=[threading.Thread(target=worker,args=(e,)) for e in [BASE,replace(BASE,event_id="E2")]]
            for t in ts:t.start()
            for t in ts:t.join(5)
            self.assertCountEqual(out,["ACCEPT","ALREADY_CONFIRMED"])
    def test_revision_monotonic(self):
        g=Gate();g.set_po(**PO)
        with self.assertRaises(ValueError):g.set_po(**PO)
        g.close()
