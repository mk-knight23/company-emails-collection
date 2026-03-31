# Company Emails Collection

Automated intelligence-driven outreach pipeline for generating mini audits, drafting personalized outbound emails, validating content quality, and dispatching via SMTP with operational safeguards.

## Why This Repository Exists

This project streamlines B2B outreach operations by combining:

- company intelligence normalization
- template-driven mini audits + outreach drafts
- pre-send quality and diligence gating
- SMTP dispatch with send-state tracking
- IMAP sync to prevent duplicate outreach

## Key Features

- Structured intelligence schema and normalization workflow
- Batch orchestration for outreach/audit generation
- Content diligence checks before sending
- Recipient precision ranking and email target filtering
- Run-state summaries for orchestration and dispatch
- Retry queue + telemetry for dispatch operations
- Governed full-pipeline runner (`scripts/run_pipeline.py`)

## 🖥️ Architecture Dashboard (New)

The project now includes a **Light Mode System Dashboard** (`index.html`) engineered using the `ui-ux-pro-max` architectural style. 
- **Features**: Visualizes the pipeline data ingestion phases, details fail-closed governance, and embeds actual pipeline logic in a highly responsive glassmorphism UI.
- **Usage**: Simply serve the root directory (`python3 -m http.server 8000`) and navigate to `http://localhost:8000/` to view the comprehensive B2B pipeline operations mapped out visually.

## Repository Layout

```text
company_emails_collection/
├── docs/
│   ├── WORKFLOW.md
│   └── ai_strategy_brainstorm.md
├── intelligence_pipeline/
│   ├── company_intelligence.json
│   ├── dispatch_emails.py
│   ├── harvest_intelligence.py
│   ├── intelligence_schema.py
│   ├── normalize_intelligence.py
│   ├── orchestrate_pipeline.py
│   ├── pipeline_governance.py
│   ├── pipeline_paths.py
│   ├── pipeline_quality.py
│   ├── outreach_template.md
│   ├── mini_audit_template.md
│   ├── layers/
│   ├── outreach_drafts/
│   ├── mini_audits/
│   ├── sent_drafts/
│   └── run_state/
├── scripts/
│   ├── check_imap.py
│   ├── extract_company_data.py
│   ├── run_pipeline.py
│   └── update_email.py
├── tests/
│   ├── test_gws.py
│   └── test_pipeline_governance.py
├── VALIDATED/
├── .env.example
└── .gitignore
```

## Quick Start

### 1) Prerequisites

- Python 3.11+
- SMTP/IMAP credentials for your sending mailbox

### 2) Configure Environment

Copy and fill environment variables:

```bash
cp .env.example .env
```

Required values typically include:

- `SMTP_SENDER_EMAIL`
- `SMTP_APP_PASSWORD`
- `IMAP_HOST`
- `IMAP_PORT`
- `IMAP_USERNAME`
- `IMAP_PASSWORD`

### 3) Governed Pipeline (Recommended)

Run a fail-closed pipeline with compile checks, quality gates, and evidence report:

```bash
python3 scripts/run_pipeline.py --strict-gates --batch-size 100
```

Run with live send + IMAP sync:

```bash
python3 scripts/run_pipeline.py --strict-gates --send-live --include-imap-sync --batch-size 100 --sleep-seconds 3
```

Governance report is written to:

- `intelligence_pipeline/run_state/pipeline_governance_last_run.json`

### 4) Individual Commands

Normalize intelligence records:

```bash
python3 intelligence_pipeline/normalize_intelligence.py
```

Generate next outreach batch:

```bash
python3 intelligence_pipeline/orchestrate_pipeline.py --batch-size 100
```

Dry-run dispatch (safe):

```bash
python3 intelligence_pipeline/dispatch_emails.py --sleep-seconds 0
```

Live dispatch:

```bash
python3 intelligence_pipeline/dispatch_emails.py --send --sleep-seconds 3
```

Sync sent mailbox to avoid duplicate outreach:

```bash
python3 scripts/check_imap.py --scan-limit 200
```

## Operational Notes

- `intelligence_pipeline/run_state/` stores transient telemetry and lock files.
- Dispatch may be blocked by provider send limits (`450 4.7.1`) and should be retried after quota reset.
- Keep `.env` local; it is intentionally ignored by git.

## Data and Compliance

- Treat contact/company datasets as sensitive operational data.
- Review outreach content and applicable email compliance requirements before live sends.

## Development Hygiene

Recommended local quality checks:

```bash
python3 -m py_compile intelligence_pipeline/intelligence_schema.py \
  intelligence_pipeline/harvest_intelligence.py \
  intelligence_pipeline/orchestrate_pipeline.py \
  intelligence_pipeline/dispatch_emails.py \
  intelligence_pipeline/normalize_intelligence.py \
  intelligence_pipeline/pipeline_governance.py \
  scripts/check_imap.py scripts/extract_company_data.py scripts/update_email.py \
  scripts/run_pipeline.py tests/test_gws.py tests/test_pipeline_governance.py
```

Unit tests:

```bash
python3 -m pytest -q tests/test_pipeline_governance.py
```

## License

Internal/Private use unless explicitly relicensed.
