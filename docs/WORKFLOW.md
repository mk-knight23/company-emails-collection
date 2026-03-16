# Workflow Guide

## Standard Execution Flow

1. Refresh or import source company data.
2. Normalize records into schema.
3. Generate outreach + mini audit batch.
4. Run dry-run dispatch and review quality.
5. Run live dispatch in controlled rate windows.
6. Sync IMAP sent mailbox to archive sent drafts.

## Recommended Command Sequence

```bash
python3 intelligence_pipeline/normalize_intelligence.py
python3 intelligence_pipeline/orchestrate_pipeline.py --batch-size 100
python3 intelligence_pipeline/dispatch_emails.py --sleep-seconds 0
python3 intelligence_pipeline/dispatch_emails.py --send --sleep-seconds 3
python3 scripts/check_imap.py --scan-limit 200
```

## Troubleshooting

### SMTP 450 4.7.1 policy rejection

Cause:
- sender-side provider limits reached

Actions:
- pause sending until quota reset
- reduce send rate (`--sleep-seconds`)
- split dispatch into smaller windows

### No new pairs generated in orchestration

Cause:
- no eligible records for next batch according to current pipeline state

Actions:
- inspect `intelligence_pipeline/company_intelligence.json`
- review `intelligence_pipeline/run_state/orchestrate_last_run.json`
- verify enrichment quality and status flags

## Safety Checks Before Live Send

- Dry run shows `skipped_diligence = 0`
- No unresolved template tokens remain in queued drafts
- SMTP credentials loaded from `.env`
- Sending window aligned with provider quota limits
