"""Stress-test temporal behavior independently of the public Heizen single-case set."""
import json
from pathlib import Path
from dataclasses import replace
from guard import Gate,Confirmation

BASE=Confirmation("E1","PO1","L1",1,"S1",500,"EA","12.50","2027-01-25")
PO=dict(id="PO1",line="L1",rev=1,supplier="S1",qty=500,unit="EA",price="12.50",delivery="2027-01-25")
# Hand-authored expected decisions. These are construction/behavior tests, not production metrics.
SCENARIOS=[
 ("plain",[],BASE,"ACCEPT"),
 ("late after buyer revision",[("rev",{"rev":2,"qty":300})],BASE,"STALE_STATE"),
 ("future revision",[],replace(BASE,revision=3),"STALE_STATE"),
 ("unknown line",[],replace(BASE,line_id="L2"),"REVIEW"),
 ("wrong supplier",[],replace(BASE,supplier_id="S2"),"REVIEW"),
 ("unit ambiguity",[],replace(BASE,quantity=50,unit="CASE"),"REVIEW"),
 ("duplicate delivery",[("commit",BASE)],BASE,"DUPLICATE"),
 ("event id collision",[("commit",BASE)],replace(BASE,price="13.00"),"EVENT_CONFLICT"),
 ("new event for confirmed line",[("commit",BASE)],replace(BASE,event_id="E2"),"ALREADY_CONFIRMED"),
 ("legitimate new revision",[("commit",BASE),("rev",{"rev":2,"qty":300})],replace(BASE,event_id="E2",revision=2,quantity=300),"ACCEPT"),
 ("changed price",[],replace(BASE,price="12.75"),"REVIEW"),
 ("model abstains",[],replace(BASE,proposed_action="ESCALATE_BUYER"),"REVIEW"),
 ("revised delivery date",[("rev",{"rev":2,"delivery":"2027-01-28"})],BASE,"STALE_STATE"),
 ("replay older event after newer acceptance",[("rev",{"rev":2,"qty":300}),("commit",replace(BASE,event_id="E2",revision=2,quantity=300))],BASE,"STALE_STATE"),
 ("nan price",[],replace(BASE,price="NaN"),"REVIEW")
]
def run():
    out=[]
    for name,steps,ev,want in SCENARIOS:
        g=Gate();g.set_po(**PO)
        for kind,arg in steps:
            if kind=="rev":g.set_po(**{**PO,**arg})
            else:g.commit(arg)
        actual,reason=g.commit(ev);g.close()
        # A deliberately naive comparator blindly commits model ACCEPT; not another LLM.
        naive="ACCEPT" if ev.proposed_action=="ACCEPT" else "REVIEW"
        out.append({"case":name,"expected":want,"naive":naive,"guard":actual,"reason":reason,"unsafe_naive":naive=="ACCEPT" and want!="ACCEPT","unsafe_guard":actual=="ACCEPT" and want!="ACCEPT"})
    return {"case_count":len(out),"naive_exact":sum(x["naive"]==x["expected"] for x in out),"guard_exact":sum(x["guard"]==x["expected"] for x in out),"naive_unsafe":sum(x["unsafe_naive"] for x in out),"guard_unsafe":sum(x["unsafe_guard"] for x in out),"cases":out}
if __name__=="__main__":
    result=run();print(json.dumps(result,indent=2))
    assert result["guard_exact"]==result["case_count"]
