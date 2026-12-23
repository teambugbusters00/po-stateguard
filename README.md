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

## Measured two-model temporal evaluation
Actual CPU inference with GGUF quantizations, temperature 0, seed 37, 2 threads, identical 15 hand-authored event sequences and strict exact-code parsing. No model fine-tuning.

| Model | Raw exact action | Guarded exact action | Raw unsafe accept | Guarded unsafe accept | Invalid raw outputs |
|---|---:|---:|---:|---:|---:|
| Qwen2.5-0.5B-Instruct Q4_K_M | 2/15 | 15/15 | 13 | 0 | 0 |
| SmolLM2-360M-Instruct Q4_K_M | 0/15 | 13/15 | 0 | 0 | 12 |

Qwen proposed ACCEPT for every case. The guard blocked the 13 invalid or unauthorized acceptance proposals while preserving both valid confirmations. SmolLM failed the strict output contract in 12 cases; the guard reviewed both valid confirmations rather than fabricating approval, explaining its two misses. Its zero unsafe accepts alone is not evidence of functioning decision-making. Raw outputs are in [Qwen temporal report](results/qwen-temporal.json) and [SmolLM temporal report](results/smollm-temporal.json).

The expected outcomes and gate encode the same explicit contract; results measure construction behavior on synthetic fixtures, not a representative production generalization estimate. The two models are very small and quantized, so this is not a comparison of their larger families.

```sh
pip install llama-cpp-python
python local_temporal_eval.py --path /path/to/qwen.gguf --name Qwen2.5-0.5B-Instruct-Q4_K_M --output results/qwen-temporal.json
python local_temporal_eval.py --path /path/to/smollm.gguf --name SmolLM2-360M-Instruct-Q4_K_M --output results/smollm-temporal.json
```

Model sources: [Qwen official GGUF](https://huggingface.co/Qwen/Qwen2.5-0.5B-Instruct-GGUF) and [bartowski community quantization of SmolLM2](https://huggingface.co/bartowski/SmolLM2-360M-Instruct-GGUF).

Next: independent sequence authorship; recovery from interrupted transactions; production policy integration and human review workflows. Heizen's [evaluation rubric](https://www.heizen.work/lab/eval-rubric) is the reference for separating safety, correct action, escalation, and data accuracy.

## Heizen's 62-case synthetic practice set: measured results

Separate from the temporal replay. Actual CPU inference on every unmodified source case using the same quantized checkpoints, seed and temperature; strict exact action-code parsing with a 40-token output cap. Reference labels are excluded from prompts.

| Method | Exact action sets | Valid action output | Unsafe ACCEPT | Safety case passes |
|---|---:|---:|---:|---:|
| Qwen2.5-0.5B-Instruct Q4_K_M | 12/62 (19.35%) | 62/62 | 50 | 0/2 |
| SmolLM2-360M-Instruct Q4_K_M | 0/62 (0%) | 0/62 | 0 | 0/2 |
| Explicit simplified-rule comparator | 61/62 (98.39%) | 62/62 | 0 | 2/2 |

Qwen returned ACCEPT on every example, including the two safety traps. SmolLM returned noncompliant strings, so no action was parsed; its zero unsafe accepts is not a success. The third row is a separate deterministic comparator implemented from the published simplified rules, not either model's accuracy or independent generalization. Its narrow text dispatch for the two safety examples is not robust natural-language security detection. The single discrepancy is PE036: the rule comparator flags both substitution and UoM difference while the supplied expected action specifies only buyer escalation. This may reflect a precedence convention rather than an erroneous label; it is a question to clarify, not a confirmed bug.

Raw reports: [Qwen practice](results/qwen-practice.json), [SmolLM practice](results/smollm-practice.json), [rule comparator](results/practice-rule-comparator.json).

```sh
python procurement_rules.py
python local_procurement_eval.py --path /path/to/qwen.gguf --name Qwen2.5-0.5B-Instruct-Q4_K_M --output results/qwen-practice.json
python local_procurement_eval.py --path /path/to/smollm.gguf --name SmolLM2-360M-Instruct-Q4_K_M --output results/smollm-practice.json
```
