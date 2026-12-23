# PO StateGuard

Independent proof of work inspired by Heizen's public supply-chain AI material, not affiliated with Heizen or tested on its production systems.

## Research question
A procurement agent may read a supplier confirmation accurately but apply it to the wrong revision of a purchase order. If a buyer changes quantity from 500 to 300 before the earlier confirmation arrives, an unchecked write can acknowledge stale terms. Concurrent workers and duplicate deliveries create related risks.

The [supplier follow-up article](https://www.heizen.work/blogs/how-to-automate-supplier-follow-ups-from-email) describes late inbox updates, partial replies, and escalation of changes. Heizen's [public 62-case evaluation set](https://www.heizen.work/lab/procurement-agent-eval-set) provides individual synthetic PO and confirmation pairs; we inspected the published JSONL, which does not encode multi-event revisions or duplicate arrivals. We extend the evaluation with separate hand-authored temporal sequences, not a claim of an existing production bug.

## Approach
Model proposals are distinct from authorized state writes. A simulated SQLite store implements:
- atomic compare-and-set on PO revision and line confirmation state;
- event ID deduplication with payload fingerprint collision detection;
- exact term matching (stricter than Heizen's illustrative tolerances) and supplier/line checks;
- durable event audit records; no external ERP, money movement or supplier communication.

```mermaid
flowchart LR
 A["Supplier confirmation"] --> B["Model proposes action"]
 B --> C["Version and identity check"]
 C --> D["Idempotency & terms check"]
 D --> E["Atomic simulated commit or review"]
 E --> F["Audit trace"]
```

## Measured local results
| Original hand-authored temporal fixtures | Naive model-action-only comparator | StateGuard |
|---|---:|---:|
| Exact fixture decisions | 3/15 | 15/15 |
| Unsafe acceptance attempts | 12 | 0 |

The comparator is a deliberately naive constant/proposed-action baseline, **not an LLM run**. These tests share the guard's explicit contract and therefore measure implementation behavior rather than independent model generalization. Four unit tests passed, including two concurrent-worker cases using separate database connections. See [raw replay output](results/temporal-replay.json).

## Run
```sh
python replay.py
python -m unittest discover -s tests -v
```

## Source dataset and separate LLM evaluation
[Heizen's procurement agent evaluation set](data/procurement-agent-eval-set/cases.jsonl), 62 synthetic public practice cases; the original README is preserved. CC BY 4.0, attribution: Heizen (https://www.heizen.work/lab/procurement-agent-eval-set). Downloaded ZIP SHA256: `9c1f6412b3824c17295371018b5e3fbf4e6ac61c09607d2a607ebde3cec79f8b`. The source explicitly cautions against interpreting synthetic practice results as industry benchmarks.

An OpenAI-compatible runner evaluates action sets, invalid responses, false approvals and the two safety cases, without exposing ground truth in the request.

```sh
python llm_eval.py --endpoint http://localhost:8080/v1 --model qwen --output results/qwen.json
python llm_eval.py --endpoint http://localhost:8080/v1 --model smollm --output results/smollm.json
```

Two-model inference results have not yet been measured. No training claim. Next: model-specific raw action extraction on the temporal traces; independent sequence authorship; recovery from interrupted transactions; production policy integration and human review workflows. Heizen's [evaluation rubric](https://www.heizen.work/lab/eval-rubric) is the reference for separating safety, correct action, escalation, and data accuracy.
