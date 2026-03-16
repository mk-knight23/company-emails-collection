from __future__ import annotations

import re
from dataclasses import dataclass

BLOCKED_LOCAL_PART_PREFIXES = {
    "noreply",
    "no-reply",
    "do-not-reply",
    "donotreply",
    "mailer-daemon",
    "postmaster",
}

BLOCKED_LOCAL_PART_EXACT = {
    "address.sales",
    "address.support",
    "passwordreset",
    "password_reset",
    "email_reset",
}

BLOCKED_DOMAINS = {"leadiq.com"}

ROLE_BASE_LOCAL_PARTS = {
    "info",
    "hr",
    "careers",
    "support",
    "privacy",
    "investor",
    "media",
    "contact",
    "sales",
    "press",
    "admin",
    "help",
    "webmaster",
    "compliance",
    "legal",
}

UNRESOLVED_TEMPLATE_TOKENS = [
    "[Company]",
    "[TargetName]",
    "[Target Emails]",
    "[Specific Domain]",
    "[Industry]",
    "[Workflow Context]",
    "[Tool/Stack]",
    "[Software/Process]",
    "[The Missing Gap]",
    "[Solution 1]",
    "[Solution 2]",
    "[Visual Storytelling Hook]",
    "[Date]",
    "[Detailed description showing exactly how it fixes the gap securely and cheaply]",
    "[Detailed description showing real-time automation or workflow improvement]",
]

SUSPICIOUS_CONTENT_MARKERS = [
    "pending llm analysis",
    "awaiting synthesis",
    "traditional [software/process]",
]


@dataclass(frozen=True)
class DraftDiligence:
    issues: list[str]
    warnings: list[str]

    @property
    def is_sendable(self) -> bool:
        return not self.issues


def is_deliverable_target(email_address: str) -> bool:
    if "@" not in email_address:
        return False

    local_part, domain = email_address.lower().strip().split("@", 1)
    if not local_part or not domain:
        return False

    if local_part in BLOCKED_LOCAL_PART_EXACT:
        return False

    if any(local_part.startswith(prefix) for prefix in BLOCKED_LOCAL_PART_PREFIXES):
        return False

    if domain in BLOCKED_DOMAINS:
        return False

    return True


def score_email_precision(email_address: str) -> int:
    if not is_deliverable_target(email_address):
        return -1000

    local_part, domain = email_address.lower().strip().split("@", 1)
    score = 0

    if local_part in ROLE_BASE_LOCAL_PARTS:
        score -= 25
    if len(local_part) == 1:
        score -= 45
    if re.search(r"(jdoe|doej|first\.last|firstname|lastname|janedoe)", local_part):
        score -= 40

    if "." in local_part and not local_part.startswith("info"):
        score += 18
    if "_" in local_part or "-" in local_part:
        score += 5
    if re.search(r"[a-z]{3,}[.\-_][a-z]{3,}", local_part):
        score += 15
    if local_part.isalpha() and len(local_part) >= 6:
        score += 12
    if domain not in {"gmail.com", "yahoo.com", "outlook.com", "hotmail.com"}:
        score += 8

    return score


def rank_target_emails(emails: list[str], limit: int = 3) -> list[str]:
    cleaned = [email.strip().lower() for email in emails if isinstance(email, str) and email.strip()]
    deduped = list(dict.fromkeys(cleaned))
    scored = sorted(((score_email_precision(email), email) for email in deduped), reverse=True)

    selected: list[str] = []
    for score, email in scored:
        if score < -100:
            continue
        selected.append(email)
        if len(selected) >= limit:
            break

    return selected


def extract_target_emails_from_content(content: str) -> list[str]:
    match = re.search(r"\*\*Target Emails\*\*: `(.*?)`", content)
    if not match:
        return []

    raw = [email.strip() for email in match.group(1).split(",")]
    return [email for email in raw if email and "pending_discovery" not in email]


def run_draft_diligence(subject: str, markdown_body: str, raw_content: str) -> DraftDiligence:
    lowered_subject = subject.lower().strip()
    lowered_body = markdown_body.lower()
    lowered_raw = raw_content.lower()

    issues: list[str] = []
    warnings: list[str] = []

    if not subject.strip():
        issues.append("missing_subject")

    if "pending llm analysis" in lowered_subject:
        issues.append("subject_contains_pending_marker")

    for token in UNRESOLVED_TEMPLATE_TOKENS:
        if token in raw_content:
            issues.append("unresolved_template_token")
            break

    for marker in SUSPICIOUS_CONTENT_MARKERS:
        if marker in lowered_body or marker in lowered_raw:
            warnings.append(f"contains_{marker.replace(' ', '_')}")

    if len(markdown_body.strip()) < 320:
        warnings.append("body_too_short")

    if "hello" not in lowered_body:
        warnings.append("missing_greeting")

    return DraftDiligence(issues=issues, warnings=warnings)
