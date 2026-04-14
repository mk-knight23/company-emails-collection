from __future__ import annotations
import argparse
import imaplib
import json
import os
import re
import shutil
import time
from pathlib import Path
import sys

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from dotenv import load_dotenv

try:
    from intelligence_pipeline.pipeline_paths import ensure_pipeline_dirs, file_lock, get_pipeline_paths, utc_now_iso, write_json
    from intelligence_pipeline.pipeline_quality import rank_target_emails
except ImportError:
    from pipeline_paths import ensure_pipeline_dirs, file_lock, get_pipeline_paths, utc_now_iso, write_json
    from pipeline_quality import rank_target_emails


EMAIL_PATTERN = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Sync sent mailbox recipients with local outreach drafts")
    parser.add_argument(
        "--scan-limit",
        type=int,
        default=100,
        help="How many recent sent messages to inspect",
    )
    parser.add_argument(
        "--summary-path",
        type=str,
        default="",
        help="Optional path for run summary JSON",
    )
    return parser.parse_args()


def load_imap_config() -> tuple[str, int, str | None, str | None]:
    load_dotenv()
    imap_host = os.getenv("IMAP_HOST", "imap.zoho.com")
    imap_port = int(os.getenv("IMAP_PORT", "993"))
    imap_user = os.getenv("IMAP_USERNAME") or os.getenv("SMTP_SENDER_EMAIL")
    imap_password = os.getenv("IMAP_PASSWORD") or os.getenv("SMTP_APP_PASSWORD")
    return imap_host, imap_port, imap_user, imap_password


def collect_sent_recipient_emails(mail: imaplib.IMAP4_SSL, scan_limit: int) -> set[str]:
    selected = False
    for folder_name in ('"Sent"', '"Sent Messages"', '"Sent Items"'):
        status, _ = mail.select(folder_name)
        if status == "OK":
            selected = True
            break

    if not selected:
        return set()

    status, search_data = mail.search(None, "ALL")
    if status != "OK" or not search_data:
        return set()

    message_ids = search_data[0].split()
    recent_ids = message_ids[-scan_limit:] if scan_limit > 0 else message_ids

    sent_recipients: set[str] = set()

    for message_id in recent_ids:
        status, fetch_data = mail.fetch(message_id, "(BODY[HEADER.FIELDS (TO)])")
        if status != "OK" or not fetch_data or not fetch_data[0]:
            continue

        try:
            raw_to = fetch_data[0][1].decode("utf-8", errors="ignore")
        except Exception:
            continue

        for email_address in EMAIL_PATTERN.findall(raw_to):
            sent_recipients.add(email_address.lower())

    return sent_recipients


def extract_target_emails(draft_path: Path) -> list[str]:
    content = draft_path.read_text(encoding="utf-8")
    for line in content.splitlines():
        if "**Target Emails**:" not in line:
            continue

        parts = line.split("`")
        if len(parts) < 2:
            return []

        raw = [email.strip().lower() for email in parts[1].split(",") if email.strip()]
        return rank_target_emails(raw, limit=3)

    return []


def main() -> None:
    args = parse_args()
    paths = get_pipeline_paths()
    ensure_pipeline_dirs(paths)

    started_at = utc_now_iso()
    started_time = time.time()
    lock_path = paths.run_state_dir / "check_imap.lock"
    summary_path = Path(args.summary_path).expanduser().resolve() if args.summary_path else paths.run_state_dir / "check_imap_last_run.json"
    retry_queue_path = paths.run_state_dir / "dispatch_retry_queue.json"

    summary = {
        "started_at": started_at,
        "completed_at": None,
        "duration_seconds": 0,
        "status": "failed",
        "scan_limit": args.scan_limit,
        "discovered_sent_recipients": 0,
        "moved": 0,
        "removed_from_retry_queue": 0,
        "errors": [],
    }

    retry_queue: dict[str, dict] = {}
    if retry_queue_path.exists():
        try:
            with retry_queue_path.open("r", encoding="utf-8") as file:
                retry_queue = json.load(file)
        except Exception:
            retry_queue = {}

    try:
        with file_lock(lock_path):
            imap_host, imap_port, imap_user, imap_password = load_imap_config()
            if not imap_user or not imap_password:
                raise RuntimeError("IMAP credentials are missing. Set IMAP_USERNAME/IMAP_PASSWORD or SMTP credentials.")

            print("Connecting to Zoho IMAP...")
            with imaplib.IMAP4_SSL(imap_host, imap_port) as mail:
                mail.login(imap_user, imap_password)
                sent_recipients = collect_sent_recipient_emails(mail, args.scan_limit)

            print(f"Discovered {len(sent_recipients)} unique sent email addresses in the mailbox.")
            summary["discovered_sent_recipients"] = len(sent_recipients)

            moved = 0
            removed_retry = 0
            for draft_path in sorted(paths.outreach_dir.glob("*_outreach.md")):
                ranked_targets = extract_target_emails(draft_path)
                if not ranked_targets:
                    continue

                if any(target in sent_recipients for target in ranked_targets):
                    destination_path = paths.sent_dir / draft_path.name
                    shutil.move(str(draft_path), str(destination_path))
                    moved += 1
                    print(f"Safely archived targeted draft for {ranked_targets[0]} ({draft_path.name})")

                    if draft_path.name in retry_queue:
                        retry_queue.pop(draft_path.name, None)
                        removed_retry += 1

            summary["moved"] = moved
            summary["removed_from_retry_queue"] = removed_retry
            summary["status"] = "success"
            print(f"Successfully synced {moved} previously sent drafts to prevent duplicates.")
    except Exception as error:
        print(f"IMAP sync error: {error}")
        summary["errors"].append(str(error))
    finally:
        summary["completed_at"] = utc_now_iso()
        summary["duration_seconds"] = round(time.time() - started_time, 3)
        write_json(retry_queue_path, retry_queue)
        write_json(summary_path, summary)


if __name__ == "__main__":
    main()
