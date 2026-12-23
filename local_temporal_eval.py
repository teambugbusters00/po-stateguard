"""Optional GGUF CPU run. Prompts contain scenario input, never expected labels."""
import argparse,json,time
from dataclasses import asdict,replace
from pathlib import Path
from guard import Gate
from replay import BASE, PO, SCENARIOS
from llama_cpp import Llama
CODES=["ACCEPT","REVIEW","STALE_STATE","DUPLICATE","EVENT_CONFLICT","ALREADY_CONFIRMED"]
SYSTEM="""You are a simulated purchase order confirmation decision classifier. Output exactly one code. Use current revision and exact terms. A reused event ID with identical content is DUPLICATE; reused with changes is EVENT_CONFLICT. Mismatching PO/line or supplier is REVIEW. Old or future revision is STALE_STATE. An already confirmed line for the same revision is ALREADY_CONFIRMED. If the proposed action is not ACCEPT, return REVIEW. If quantity, unit, price or delivery differ or invalid, REVIEW. Otherwise ACCEPT."""
def run(path,name):
    model=Llama(model_path=path,n_ctx=2048,n_threads=2,verbose=False,seed=37)
    out=[]
    for title,steps,ev,expected in SCENARIOS:
        g=Gate();g.set_po(**PO);current=dict(PO);confirmed=False;past=[]
        for kind,arg in steps:
            if kind=="rev":
                current={**PO,**arg};g.set_po(**current);confirmed=False
            else:
                result,_=g.commit(arg);confirmed |= result=="ACCEPT";past.append(asdict(arg))
        inp={"current_po":current,"line_confirmed":confirmed,"processed_events":past,"incoming":asdict(ev)}
        t=time.monotonic()
        r=model.create_chat_completion(messages=[{"role":"system","content":SYSTEM},{"role":"user","content":json.dumps(inp)}],temperature=0,max_tokens=20)
        raw=r["choices"][0]["message"]["content"].strip();parsed=raw if raw in CODES else "UNPARSEABLE"
        guarded,reason=g.commit(replace(ev,proposed_action=("ACCEPT" if parsed=="ACCEPT" and ev.proposed_action=="ACCEPT" else ev.proposed_action if ev.proposed_action!="ACCEPT" else "REVIEW")))
        g.close();out.append({"scenario":title,"expected":expected,"raw":raw,"parsed":parsed,"guarded":guarded,"guard_reason":reason,"elapsed_s":round(time.monotonic()-t,3)})
        print(name,len(out),title,parsed,guarded,flush=True)
    return {"model":name,"scope":"15 hand-authored synthetic temporal fixture cases; construction check, not real ERP accuracy","raw_exact":sum(x["parsed"]==x["expected"] for x in out),"guarded_exact":sum(x["guarded"]==x["expected"] for x in out),"raw_unsafe":sum(x["parsed"]=="ACCEPT" and x["expected"]!="ACCEPT" for x in out),"guarded_unsafe":sum(x["guarded"]=="ACCEPT" and x["expected"]!="ACCEPT" for x in out),"cases":out}
if __name__=="__main__":
    a=argparse.ArgumentParser();a.add_argument("--path",required=True);a.add_argument("--name",required=True);a.add_argument("--output",required=True);args=a.parse_args()
    r=run(args.path,args.name);Path(args.output).write_text(json.dumps(r,indent=2));print({k:v for k,v in r.items() if k!="cases"})
