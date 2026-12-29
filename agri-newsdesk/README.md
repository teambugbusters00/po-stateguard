# AgriDesk — agricultural newsroom OS

Version 2 adds a responsive operations workspace: overview, searchable story desk, source intake, language studio, distribution, analytics, audit and settings. Desk assignments, priorities, due dates, notes and copy corrections are persisted through the same guarded API.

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
| Regional languages | 12 regional-language draft variants; editorial review |
| Multiple digital/social channels | Create website, WhatsApp and social copy from one source |
| Time-sensitive market/policy content | Explicit source verification; numeric consistency warning; version check |
| Events and reporter submissions | Structured queue, triage and review status |

## Run the demo

Requires Python 3.10+ (no dependencies or API key required). From this directory:

```bash
python app.py
```

Open http://127.0.0.1:8000. A SQLite database is created locally and seeded with three clearly labeled synthetic articles. Keep this app bound to loopback; it has no production-grade authentication. Use `AGRIDESK_DB` to override the database path and `PORT` to override port. Use a fresh DB filename for a clean demonstration.

### Gemini integration

Without credentials, the local deterministic extractive fallback generates English editorial copy and explicitly does not translate. Configure Gemini in the server environment (never browser code):

```bash
export GEMINI_API_KEY="your-secret-key"
export GEMINI_MODEL="gemini-3.5-flash-lite"  # optional, set to a model available to your project
python app.py
```

Use `$env:GEMINI_API_KEY = '...'` in PowerShell. The Gemini-native REST API uses a JSON response schema and produces English web, WhatsApp, and social copy, 12 localization drafts (Hindi, Marathi, Gujarati, Bengali, Tamil, Telugu, Kannada, Malayalam, Punjabi, Odia, Assamese and Urdu), a suggested category and a human verification checklist. It does not independently check source accuracy. Model responses are validated, failures fall back to offline extraction with a visible status, and measured latency/token counts are displayed when returned. Provider availability and actual translations require a real key. Only use authorized non-sensitive source text. Gemini receives that text when configured. Legacy OpenAI-compatible settings remain supported for local testing, but Gemini takes priority.

### Deploy from GitHub to Render (free demo)

Use a Python Web Service from this repository's `agridesk-interview` branch, with root directory `agri-newsdesk`, build command `python -m unittest -v`, and start command `python app.py`. Set `HOST=0.0.0.0`, `DEMO_ACCESS_TOKEN` to a strong unique access code, and optionally `GEMINI_API_KEY` and `GEMINI_MODEL` in **Environment** (not source files). Configure HTTP health check `/healthz`. `PORT` is injected by the hosting platform. The app refuses public binding without an access token of at least 12 characters; auth protects all API state and mutations. The access code is entered in the dashboard and kept in browser session storage. The server itself holds the Gemini key and never returns it to the browser. A per-process limited number of AI requests and a small generation cooldown reduce demo cost; this is not a full production quota/auth system. On Render's free instance SQLite data is ephemeral and resets on redeploy, restart or spin-down, and the service may cold start. No persistent production DB or real publishing is implied.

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

30 unit and HTTP integration tests cover dedupe, invalid sources, approval, stale requests, numeric flags, revision, successful staging, multi-channel staging audit logging, Gemini schema parsing and failure fallback. HTTP integration tests check protected access, CORS and guarded state transitions. Live Gemini output is unverified until a key is configured.

## Product validation and limits

Validate with an editorial team before claiming impact: measure time to reviewed article, editor correction rate, duplicate false positives, source-verified rate, and approval-to-stage latency. Compare actual pilot outcomes versus a baseline; no fabricated performance claims. Next steps: authenticated user roles, real CMS integration with idempotency keys and retry handling, source verification tools, correction/withdrawal workflows, multilingual editorial quality evaluation, secret management, backups, monitoring and integrations that respect permissions. The current system is a single-user demo with a shared access code and simulated editor role, not production authorization; it is not a deployment-ready newsroom. Assigned names are metadata, not access-controlled identities. Version 2 provides real server-side assignment and copy editing; copy corrections re-run the numeric heuristic, increment the story version and are limited to REVIEW. Analytics are measured from the stored stories and events, not fabricated business metrics. CSV exports are available for the story desk, outbox and recent audit history.

### Optional provider smoke check
For operational verification, set `GEMINI_VERIFY_UNTIL` to a short-lived Unix timestamp in the future before a deploy. Startup asynchronously sends one synthetic editorial request to Gemini, validates structured output, and logs only result status, latency and token count. An expired/missing timestamp disables the check, and provider failure never blocks app startup. No source data or generated draft is persisted. The request can consume Gemini quota.


## Field & events operations sandbox
This independent, synthetic workflow is inspired by [Farmer the Journalist](https://krishijagran.com/ftj/), [MFOI delegate registration](https://krishijagran.com/news/mfoi-2024-a-step-by-step-guide-to-get-delegatevisitor-pass/) and [Agri100](https://agri100.krishijagran.com/). It supports field reports, award nominations, delegate requests and partner inquiries, with explicitly mock inbound channels. The server persists synthetic references, blocks duplicate and stale requests, requires human review confirmation and stages an internal simulation receipt. Field reports can prefill the existing editorial intake. No real contacts, registrations, passes, awards, external messages or integrations are used. The official links are program context, not verification of the fictional records. Test duplicate and stale actions from the page and inspect Audit Trail.

The integration lab now demonstrates an authenticated mock webhook with event-ID idempotency. An identical retry returns the original record, conflicting payloads are rejected, and the event ledger is committed atomically with intake. Server-side metrics track unique events, safely replayed events, blocked actions and workflow counts. The test button operates on synthetic samples only and uses no third-party credentials.

## Persistent Neon Postgres
Render can set `DATABASE_URL` to the supplied project's pooled Postgres URL. The app keeps its existing Python HTTP API and uses psycopg 3 with transaction-scoped advisory locks and an isolated `agridesk` schema. Startup creates only app tables; optional `DATABASE_URL_UNPOOLED` is for migrations and the standard Neon pooler host is otherwise converted into the direct host. When no URL is configured, local demo/test mode uses SQLite. A configured database failure aborts startup rather than silently changing storage. Existing ephemeral SQLite records are not automatically copied to the cloud database; preserve/export any data before switching if needed. Render build command: `pip install -r requirements.txt && python -m unittest -v`. Use `npm run build` for the requested local Python/JS build checks. Never commit credentials or the local Neon project link.

### Research assistant
The sidebar includes a Google News RSS public discovery desk, with agriculture coverage, language, recency and headline/publisher filtering. Only the public topic is sent to the Google News RSS endpoint; no paid model requests, private story data, article scraping or external publication. Source links are Google News discovery links; open the original publisher and verify facts independently. “Use in intake” copies the headline and discovery URL only; replace it with the verified original article URL and provide authorized source text manually. Google News RSS is a public feed, not a contracted Google Search API, and may become unavailable. Direct Google News and Google Search links remain available even when the feed fails.
