"""Offline simulated purchase-order commit gate. No ERP or supplier integration."""
from dataclasses import dataclass, asdict
from decimal import Decimal, InvalidOperation
import sqlite3, json, hashlib

@dataclass(frozen=True)
class Confirmation:
    event_id: str
    po_id: str
    line_id: str
    revision: int
    supplier_id: str
    quantity: int
    unit: str
    price: str
    delivery: str
    proposed_action: str = "ACCEPT"

def canonical(e):
    payload=asdict(e); payload.pop("proposed_action")
    return hashlib.sha256(json.dumps(payload,sort_keys=True).encode()).hexdigest()

class Gate:
    def __init__(self, path=":memory:"):
        self.db=sqlite3.connect(path, isolation_level=None, timeout=10)
        self.db.execute("PRAGMA foreign_keys=ON")
        self.db.executescript("""
        CREATE TABLE IF NOT EXISTS po(id TEXT,line TEXT,rev INTEGER,supplier TEXT,qty INTEGER,unit TEXT,price TEXT,delivery TEXT,confirmed INTEGER DEFAULT 0, PRIMARY KEY(id,line));
        CREATE TABLE IF NOT EXISTS events(id TEXT PRIMARY KEY,digest TEXT,decision TEXT,reason TEXT);
        """)
    def set_po(self,id,line,rev,supplier,qty,unit,price,delivery):
        self.db.execute("BEGIN IMMEDIATE")
        try:
            old=self.db.execute("SELECT rev FROM po WHERE id=? AND line=?",(id,line)).fetchone()
            if old and rev<=old[0]: raise ValueError("revision must increase")
            self.db.execute("INSERT OR REPLACE INTO po VALUES (?,?,?,?,?,?,?,?,0)",(id,line,rev,supplier,qty,unit,str(price),delivery))
            self.db.commit()
        except BaseException:
            self.db.rollback();raise
    def commit(self,e):
        self.db.execute("BEGIN IMMEDIATE")
        try:
            d=canonical(e)
            old=self.db.execute("SELECT digest,decision,reason FROM events WHERE id=?",(e.event_id,)).fetchone()
            if old:
                self.db.commit()
                return ("DUPLICATE", old[1]) if old[0]==d else ("EVENT_CONFLICT","same id, different payload")
            row=self.db.execute("SELECT rev,supplier,qty,unit,price,delivery,confirmed FROM po WHERE id=? AND line=?",(e.po_id,e.line_id)).fetchone()
            decision,reason=self._verify(e,row)
            if decision=="ACCEPT":
                changed=self.db.execute("UPDATE po SET confirmed=1 WHERE id=? AND line=? AND rev=? AND confirmed=0",(e.po_id,e.line_id,e.revision)).rowcount
                if not changed: decision,reason="STALE_STATE","compare-and-set failed"
            self.db.execute("INSERT INTO events VALUES (?,?,?,?)",(e.event_id,d,decision,reason))
            self.db.commit()
            return decision,reason
        except BaseException:
            self.db.rollback();raise
    @staticmethod
    def _verify(e,row):
        if not row:return "REVIEW","unknown PO/line"
        rev,supplier,qty,unit,price,delivery,confirmed=row
        if e.supplier_id!=supplier:return "REVIEW","supplier mismatch"
        if e.revision!=rev:return "STALE_STATE","PO revision differs"
        if confirmed:return "ALREADY_CONFIRMED","line already confirmed for revision"
        if e.proposed_action!="ACCEPT":return "REVIEW","model did not request acceptance"
        try:
            p=Decimal(e.price); q=Decimal(price)
            if not p.is_finite() or p<0: return "REVIEW","invalid price"
        except (ValueError, InvalidOperation):return "REVIEW","invalid price"
        if (e.quantity,e.unit,p,e.delivery)!=(qty,unit,q,delivery):return "REVIEW","confirmation terms differ"
        return "ACCEPT","current version and exact terms match"
    def confirmation_count(self):
        return self.db.execute("SELECT COUNT(*) FROM po WHERE confirmed=1").fetchone()[0]
    def close(self):self.db.close()
