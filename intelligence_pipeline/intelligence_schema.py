from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

PENDING_MARKERS = ("pending", "awaiting", "unknown", "tbd")

ROLE_BASE_PREFIXES = {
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


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def is_pending_text(value: Any) -> bool:
    text = str(value or "").strip().lower()
    if not text:
        return True
    return any(marker in text for marker in PENDING_MARKERS)


def dedupe_emails(emails: list[str]) -> list[str]:
    normalized: list[str] = []
    seen: set[str] = set()
    for email in emails:
        if not isinstance(email, str):
            continue
        cleaned = email.strip().lower()
        if not cleaned or "@" not in cleaned:
            continue
        if cleaned in seen:
            continue
        seen.add(cleaned)
        normalized.append(cleaned)
    return normalized


def infer_primary_domain(emails: list[str]) -> str | None:
    counts: dict[str, int] = {}
    for email in emails:
        if "@" not in email:
            continue
        domain = email.split("@", 1)[1].strip().lower()
        if not domain:
            continue
        counts[domain] = counts.get(domain, 0) + 1

    if not counts:
        return None
    return sorted(counts.items(), key=lambda item: item[1], reverse=True)[0][0]


def _canonical_tech_dna(tech_dna: dict[str, Any]) -> dict[str, list[str]]:
    keys = [
        "frontend",
        "backend",
        "cloud_infra",
        "crm_tools",
        "marketing_tools",
        "security_and_auth",
    ]
    return {key: list(tech_dna.get(key, [])) for key in keys}


def _canonical_ai_engine(ai_engine: dict[str, Any]) -> dict[str, Any]:
    return {
        "status": ai_engine.get("status", "Awaiting Synthesis"),
        "identified_gaps": list(ai_engine.get("identified_gaps", [])),
        "proposed_agentic_solutions": list(ai_engine.get("proposed_agentic_solutions", [])),
        "workflow_optimization_roi": ai_engine.get("workflow_optimization_roi", "Pending Analysis"),
        "trust_and_identity_architecture": ai_engine.get(
            "trust_and_identity_architecture",
            "Pending Assessment",
        ),
        "visual_storytelling_upgrade": ai_engine.get(
            "visual_storytelling_upgrade",
            "Pending Assessment",
        ),
    }


def _contact_quality(emails: list[str]) -> dict[str, int]:
    role_based = 0
    one_char_local = 0

    for email in emails:
        local = email.split("@", 1)[0]
        if local in ROLE_BASE_PREFIXES:
            role_based += 1
        if len(local) == 1:
            one_char_local += 1

    return {
        "role_based_count": role_based,
        "one_char_local_count": one_char_local,
    }


def normalize_intelligence_record(company_name: str, record: dict[str, Any]) -> dict[str, Any]:
    identity = dict(record.get("identity_layer", {}))
    operations = dict(record.get("operations_layer", {}))
    contact = dict(record.get("contact_layer", {}))
    research_meta = dict(record.get("research_meta", {}))

    emails = dedupe_emails(list(contact.get("emails", [])))
    primary_domain = contact.get("primary_domain") or infer_primary_domain(emails)

    website = identity.get("website")
    if not website and primary_domain:
        website = f"https://{primary_domain}"

    normalized = {
        "identity_layer": {
            "website": website,
            "industry": identity.get("industry", "Pending LLM Analysis"),
            "size_estimate": identity.get("size_estimate", "Pending"),
            "funding_stage": identity.get("funding_stage", "Pending"),
            "target_customers": identity.get("target_customers", "Pending"),
        },
        "tech_dna_layer": _canonical_tech_dna(dict(record.get("tech_dna_layer", {}))),
        "operations_layer": {
            "product_summary": operations.get("product_summary", "Pending LLM Analysis"),
            "observed_workflows": list(operations.get("observed_workflows", [])),
        },
        "ai_opportunity_engine": _canonical_ai_engine(dict(record.get("ai_opportunity_engine", {}))),
        "contact_layer": {
            "primary_domain": primary_domain,
            "validated_emails_count": len(emails),
            "emails": emails,
            "quality_signals": _contact_quality(emails),
        },
        "research_meta": {
            "status": research_meta.get("status", "pending"),
            "confidence": float(research_meta.get("confidence", 0.2)),
            "sources": list(research_meta.get("sources", [])),
            "last_updated_at": research_meta.get("last_updated_at", utc_now_iso()),
            "company_name": company_name,
        },
    }

    industry_value = normalized["identity_layer"].get("industry")
    ai_status_value = normalized["ai_opportunity_engine"].get("status")
    if not is_pending_text(industry_value) and not is_pending_text(ai_status_value):
        normalized["research_meta"]["status"] = "partial_enrichment"
        normalized["research_meta"]["confidence"] = max(normalized["research_meta"]["confidence"], 0.35)

    if is_record_enriched(normalized):
        normalized["research_meta"]["status"] = "enriched"
        normalized["research_meta"]["confidence"] = max(normalized["research_meta"]["confidence"], 0.45)

    return normalized


def is_record_enriched(record: dict[str, Any]) -> bool:
    identity = record.get("identity_layer", {})
    ai_engine = record.get("ai_opportunity_engine", {})
    research_meta = record.get("research_meta", {})

    industry = identity.get("industry")
    website = identity.get("website")
    ai_status = ai_engine.get("status")
    confidence = float(research_meta.get("confidence", 0.0))

    if is_pending_text(industry) or is_pending_text(website):
        return False

    if is_pending_text(ai_status):
        return False

    return confidence >= 0.35
