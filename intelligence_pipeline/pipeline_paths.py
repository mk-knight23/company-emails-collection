from __future__ import annotations

import json
import os
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

BASE_DIR_ENV = "COMPANY_EMAILS_BASE_DIR"


@dataclass(frozen=True)
class PipelinePaths:
    base_dir: Path
    validated_dir: Path
    pipeline_dir: Path
    run_state_dir: Path
    company_data_path: Path
    intelligence_path: Path
    outreach_template_path: Path
    mini_audit_template_path: Path
    outreach_dir: Path
    sent_dir: Path
    audits_dir: Path


def resolve_base_dir() -> Path:
    env_base_dir = os.getenv(BASE_DIR_ENV)
    if env_base_dir:
        return Path(env_base_dir).expanduser().resolve()
    return Path(__file__).resolve().parent.parent


def get_pipeline_paths(base_dir: Path | None = None) -> PipelinePaths:
    resolved_base_dir = (base_dir or resolve_base_dir()).resolve()
    pipeline_dir = resolved_base_dir / "intelligence_pipeline"
    validated_dir = resolved_base_dir / "VALIDATED"

    return PipelinePaths(
        base_dir=resolved_base_dir,
        validated_dir=validated_dir,
        pipeline_dir=pipeline_dir,
        run_state_dir=pipeline_dir / "run_state",
        company_data_path=validated_dir / "validated_results.json",
        intelligence_path=pipeline_dir / "company_intelligence.json",
        outreach_template_path=pipeline_dir / "outreach_template.md",
        mini_audit_template_path=pipeline_dir / "mini_audit_template.md",
        outreach_dir=pipeline_dir / "outreach_drafts",
        sent_dir=pipeline_dir / "sent_drafts",
        audits_dir=pipeline_dir / "mini_audits",
    )


def ensure_pipeline_dirs(paths: PipelinePaths) -> None:
    for directory in (paths.outreach_dir, paths.sent_dir, paths.audits_dir, paths.run_state_dir):
        directory.mkdir(parents=True, exist_ok=True)


def sanitize_company_name(company_name: str) -> str:
    return "".join(character if character.isalnum() else "_" for character in company_name).strip("_").lower()


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as file:
        json.dump(payload, file, indent=2)


@contextmanager
def file_lock(lock_path: Path) -> Iterator[None]:
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    file_descriptor: int | None = None

    try:
        file_descriptor = os.open(str(lock_path), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        os.write(file_descriptor, str(os.getpid()).encode("utf-8"))
    except FileExistsError as error:
        raise RuntimeError(f"Lock is already held: {lock_path}") from error

    try:
        yield
    finally:
        if file_descriptor is not None:
            os.close(file_descriptor)
        try:
            lock_path.unlink()
        except FileNotFoundError:
            pass
