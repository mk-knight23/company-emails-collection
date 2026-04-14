from __future__ import annotations
import argparse
import json
import logging
import os
import re
import shutil
import smtplib
import time
import random
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from pathlib import Path

from dotenv import load_dotenv

try:
    from pipeline_paths import ensure_pipeline_dirs, file_lock, get_pipeline_paths, utc_now_iso, write_json
    from pipeline_quality import rank_target_emails, run_draft_diligence
except ImportError:
    from intelligence_pipeline.pipeline_paths import (
        ensure_pipeline_dirs,
        file_lock,
        get_pipeline_paths,
        utc_now_iso,
        write_json,
    )
    from intelligence_pipeline.pipeline_quality import rank_target_emails, run_draft_diligence


logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s")

TRANSIENT_SMTP_CODES = {421, 450, 451, 452, 454}


# Defaults to Zoho Mail Workspace; override via env for any other provider
_DEFAULT_SMTP_HOST = "smtp.zoho.com"
_DEFAULT_SMTP_PORT = 465


def load_credentials() -> tuple[str | None, str | None, str, int, bool]:
    load_dotenv()
    smtp_user = os.getenv("SMTP_SENDER_EMAIL")
    smtp_password = os.getenv("SMTP_APP_PASSWORD")
    smtp_host = os.getenv("SMTP_HOST", _DEFAULT_SMTP_HOST)
    smtp_port = int(os.getenv("SMTP_PORT", str(_DEFAULT_SMTP_PORT)))
    smtp_starttls = os.getenv("SMTP_STARTTLS", "false").lower() == "true"
    return smtp_user, smtp_password, smtp_host, smtp_port, smtp_starttls


def parse_draft(filepath: Path) -> tuple[list[str] | None, str | None, str | None, str | None]:
    content = filepath.read_text(encoding="utf-8")

    target_emails_match = re.search(r"\*\*Target Emails\*\*: `(.*?)`", content)
    subject_match = re.search(r"\*\*Subject\*\*: (.*)", content)

    if not target_emails_match or not subject_match:
        logging.error("Failed to parse metadata from %s", filepath)
        return None, None, None, None

    emails_text = target_emails_match.group(1).strip()
    all_emails = [
        email.strip()
        for email in emails_text.split(",")
        if email.strip() and "pending_discovery" not in email.strip()
    ]

    ranked_targets = rank_target_emails(all_emails, limit=3)
    target_emails = [ranked_targets[0]] if ranked_targets else []

    subject = subject_match.group(1).strip()
    
    # Support multiple subjects separated by | or newlines in the match
    if "|" in subject:
        subjects = [s.strip() for s in subject.split("|") if s.strip()]
        subject = random.choice(subjects)
    elif "\n" in subject:
        # This handles cases where the regex might capture multiple lines 
        # (though the current regex is single-line)
        subjects = [s.strip() for s in subject.splitlines() if s.strip()]
        subject = random.choice(subjects)

    body_start_index: int | None = None
    lines = content.splitlines()
    for i, line in enumerate(lines):
        stripped = line.strip()
        # Find the first line that looks like a greeting or the start of the letter
        if stripped.lower().startswith(("hello ", "hi ", "dear ")):
            body_start_index = content.find(line)
            break

    if body_start_index is None:
        # Fallback to the old logic if no greeting is found, 
        # but try to skip common markdown headers
        for line in lines:
            stripped = line.strip()
            if not stripped or stripped.startswith(("#", "**Target Emails**:", "**Subject**:")):
                continue
            body_start_index = content.find(line)
            break

    if body_start_index is None:
        logging.error("Failed to locate body content in %s", filepath)
        return None, None, None, None

    raw_markdown_body = content[body_start_index:]

    return target_emails, subject, raw_markdown_body, content


def markdown_to_html(markdown_body: str) -> str:
    # If it looks like rich HTML, keep as is but wrap in container if needed
    stripped_body = markdown_body.lstrip().lower()
    if stripped_body.startswith(("<html", "<!doctype")):
        return markdown_body
    
    # If it's a partially-formatted HTML block from our new template
    if stripped_body.startswith("<div"):
        return f"""<html>
<head>
<style>
  body {{ 
    font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Helvetica, Arial, sans-serif; 
    line-height: 1.6; 
    color: #1a1a1a; 
    background: #e0f2fe;
    background: linear-gradient(135deg, #e0f2fe 0%, #f8fafc 100%);
    margin: 0;
    padding: 40px 20px;
    min-height: 100vh;
  }}
  .container {{ 
    max-width: 600px; 
    margin: 0 auto; 
    padding: 30px; 
    background: rgba(255, 255, 255, 0.85);
    backdrop-filter: blur(12px);
    -webkit-backdrop-filter: blur(12px);
    border: 1px solid rgba(255, 255, 255, 0.4);
    border-radius: 24px;
    box-shadow: 0 10px 25px -5px rgba(0, 0, 0, 0.05), 0 8px 10px -6px rgba(0, 0, 0, 0.05);
  }}
  .solution-card {{ 
    border: 1px solid rgba(255, 255, 255, 0.5); 
    border-radius: 16px; 
    padding: 20px; 
    margin-bottom: 20px; 
    background: rgba(255, 255, 255, 0.6);
    box-shadow: inset 0 0 0 1px rgba(255, 255, 255, 0.4);
    border-left: 5px solid #0ea5e9; 
  }}
  .footer {{ 
    font-size: 13px; 
    color: #475569; 
    border-top: 1px solid rgba(0, 0, 0, 0.05); 
    padding-top: 25px; 
    margin-top: 40px; 
  }}
  a {{ color: #0284c7; text-decoration: none; font-weight: 500; }}
  h2 {{ 
    color: #0c4a6e; 
    font-size: 22px;
    margin-top: 30px;
    margin-bottom: 20px;
    font-weight: 700;
  }}
  b {{ color: #0369a1; }}
</style>
</head>
<body>
<div class="container">
{markdown_body}
</div>
</body>
</html>"""

    # Transform standard Markdown to premium HTML
    body = markdown_body
    
    # 1. Handle Solution Cards (1. **Header** \n Description)
    def wrap_solution(match):
        num = match.group(1)
        title = match.group(2)
        desc = match.group(3).strip()
        color = "#0366d6" if num != "3" else "#28a745"
        return f'<div class="solution-card" style="border-left-color: {color};"><b>{num}. {title}</b><br>{desc}</div>\n'

    # Match "1. **Title**\n   Description" blocks
    body = re.sub(r"(\d+)\.\s*\*\*(.*?)\*\*\n\s*(.*?)(?=\n\d+\.|\n##|\nBest regards|$)", wrap_solution, body, flags=re.DOTALL)

    # 2. Handle Signature / Footer
    if "Best regards," in body:
        parts = body.split("Best regards,", 1)
        main_content = parts[0]
        sig_content = parts[1].strip()
        
        # Format signature lines
        sig_lines = sig_content
        # Linkify signature links (avoiding capturing <br>)
        sig_lines = re.sub(r"(https?://[^\s<]+)", r'<a href="\1">\1</a>', sig_lines)
        sig_lines = re.sub(r"Email: ([^\s<]+)", r'Email: <a href="mailto:\1">\1</a>', sig_lines)
        sig_lines = sig_lines.replace("\n", "<br>")
        
        body = f"{main_content}<br>Best regards,<br><br><b>Kazi Musharraf</b><br>AI Infrastructure Architect<div class=\"footer\">{sig_lines}</div>"

    # Standard Markdown fixes
    html_body = body.replace("\n", "<br>")
    html_body = re.sub(r"\*\*([^*]+)\*\*", r"<b>\1</b>", html_body)
    html_body = re.sub(r"(?:^|<br>)##\s+(.*?)(?=<br>|$)", r"<h2>\1</h2>", html_body)
    
    # Return full container
    return f"""<html>
<head>
<style>
  body {{ 
    font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Helvetica, Arial, sans-serif; 
    line-height: 1.6; 
    color: #1a1a1a; 
    background: #e0f2fe;
    background: linear-gradient(135deg, #e0f2fe 0%, #f8fafc 100%);
    margin: 0;
    padding: 40px 20px;
    min-height: 100vh;
  }}
  .container {{ 
    max-width: 600px; 
    margin: 0 auto; 
    padding: 30px; 
    background: rgba(255, 255, 255, 0.85);
    backdrop-filter: blur(12px);
    -webkit-backdrop-filter: blur(12px);
    border: 1px solid rgba(255, 255, 255, 0.4);
    border-radius: 24px;
    box-shadow: 0 10px 25px -5px rgba(0, 0, 0, 0.05), 0 8px 10px -6px rgba(0, 0, 0, 0.05);
  }}
  .solution-card {{ 
    border: 1px solid rgba(255, 255, 255, 0.5); 
    border-radius: 16px; 
    padding: 20px; 
    margin-bottom: 20px; 
    background: rgba(255, 255, 255, 0.6);
    box-shadow: inset 0 0 0 1px rgba(255, 255, 255, 0.4);
    border-left: 5px solid #0ea5e9; 
  }}
  .footer {{ 
    font-size: 13px; 
    color: #475569; 
    border-top: 1px solid rgba(0, 0, 0, 0.05); 
    padding-top: 25px; 
    margin-top: 40px; 
  }}
  a {{ color: #0284c7; text-decoration: none; font-weight: 500; }}
  h2 {{ 
    color: #0c4a6e; 
    font-size: 22px;
    margin-top: 30px;
    margin-bottom: 20px;
    font-weight: 700;
  }}
  b {{ color: #0369a1; }}
</style>
</head>
<body>
<div class="container">
{html_body}
</div>
</body>
</html>"""


def classify_smtp_failure(error: Exception) -> str:
    if isinstance(error, smtplib.SMTPResponseException):
        code = int(getattr(error, "smtp_code", 0) or 0)
        if code in TRANSIENT_SMTP_CODES:
            return f"smtp_transient_{code}"
        return f"smtp_permanent_{code}"

    message = str(error).lower()
    if "rate" in message or "throttle" in message or "temporar" in message:
        return "smtp_transient_unknown"
    return "smtp_error"


def dispatch_email_smtp(
    smtp_user: str,
    smtp_password: str,
    to_emails: list[str],
    subject: str,
    markdown_body: str,
    filepath: Path,
    sent_dir: Path,
    dry_run: bool = True,
    smtp_host: str = _DEFAULT_SMTP_HOST,
    smtp_port: int = _DEFAULT_SMTP_PORT,
    smtp_starttls: bool = False,
) -> tuple[bool, str]:
    if not to_emails:
        return False, "no_valid_targets"

    html_body = markdown_to_html(markdown_body)

    message = MIMEMultipart("alternative")
    message["Subject"] = subject
    message["From"] = smtp_user
    message["To"] = ", ".join(to_emails)
    message.attach(MIMEText(markdown_body, "plain"))
    message.attach(MIMEText(html_body, "html"))

    if dry_run:
        logging.info("--- DRY RUN DISPATCH (SMTP) ---")
        logging.info("To: %s", message["To"])
        logging.info("Subject: %s", message["Subject"])
        logging.info("Body Preview: %s...", html_body[:200])
        logging.info("--- END DRY RUN ---")
        return True, "dry_run"

    try:
        logging.info("Connecting to SMTP server (%s:%s) to send to %s", smtp_host, smtp_port, message["To"])
        if smtp_starttls:
            ctx = __import__("ssl").create_default_context()
            server_ctx = smtplib.SMTP(smtp_host, smtp_port)
            server_ctx.ehlo()
            server_ctx.starttls(context=ctx)
            server_ctx.ehlo()
            server_ctx.login(smtp_user, smtp_password)
            server_ctx.sendmail(smtp_user, to_emails, message.as_string())
            server_ctx.quit()
        else:
            with smtplib.SMTP_SSL(smtp_host, smtp_port) as server:
                server.login(smtp_user, smtp_password)
                server.sendmail(smtp_user, to_emails, message.as_string())

        shutil.move(str(filepath), str(sent_dir / filepath.name))
        logging.info("Email dispatched and archived: %s", filepath.name)
        return True, "sent"
    except Exception as error:  # noqa: BLE001
        status = classify_smtp_failure(error)
        logging.error("SMTP dispatch failed for %s: %s", to_emails[0], error)
        return False, status


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Dispatch outreach drafts via SMTP")
    parser.add_argument("--send", action="store_true", help="Execute real SMTP dispatch")
    parser.add_argument(
        "--sleep-seconds",
        type=float,
        default=20.0,
        help="Delay between draft sends",
    )
    parser.add_argument(
        "--max-retries",
        type=int,
        default=2,
        help="Maximum retries for transient SMTP failures",
    )
    parser.add_argument(
        "--initial-backoff-seconds",
        type=float,
        default=25.0,
        help="Initial backoff for transient SMTP retries",
    )
    parser.add_argument(
        "--only-retry-queue",
        action="store_true",
        help="Process only drafts currently in the retry queue",
    )
    parser.add_argument(
        "--max-drafts",
        type=int,
        default=0,
        help="Optional limit on number of drafts to process this run",
    )
    parser.add_argument(
        "--skip-diligence",
        action="store_true",
        help="Bypass content diligence checks before sending",
    )
    parser.add_argument(
        "--summary-path",
        type=str,
        default="",
        help="Optional path for run summary JSON",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    paths = get_pipeline_paths()
    ensure_pipeline_dirs(paths)

    started_at = utc_now_iso()
    started_time = time.time()
    lock_path = paths.run_state_dir / "dispatch.lock"
    retry_queue_path = paths.run_state_dir / "dispatch_retry_queue.json"
    diligence_log_path = paths.run_state_dir / "dispatch_diligence_log.json"

    summary_path = (
        Path(args.summary_path).expanduser().resolve()
        if args.summary_path
        else paths.run_state_dir / "dispatch_last_run.json"
    )

    summary = {
        "started_at": started_at,
        "completed_at": None,
        "duration_seconds": 0,
        "status": "failed",
        "mode": "live" if args.send else "dry_run",
        "processed": 0,
        "sent_or_simulated": 0,
        "retried": 0,
        "queued_for_retry": 0,
        "skipped_parse_failure": 0,
        "skipped_no_target": 0,
        "skipped_diligence": 0,
        "failed_dispatch": 0,
        "errors": [],
    }

    smtp_user, smtp_password, smtp_host, smtp_port, smtp_starttls = load_credentials()

    logging.info("SMTP provider: %s:%s (starttls=%s)", smtp_host, smtp_port, smtp_starttls)

    if args.send and (not smtp_user or not smtp_password):
        logging.error("Live dispatch requested but SMTP credentials are missing in environment")
        summary["errors"].append("missing_smtp_credentials")
        summary["completed_at"] = utc_now_iso()
        summary["duration_seconds"] = round(time.time() - started_time, 3)
        write_json(summary_path, summary)
        return

    smtp_user = smtp_user or "dry-run@example.com"
    smtp_password = smtp_password or ""

    retry_queue: dict[str, dict] = {}
    if retry_queue_path.exists():
        try:
            with retry_queue_path.open("r", encoding="utf-8") as file:
                retry_queue = json.load(file)
        except Exception:  # noqa: BLE001
            retry_queue = {}

    diligence_log: dict[str, dict] = {}
    if diligence_log_path.exists():
        try:
            with diligence_log_path.open("r", encoding="utf-8") as file:
                diligence_log = json.load(file)
        except Exception:  # noqa: BLE001
            diligence_log = {}

    try:
        with file_lock(lock_path):
            if not paths.outreach_dir.exists():
                raise FileNotFoundError(f"Drafts directory not found: {paths.outreach_dir}")

            draft_files = sorted(paths.outreach_dir.glob("*_outreach.md"))
            if args.only_retry_queue:
                queued_names = set(retry_queue.keys())
                draft_files = [draft for draft in draft_files if draft.name in queued_names]

            if args.max_drafts > 0:
                draft_files = draft_files[: args.max_drafts]

            for draft_path in draft_files:
                summary["processed"] += 1
                logging.info("Processing payload: %s", draft_path.name)

                to_emails, subject, body, raw_content = parse_draft(draft_path)
                if to_emails is None or subject is None or body is None or raw_content is None:
                    summary["skipped_parse_failure"] += 1
                    continue

                if not to_emails:
                    logging.warning("No allowed target emails for %s", draft_path.name)
                    summary["skipped_no_target"] += 1
                    continue

                diligence = run_draft_diligence(subject, body, raw_content)
                diligence_log[draft_path.name] = {
                    "checked_at": utc_now_iso(),
                    "issues": diligence.issues,
                    "warnings": diligence.warnings,
                    "target": to_emails[0],
                }

                if diligence.issues and not args.skip_diligence:
                    summary["skipped_diligence"] += 1
                    summary["errors"].append(f"{draft_path.name}:diligence_failed")
                    logging.warning("Diligence blocked send for %s: %s", draft_path.name, ",".join(diligence.issues))
                    continue

                attempts = 0
                backoff = max(1.0, args.initial_backoff_seconds)
                sent = False
                final_status = "smtp_error"

                while attempts <= max(0, args.max_retries):
                    ok, status = dispatch_email_smtp(
                        smtp_user,
                        smtp_password,
                        to_emails,
                        subject,
                        body,
                        draft_path,
                        paths.sent_dir,
                        dry_run=not args.send,
                        smtp_host=smtp_host,
                        smtp_port=smtp_port,
                        smtp_starttls=smtp_starttls,
                    )

                    if ok:
                        summary["sent_or_simulated"] += 1
                        sent = True
                        final_status = status
                        retry_queue.pop(draft_path.name, None)
                        break

                    final_status = status
                    if not status.startswith("smtp_transient"):
                        break

                    attempts += 1
                    if attempts > args.max_retries:
                        break

                    summary["retried"] += 1
                    logging.warning(
                        "Transient SMTP failure for %s. Retrying in %.1f seconds (attempt %s/%s).",
                        draft_path.name,
                        backoff,
                        attempts,
                        args.max_retries,
                    )
                    time.sleep(backoff)
                    backoff = min(backoff * 2, 300.0)

                if not sent:
                    summary["failed_dispatch"] += 1
                    summary["errors"].append(f"{draft_path.name}:{final_status}")

                    if final_status.startswith("smtp_transient"):
                        retry_entry = retry_queue.get(draft_path.name, {})
                        retry_entry["attempts"] = int(retry_entry.get("attempts", 0)) + attempts + 1
                        retry_entry["last_status"] = final_status
                        retry_entry["last_attempt_at"] = utc_now_iso()
                        retry_entry["next_retry_after_seconds"] = min(backoff, 300.0)
                        retry_queue[draft_path.name] = retry_entry
                        summary["queued_for_retry"] += 1

                if args.sleep_seconds > 0:
                    logging.info("Sleeping %.1f seconds to respect send limits", args.sleep_seconds)
                    time.sleep(args.sleep_seconds)

            summary["status"] = "success"
    except Exception as error:  # noqa: BLE001
        logging.error("Dispatch pipeline failed: %s", error)
        summary["errors"].append(str(error))
    finally:
        summary["completed_at"] = utc_now_iso()
        summary["duration_seconds"] = round(time.time() - started_time, 3)
        write_json(retry_queue_path, retry_queue)
        write_json(diligence_log_path, diligence_log)
        write_json(summary_path, summary)


if __name__ == "__main__":
    main()
