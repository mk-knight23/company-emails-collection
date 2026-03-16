from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

try:
    from pipeline_paths import ensure_pipeline_dirs, get_pipeline_paths, utc_now_iso, write_json
except ImportError:
    from intelligence_pipeline.pipeline_paths import ensure_pipeline_dirs, get_pipeline_paths, utc_now_iso, write_json


@dataclass(frozen=True)
class CommandResult:
    exit_code: int
    duration_seconds: float
    stdout_tail: str
    stderr_tail: str


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Run the full outreach pipeline with governance gates and evidence capture"
    )
    parser.add_argument("--batch-size", type=int, default=100, help="Max company pairs to generate")
    parser.add_argument(
        "--allow-pending-intelligence",
        action="store_true",
        help="Allow orchestration for non-enriched intelligence records",
    )
    parser.add_argument("--send-live", action="store_true", help="Run live SMTP dispatch after dry-run gates pass")
    parser.add_argument(
        "--include-imap-sync",
        action="store_true",
        help="Run IMAP sent-mail sync after dispatch phases",
    )
    parser.add_argument("--scan-limit", type=int, default=200, help="IMAP scan limit if sync is enabled")
    parser.add_argument("--sleep-seconds", type=float, default=3.0, help="Delay between live sends")
    parser.add_argument("--max-retries", type=int, default=2, help="Retry attempts for transient SMTP failures")
    parser.add_argument(
        "--initial-backoff-seconds",
        type=float,
        default=45.0,
        help="Initial retry backoff for transient SMTP failures",
    )
    parser.add_argument("--skip-diligence", action="store_true", help="Bypass dispatch diligence gates")
    parser.add_argument(
        "--strict-gates",
        action="store_true",
        help="Fail-closed mode. Stop on any governance gate violation.",
    )
    parser.add_argument(
        "--report-path",
        type=str,
        default="",
        help="Optional governance report output path",
    )
    return parser.parse_args()


def run_command(command: list[str], cwd: Path, base_dir: Path) -> CommandResult:
    started = time.time()
    env = dict(os.environ)
    pythonpath = env.get("PYTHONPATH", "")
    env["PYTHONPATH"] = f"{base_dir}{os.pathsep}{pythonpath}" if pythonpath else str(base_dir)

    completed = subprocess.run(command, cwd=str(cwd), capture_output=True, text=True, env=env, check=False)

    def _tail(value: str, max_chars: int = 4000) -> str:
        if len(value) <= max_chars:
            return value
        return value[-max_chars:]

    return CommandResult(
        exit_code=completed.returncode,
        duration_seconds=round(time.time() - started, 3),
        stdout_tail=_tail(completed.stdout),
        stderr_tail=_tail(completed.stderr),
    )


def load_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    with path.open("r", encoding="utf-8") as file:
        return json.load(file)


def evaluate_normalize_gate(summary: dict[str, Any], allow_pending_intelligence: bool) -> tuple[bool, str]:
    enriched = int(summary.get("enriched_records", 0) or 0)
    if enriched > 0:
        return True, "normalize_gate_passed"

    if allow_pending_intelligence:
        return True, "normalize_gate_bypassed_allow_pending_intelligence"

    return False, "normalize_gate_failed_no_enriched_records"


def evaluate_orchestrate_gate(summary: dict[str, Any], draft_count: int) -> tuple[bool, str]:
    generated = int(summary.get("generated_pairs", 0) or 0)
    if generated > 0:
        return True, "orchestrate_gate_passed_generated_pairs"

    if draft_count > 0:
        return True, "orchestrate_gate_passed_existing_queue_available"

    return False, "orchestrate_gate_failed_no_generated_pairs_and_no_queue"


def evaluate_dispatch_dry_gate(summary: dict[str, Any], skip_diligence: bool) -> tuple[bool, str]:
    if skip_diligence:
        return True, "dispatch_dry_gate_bypassed_skip_diligence"

    skipped_diligence = int(summary.get("skipped_diligence", 0) or 0)
    if skipped_diligence == 0:
        return True, "dispatch_dry_gate_passed"

    return False, f"dispatch_dry_gate_failed_skipped_diligence_{skipped_diligence}"


def collect_python_files(base_dir: Path) -> list[str]:
    tracked_dirs = [
        base_dir / "intelligence_pipeline",
        base_dir / "scripts",
        base_dir / "tests",
    ]
    files: list[str] = []
    for directory in tracked_dirs:
        if not directory.exists():
            continue
        for path in sorted(directory.rglob("*.py")):
            files.append(str(path))
    return files


def append_phase(
    phases: list[dict[str, Any]],
    name: str,
    command: list[str],
    summary_path: Path | None,
    result: CommandResult,
) -> None:
    phase_entry: dict[str, Any] = {
        "name": name,
        "command": command,
        "exit_code": result.exit_code,
        "duration_seconds": result.duration_seconds,
        "status": "success" if result.exit_code == 0 else "failed",
        "stdout_tail": result.stdout_tail,
        "stderr_tail": result.stderr_tail,
    }
    if summary_path is not None:
        phase_entry["summary_path"] = str(summary_path)
        phase_entry["summary"] = load_json(summary_path)
    phases.append(phase_entry)


def main() -> None:
    args = parse_args()
    paths = get_pipeline_paths()
    ensure_pipeline_dirs(paths)

    run_started = time.time()
    report_path = (
        Path(args.report_path).expanduser().resolve()
        if args.report_path
        else paths.run_state_dir / "pipeline_governance_last_run.json"
    )

    report: dict[str, Any] = {
        "run_id": f"pipeline-governance-{int(run_started)}",
        "started_at": utc_now_iso(),
        "completed_at": None,
        "duration_seconds": 0,
        "status": "failed",
        "strict_gates": bool(args.strict_gates),
        "send_live": bool(args.send_live),
        "include_imap_sync": bool(args.include_imap_sync),
        "phases": [],
        "gates": [],
        "errors": [],
        "next_actions": [],
    }

    base_dir = paths.base_dir

    py_files = collect_python_files(base_dir)
    compile_result = run_command([sys.executable, "-m", "py_compile", *py_files], base_dir, base_dir)
    append_phase(report["phases"], "compile", [sys.executable, "-m", "py_compile", *py_files], None, compile_result)
    if compile_result.exit_code != 0:
        report["errors"].append("compile_phase_failed")
        report["next_actions"].append("Fix syntax/import errors and re-run pipeline governance.")
        report["completed_at"] = utc_now_iso()
        report["duration_seconds"] = round(time.time() - run_started, 3)
        write_json(report_path, report)
        print(f"Governance report written: {report_path}")
        return

    normalize_summary_path = paths.run_state_dir / "normalize_last_run.json"
    normalize_cmd = [
        sys.executable,
        str(paths.pipeline_dir / "normalize_intelligence.py"),
        "--summary-path",
        str(normalize_summary_path),
    ]
    normalize_result = run_command(normalize_cmd, base_dir, base_dir)
    append_phase(report["phases"], "normalize", normalize_cmd, normalize_summary_path, normalize_result)
    if normalize_result.exit_code != 0:
        report["errors"].append("normalize_phase_failed")

    normalize_gate_ok, normalize_gate_message = evaluate_normalize_gate(
        load_json(normalize_summary_path), args.allow_pending_intelligence
    )
    report["gates"].append({"name": "normalize", "passed": normalize_gate_ok, "message": normalize_gate_message})

    if args.strict_gates and (normalize_result.exit_code != 0 or not normalize_gate_ok):
        report["errors"].append("strict_gate_stop_after_normalize")
        report["next_actions"].append("Increase enrichment quality before orchestration.")
        report["completed_at"] = utc_now_iso()
        report["duration_seconds"] = round(time.time() - run_started, 3)
        write_json(report_path, report)
        print(f"Governance report written: {report_path}")
        return

    orchestrate_summary_path = paths.run_state_dir / "orchestrate_last_run.json"
    orchestrate_cmd = [
        sys.executable,
        str(paths.pipeline_dir / "orchestrate_pipeline.py"),
        "--batch-size",
        str(args.batch_size),
        "--summary-path",
        str(orchestrate_summary_path),
    ]
    if args.allow_pending_intelligence:
        orchestrate_cmd.append("--allow-pending-intelligence")

    orchestrate_result = run_command(orchestrate_cmd, base_dir, base_dir)
    append_phase(report["phases"], "orchestrate", orchestrate_cmd, orchestrate_summary_path, orchestrate_result)
    if orchestrate_result.exit_code != 0:
        report["errors"].append("orchestrate_phase_failed")

    draft_count = len(list(paths.outreach_dir.glob("*_outreach.md")))
    orchestrate_gate_ok, orchestrate_gate_message = evaluate_orchestrate_gate(
        load_json(orchestrate_summary_path),
        draft_count,
    )
    report["gates"].append(
        {"name": "orchestrate", "passed": orchestrate_gate_ok, "message": orchestrate_gate_message}
    )

    if args.strict_gates and (orchestrate_result.exit_code != 0 or not orchestrate_gate_ok):
        report["errors"].append("strict_gate_stop_after_orchestrate")
        report["next_actions"].append("No sendable queue. Generate or enrich records before dispatch.")
        report["completed_at"] = utc_now_iso()
        report["duration_seconds"] = round(time.time() - run_started, 3)
        write_json(report_path, report)
        print(f"Governance report written: {report_path}")
        return

    dispatch_dry_summary_path = paths.run_state_dir / "dispatch_dry_run_last_run.json"
    dispatch_dry_cmd = [
        sys.executable,
        str(paths.pipeline_dir / "dispatch_emails.py"),
        "--sleep-seconds",
        "0",
        "--summary-path",
        str(dispatch_dry_summary_path),
    ]
    if args.skip_diligence:
        dispatch_dry_cmd.append("--skip-diligence")

    dispatch_dry_result = run_command(dispatch_dry_cmd, base_dir, base_dir)
    append_phase(
        report["phases"],
        "dispatch_dry_run",
        dispatch_dry_cmd,
        dispatch_dry_summary_path,
        dispatch_dry_result,
    )
    if dispatch_dry_result.exit_code != 0:
        report["errors"].append("dispatch_dry_run_phase_failed")

    dispatch_gate_ok, dispatch_gate_message = evaluate_dispatch_dry_gate(
        load_json(dispatch_dry_summary_path),
        skip_diligence=args.skip_diligence,
    )
    report["gates"].append(
        {"name": "dispatch_dry_run", "passed": dispatch_gate_ok, "message": dispatch_gate_message}
    )

    if args.strict_gates and (dispatch_dry_result.exit_code != 0 or not dispatch_gate_ok):
        report["errors"].append("strict_gate_stop_after_dispatch_dry_run")
        report["next_actions"].append("Fix unresolved template/diligence issues before live dispatch.")
        report["completed_at"] = utc_now_iso()
        report["duration_seconds"] = round(time.time() - run_started, 3)
        write_json(report_path, report)
        print(f"Governance report written: {report_path}")
        return

    if args.send_live:
        smtp_user = os.getenv("SMTP_SENDER_EMAIL", "").strip()
        smtp_password = os.getenv("SMTP_APP_PASSWORD", "").strip()
        if not smtp_user or not smtp_password:
            report["errors"].append("missing_smtp_credentials_for_live_send")
            if args.strict_gates:
                report["errors"].append("strict_gate_stop_before_live_dispatch")
                report["next_actions"].append("Set SMTP_SENDER_EMAIL and SMTP_APP_PASSWORD before live dispatch.")
                report["completed_at"] = utc_now_iso()
                report["duration_seconds"] = round(time.time() - run_started, 3)
                write_json(report_path, report)
                print(f"Governance report written: {report_path}")
                return

        dispatch_live_summary_path = paths.run_state_dir / "dispatch_live_last_run.json"
        dispatch_live_cmd = [
            sys.executable,
            str(paths.pipeline_dir / "dispatch_emails.py"),
            "--send",
            "--sleep-seconds",
            str(args.sleep_seconds),
            "--max-retries",
            str(args.max_retries),
            "--initial-backoff-seconds",
            str(args.initial_backoff_seconds),
            "--summary-path",
            str(dispatch_live_summary_path),
        ]
        if args.skip_diligence:
            dispatch_live_cmd.append("--skip-diligence")

        dispatch_live_result = run_command(dispatch_live_cmd, base_dir, base_dir)
        append_phase(
            report["phases"],
            "dispatch_live",
            dispatch_live_cmd,
            dispatch_live_summary_path,
            dispatch_live_result,
        )
        if dispatch_live_result.exit_code != 0:
            report["errors"].append("dispatch_live_phase_failed")

    if args.include_imap_sync:
        imap_summary_path = paths.run_state_dir / "check_imap_last_run.json"
        imap_cmd = [
            sys.executable,
            str(paths.base_dir / "scripts" / "check_imap.py"),
            "--scan-limit",
            str(args.scan_limit),
            "--summary-path",
            str(imap_summary_path),
        ]
        imap_result = run_command(imap_cmd, base_dir, base_dir)
        append_phase(report["phases"], "imap_sync", imap_cmd, imap_summary_path, imap_result)
        if imap_result.exit_code != 0:
            report["errors"].append("imap_sync_phase_failed")

    report["completed_at"] = utc_now_iso()
    report["duration_seconds"] = round(time.time() - run_started, 3)

    report["status"] = "success" if not report["errors"] else "partial_success"

    if report["status"] == "success":
        report["next_actions"].append("Review run_state summaries and proceed with next batch.")
    else:
        report["next_actions"].append("Inspect phase errors and rerun only failed phases if needed.")

    write_json(report_path, report)
    print(f"Governance report written: {report_path}")


if __name__ == "__main__":
    main()
