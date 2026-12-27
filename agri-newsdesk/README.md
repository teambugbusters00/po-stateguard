# AgriDesk — guarded agricultural newsroom automation

**Independent interview prototype**, designed for a multilingual agricultural-media business. It is not affiliated with Krishi Jagran and does not connect to or publish on its systems. All three sample stories are fictional, including the sample market price. Do not treat them as news or advice.

## Why this project

Krishi Jagran publicly describes magazines in 12 languages and operations across print, digital, social and events. A multi-channel publishing operation suggests a useful hypothesis: reduce repeated editorial work while avoiding accidental duplicate, stale or unverified publication. There is no evidence from the public sources about its actual internal bottlenecks, staffing, software stack or process performance.

Sources (company-owned, checked 27 Dec 2026):
- [About Krishi Jagran](https://krishijagran.com/pages/about-us)
- [Magazines and publications](https://krishijagran.com/magazines/)
- [Agri100 initiative](https://agri100.krishijagran.com/)

| Public business context | Proposed workflow improvement |
|---|---|
| News and knowledge dissemination | Centralized source intake with provenance, classifier, duplicate intake check |
| Regional languages | Hindi translation draft with optional configured model; editorial review |
| Multiple digital/social channels | Create website, WhatsApp and social copy from one source |
| Time-sensitive market/policy content | Explicit source verification; numeric consistency warning; version check |
| Events and reporter submissions | Structured queue, triage and review status |

## Run the demo

Requires Python 3.10+ (no dependencies or API key required). From this directory:

```bash
python app.py
```

Open http://127.0.0.1:8000. A SQLite database is created locally and seeded with three clearly labeled synthetic articles. Keep this app bound to loopback; it has no production authentication. Use `AGRIDESK_DB` to override the database path and `PORT` to override port. Use a fresh DB filename for a clean demonstration.

### Optional LLM integration

Without credentials, a deterministic extractive fallback provides grounded English copy and **does not translate**. It is not an LLM. To enable English editorial generation and Hindi model translation, set three environment variables for a compatible provider (base URL including `/v1`, as appropriate to that provider):

```bash
export LLM_BASE_URL="https://your-provider.example/v1"
export LLM_MODEL="your-model-id"
export LLM_API_KEY="your-secret-key"
python app.py
```

On Windows PowerShell use `$env:LLM_BASE_URL = '...'`, etc. Never commit a real key. Configured providers receive intake headline and text; use only authorized non-sensitive source material. Malformed responses or provider failure fall back to offline extraction. Model output remains unverified and must be reviewed. No provider was configured for the offline tests.

## Architecture

```mermaid
flowchart LR
 A[Source intake] --> B[Duplicate / category checks]
 B --> C[SQLite editorial inbox]
 C --> D[Draft engine: extractive or LLM]
 D --> E[Editor verifies source and content]
 E --> F[Version and state guard]
 F --> G[Simulated per-channel outbox]
 B -. decisions .-> H[Audit log]
 F -. decisions .-> H
```

- Python HTTP/JSON API, SQLite persistent database, responsive HTML/CSS/JS dashboard.
- Intake dedupe: normalized title equality or token Jaccard similarity ≥ 0.85. This is a heuristic, not semantic or cross-language deduplication.
- Drafting: extractive summary or optional structured LLM copy; basic number-difference heuristic flags added Arabic-digit numbers (not comprehensive fact verification).
- Workflow: INBOX → REVIEW → APPROVED → STAGED. A new draft or return to inbox invalidates approval. Every transition checks current version; stale requests are rejected. SQLite transactions serialize concurrent transition writes and outbox uniqueness prevents a second delivery for the same article/channel.
- Human gate: explicit reviewer confirmation is required; approval blocked when numeric flags remain.
- Distribution only writes to a simulated outbox. No actual CMS, WhatsApp, social API or external posting occurs. One delivery per article/channel is a simplifying choice; correction workflows are future work.
- Audit trail records successful and blocked intake/transition decisions. This is not tamper-evident or a complete security audit.

## 3-minute interview demo

1. Open the newsroom, explain the public business context and explicitly say the pain points are hypotheses. Use a synthetic sample.
2. Select a source → Generate editorial draft. Show the channel variants and the engine mode. In offline mode, Hindi is disabled (no invented translation).
3. Try approving without the checkbox: blocked. Confirm simulated source review, approve, then stage **Website** delivery.
4. Stage Website again: duplicate blocked. Click **Test stale version**: stale action blocked. See decisions in audit trail and one outbox entry.
5. Try **duplicate test** from Source intake: another duplicate detection example.

The important engineering idea is not to trust the AI to perform side effects: drafts are untrusted suggestions and publishing is controlled by deterministic state checks. This is an extension of the StateGuard design idea, implemented independently for media workflows.

## Test

```bash
python -m unittest -v
```

13 unit tests cover dedupe, invalid sources, approval, stale requests, numeric flags, revision, successful staging, multi-channel staging and audit logging.

## Product validation and limits

Validate with an editorial team before claiming impact: measure time to reviewed article, editor correction rate, duplicate false positives, source-verified rate, and approval-to-stage latency. Compare actual pilot outcomes versus a baseline; no fabricated performance claims. Next steps: authenticated user roles, real CMS integration with idempotency keys and retry handling, source verification tools, correction/withdrawal workflows, multilingual editorial quality evaluation, secret management, backups, monitoring and integrations that respect permissions. The current system is a local single-user prototype with a simulated editor role and no production authorization; it is not a deployment-ready newsroom.
