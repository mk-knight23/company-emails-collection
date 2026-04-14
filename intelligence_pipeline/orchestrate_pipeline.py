from __future__ import annotations
import argparse
import json
import logging
import re
import time
from datetime import datetime
from pathlib import Path

try:
    from intelligence_schema import is_record_enriched
    from pipeline_paths import (
        ensure_pipeline_dirs,
        file_lock,
        get_pipeline_paths,
        sanitize_company_name,
        utc_now_iso,
        write_json,
    )
except ImportError:
    from intelligence_pipeline.intelligence_schema import is_record_enriched
    from intelligence_pipeline.pipeline_paths import (
        ensure_pipeline_dirs,
        file_lock,
        get_pipeline_paths,
        sanitize_company_name,
        utc_now_iso,
        write_json,
    )


logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s")

_PENDING_INDUSTRY_MARKERS = ("pending", "awaiting", "unknown", "tbd")

_COMPANY_NAME_INDUSTRY_KEYWORDS: dict[str, list[str]] = {
    "Healthcare & Life Sciences": ["health", "pharma", "bio", "medical", "therapeutics", "clinical", "care"],
    "Financial Services": ["bank", "capital", "insurance", "financial", "invest", "wealth", "payment", "credit"],
    "Energy & Utilities": ["energy", "oil", "gas", "power", "utility", "electric", "pipeline", "solar"],
    "Retail & Consumer": ["retail", "consumer", "brands", "food", "beverage", "apparel", "store", "market"],
    "Manufacturing & Industrial": ["manufacturing", "industrial", "aerospace", "defense", "auto", "materials", "steel"],
    "Technology & Software": ["tech", "software", "digital", "systems", "data", "cloud", "cyber", "platform"],
}

_INDUSTRY_GAPS: dict[str, str] = {
    "Technology & Software": "Feature rollout and customer feedback loops are fragmented across tools.",
    "Financial Services": "Manual compliance checks and review handoffs slow decision cycles.",
    "Healthcare & Life Sciences": "Care and operations coordination creates high context-switch overhead.",
    "Manufacturing & Industrial": "Planning and exception management are spread across disconnected systems.",
    "Retail & Consumer": "Campaign, inventory, and service workflows are not orchestrated in real time.",
    "Energy & Utilities": "Asset and workflow visibility is delayed by siloed operational data.",
    "General Enterprise": "Cross-functional workflow execution is fragmented and manual.",
}

_INDUSTRY_SOLUTIONS: dict[str, list[str]] = {
    "Technology & Software": [
        "Introduce an AI triage layer to route product, support, and engineering signals to the right squads.",
        "Deploy autonomous workflow agents for release coordination and post-release QA.",
    ],
    "Financial Services": [
        "Deploy policy-aware review agents that pre-validate cases before analyst escalation.",
        "Automate document and workflow orchestration with auditable, fail-closed execution paths.",
    ],
    "Healthcare & Life Sciences": [
        "Implement secure care-ops copilots for intake, routing, and exception reduction.",
        "Automate repetitive administrative workflows with compliant traceability built in.",
    ],
    "Manufacturing & Industrial": [
        "Use AI agents to synchronize planning, supply updates, and issue response workflows.",
        "Add predictive exception handling to reduce manual intervention in operations.",
    ],
    "Retail & Consumer": [
        "Unify campaign, inventory, and service workflows using autonomous orchestration agents.",
        "Enable real-time merchandising and support routing with AI decision policies.",
    ],
    "Energy & Utilities": [
        "Create AI workflow dispatchers for operations events and compliance tracking.",
        "Automate recurring field and service coordination with intelligent scheduling agents.",
    ],
    "General Enterprise": [
        "Implement cross-tool autonomous workflow routing to eliminate manual handoffs.",
        "Introduce AI-driven exception handling and SLA monitoring for core operations.",
    ],
}


def _classify_industry_from_name(company_name: str) -> str:
    """Classify industry using company name keywords only (no HTTP required)."""
    lowered = company_name.lower()
    for industry, keywords in _COMPANY_NAME_INDUSTRY_KEYWORDS.items():
        if any(kw in lowered for kw in keywords):
            return industry
    return "General Enterprise"


def _infer_primary_domain_from_emails(emails: list[str]) -> str | None:
    counts: dict[str, int] = {}
    for email in emails:
        if "@" not in email:
            continue
        domain = email.split("@", 1)[1].strip().lower()
        if domain in {"gmail.com", "yahoo.com", "outlook.com", "hotmail.com", "leadiq.com"}:
            continue
        counts[domain] = counts.get(domain, 0) + 1
    if not counts:
        return None
    return max(counts, key=lambda d: counts[d])


def _build_fallback_intelligence_record(company_name: str, emails: list[str]) -> dict:
    """Create a minimal intelligence record from company name + emails with no HTTP fetch."""
    industry = _classify_industry_from_name(company_name)
    primary_domain = _infer_primary_domain_from_emails(emails)
    gap = _INDUSTRY_GAPS.get(industry, _INDUSTRY_GAPS["General Enterprise"])
    solutions = _INDUSTRY_SOLUTIONS.get(industry, _INDUSTRY_SOLUTIONS["General Enterprise"])
    return {
        "identity_layer": {
            "website": f"https://{primary_domain}" if primary_domain else None,
            "industry": industry,
            "size_estimate": "Enterprise",
            "funding_stage": "Established",
            "target_customers": "B2B",
        },
        "tech_dna_layer": {
            "frontend": [], "backend": [], "cloud_infra": [],
            "crm_tools": [], "marketing_tools": [], "security_and_auth": [],
        },
        "operations_layer": {
            "product_summary": f"{company_name} operating in {industry}",
            "observed_workflows": [
                "cross-functional workflow orchestration",
                "data and communication routing",
            ],
        },
        "ai_opportunity_engine": {
            "status": "Synthesized from email domain signals",
            "identified_gaps": [gap],
            "proposed_agentic_solutions": solutions,
            "workflow_optimization_roi": "Estimated 25-40% manual cycle-time reduction",
            "trust_and_identity_architecture": "Policy-based, auditable autonomous agent identity",
            "visual_storytelling_upgrade": "Journey-centric operational cockpit replacing fragmented reporting",
        },
        "contact_layer": {
            "primary_domain": primary_domain,
            "validated_emails_count": len(emails),
            "emails": [e.strip().lower() for e in emails if isinstance(e, str) and "@" in e],
        },
        "research_meta": {
            "status": "partial_enrichment",
            "confidence": 0.38,
            "sources": [{"type": "email_domain", "domain": primary_domain}],
            "last_updated_at": utc_now_iso(),
            "company_name": company_name,
        },
    }


def _sanitize_industry(value: str) -> str:
    """Return a clean industry label; replace pending/unknown values with a generic fallback."""
    if not value or any(marker in value.lower() for marker in _PENDING_INDUSTRY_MARKERS):
        return "Operations"
    return value


BLOCKED_PREFIXES = {
    "noreply",
    "no-reply",
    "do-not-reply",
    "donotreply",
    "mailer-daemon",
    "postmaster",
}

BLOCKED_EXACT = {
    "address.sales",
    "address.support",
    "passwordreset",
    "password_reset",
    "email_reset",
}

BLOCKED_DOMAINS = {"leadiq.com"}

ROLE_BASE_LOCALS = {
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

PLACEHOLDER_TOKENS = [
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


def has_enriched_intelligence(company_record: dict) -> bool:
    return is_record_enriched(company_record)


def is_contact_email_usable(email_address: str) -> bool:
    if "@" not in email_address:
        return False

    local_part, domain = email_address.lower().strip().split("@", 1)
    if not local_part or not domain:
        return False

    if local_part in BLOCKED_EXACT:
        return False
    if any(local_part.startswith(prefix) for prefix in BLOCKED_PREFIXES):
        return False
    if domain in BLOCKED_DOMAINS:
        return False

    return True


def score_contact_email(email_address: str) -> int:
    if not is_contact_email_usable(email_address):
        return -1000

    local_part, domain = email_address.lower().strip().split("@", 1)
    score = 0

    if local_part in ROLE_BASE_LOCALS:
        score -= 25
    if len(local_part) == 1:
        score -= 40
    if re.search(r"(jdoe|doej|first\\.last|firstname|lastname|janedoe)", local_part):
        score -= 40

    if "." in local_part and not local_part.startswith("info"):
        score += 18
    if "_" in local_part or "-" in local_part:
        score += 5
    if re.search(r"[a-z]{3,}[.\-_][a-z]{3,}", local_part):
        score += 15
    if local_part.isalpha() and len(local_part) >= 6:
        score += 12
    if domain and domain not in {"gmail.com", "yahoo.com", "outlook.com", "hotmail.com"}:
        score += 8

    return score


def select_target_emails(emails: list[str], limit: int = 3) -> list[str]:
    filtered = [email.strip().lower() for email in emails if isinstance(email, str) and email.strip()]
    deduped = list(dict.fromkeys(filtered))

    scored = [(score_contact_email(email), email) for email in deduped]
    scored.sort(key=lambda pair: pair[0], reverse=True)

    selected: list[str] = []
    for score, email in scored:
        if score < -100:
            continue
        selected.append(email)
        if len(selected) >= limit:
            break
    return selected


def derive_target_name(company_name: str, selected_emails: list[str]) -> str:
    if not selected_emails:
        return f"{company_name} Team"

    local_part = selected_emails[0].split("@", 1)[0].lower()
    if local_part in ROLE_BASE_LOCALS or len(local_part) <= 1:
        return f"{company_name} Team"

    cleaned = re.sub(r"[^a-zA-Z._-]", "", local_part)
    cleaned = cleaned.replace("_", " ").replace("-", " ").replace(".", " ").strip()
    if not cleaned:
        return f"{company_name} Team"

    words = [word.capitalize() for word in cleaned.split() if word]
    if not words:
        return f"{company_name} Team"

    return " ".join(words[:2])


def synthesize_analysis(company_name: str, company_record: dict) -> dict:
    identity = company_record.get("identity_layer", {})
    tech_dna = company_record.get("tech_dna_layer", {})
    operations = company_record.get("operations_layer", {})
    ai_engine = company_record.get("ai_opportunity_engine", {})

    industry = _sanitize_industry(identity.get("industry", "General Enterprise"))
    workflow_context = ", ".join(operations.get("observed_workflows", [])[:2])
    if not workflow_context:
        workflow_context = "cross-functional operations and delivery"

    stack_signals: list[str] = []
    for key in ["frontend", "backend", "cloud_infra", "crm_tools", "marketing_tools", "security_and_auth"]:
        values = tech_dna.get(key, [])
        if values:
            stack_signals.extend(values[:2])
    tool_stack = ", ".join(dict.fromkeys(stack_signals))
    if not tool_stack:
        tool_stack = "legacy SaaS and fragmented internal tools"

    identified_gaps = ai_engine.get("identified_gaps", [])
    proposed = ai_engine.get("proposed_agentic_solutions", [])

    gap = identified_gaps[0] if identified_gaps else "Workflow routing and handoffs are fragmented across teams"
    solution_1 = (
        proposed[0]
        if len(proposed) >= 1
        else "Deploy autonomous routing agents to unify cross-team workflow execution"
    )
    solution_2 = (
        proposed[1]
        if len(proposed) >= 2
        else "Introduce AI-driven exception handling to reduce manual cycles and SLA risk"
    )

    summary = operations.get("product_summary", "")
    summary_fragment = summary[:160] if summary else f"{company_name} operating in {industry}"

    return {
        "industry": industry,
        "workflow_context": workflow_context,
        "tool_stack": tool_stack,
        "software_process": "legacy workflow and data routing workflows",
        "gap": gap,
        "solution_1": solution_1,
        "solution_2": solution_2,
        "solution_1_detail": (
            "This introduces policy-based execution with full auditability so each autonomous action is traceable "
            "and compliance-safe."
        ),
        "solution_2_detail": (
            "This automates repetitive operational handoffs, reducing delays and improving quality at each decision point."
        ),
        "visual_hook": (
            "A modern AI operations cockpit that turns fragmented updates into a single, real-time narrative for teams"
        ),
        "summary_fragment": summary_fragment,
    }


def fill_template(
    template_text: str,
    company_name: str,
    target_name: str,
    target_emails: str,
    analysis: dict,
    today_date: str,
) -> str:
    replacements = {
        "[Company]": company_name,
        "[TargetName]": target_name,
        "[Target Emails]": target_emails,
        "[Specific Domain]": analysis["industry"],
        "[Industry]": analysis["industry"],
        "[Workflow Context]": analysis["workflow_context"],
        "[Tool/Stack]": analysis["tool_stack"],
        "[Software/Process]": analysis["software_process"],
        "[The Missing Gap]": analysis["gap"],
        "[Solution 1]": analysis["solution_1"],
        "[Solution 2]": analysis["solution_2"],
        "[Visual Storytelling Hook]": analysis["visual_hook"],
        "[Date]": today_date,
        "[Detailed description showing exactly how it fixes the gap securely and cheaply]": analysis[
            "solution_1_detail"
        ],
        "[Detailed description showing real-time automation or workflow improvement]": analysis[
            "solution_2_detail"
        ],
    }

    draft = template_text
    for placeholder, value in replacements.items():
        draft = draft.replace(placeholder, value)

    for unresolved in PLACEHOLDER_TOKENS:
        if unresolved in draft:
            raise ValueError(f"Unresolved template token: {unresolved}")

    return draft


def generate_documents(
    company_name: str,
    target_emails: list[str],
    company_record: dict,
    outreach_template: str,
    audit_template: str,
    outreach_dir: Path,
    audits_dir: Path,
) -> tuple[Path, Path]:
    analysis = synthesize_analysis(company_name, company_record)

    safe_company_name = sanitize_company_name(company_name)
    target_emails_value = ", ".join(target_emails)
    target_name = derive_target_name(company_name, target_emails)
    today_date = datetime.now().strftime("%B %d, %Y")

    outreach_content = fill_template(
        outreach_template,
        company_name,
        target_name,
        target_emails_value,
        analysis,
        today_date,
    )
    audit_content = fill_template(
        audit_template,
        company_name,
        target_name,
        target_emails_value,
        analysis,
        today_date,
    )

    outreach_path = outreach_dir / f"{safe_company_name}_outreach.md"
    audit_path = audits_dir / f"{safe_company_name}_mini_audit.md"

    outreach_path.write_text(outreach_content, encoding="utf-8")
    audit_path.write_text(audit_content, encoding="utf-8")

    logging.info("Generated outreach and audit for %s", company_name)
    return outreach_path, audit_path


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Orchestrate Outreach pipeline")
    parser.add_argument(
        "--batch-size",
        type=int,
        default=20,
        help="Number of drafts to generate",
    )
    parser.add_argument(
        "--allow-pending-intelligence",
        action="store_true",
        help="Generate drafts even if intelligence is pending",
    )
    parser.add_argument(
        "--input-path",
        type=str,
        default=None,
        help="Path to input company data JSON",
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

    input_path = Path(args.input_path).expanduser().resolve() if args.input_path else paths.company_data_path
    if not input_path.exists():
        logging.error("Input file not found: %s", input_path)
        return

    started_at = utc_now_iso()
    started_time = time.time()
    
    with input_path.open("r", encoding="utf-8") as file:
        company_data = json.load(file)
    lock_path = paths.run_state_dir / "orchestrate.lock"

    summary_path = (
        Path(args.summary_path).expanduser().resolve()
        if args.summary_path
        else paths.run_state_dir / "orchestrate_last_run.json"
    )

    summary = {
        "started_at": started_at,
        "completed_at": None,
        "duration_seconds": 0,
        "status": "failed",
        "batch_size": args.batch_size,
        "allow_pending_intelligence": args.allow_pending_intelligence,
        "generated_pairs": 0,
        "skipped_missing_intelligence": 0,
        "skipped_pending_intelligence": 0,
        "skipped_sent": 0,
        "skipped_existing_draft": 0,
        "skipped_no_usable_email": 0,
        "errors": [],
    }

    try:
        with file_lock(lock_path):

            with paths.intelligence_path.open("r", encoding="utf-8") as file:
                intelligence_data = json.load(file)

            outreach_template = paths.outreach_template_path.read_text(encoding="utf-8")
            audit_template = paths.mini_audit_template_path.read_text(encoding="utf-8")

            logging.info("Starting orchestration pipeline for %s companies", len(company_data))

            generated_count = 0
            skipped_missing_intelligence = 0
            skipped_pending_intelligence = 0
            skipped_sent = 0
            skipped_existing_draft = 0
            skipped_no_usable_email = 0

            for company_name, emails in company_data.items():
                company_record = intelligence_data.get(company_name)
                if not company_record:
                    if not args.allow_pending_intelligence:
                        skipped_missing_intelligence += 1
                        continue
                    company_record = _build_fallback_intelligence_record(company_name, emails)

                if not args.allow_pending_intelligence and not has_enriched_intelligence(company_record):
                    skipped_pending_intelligence += 1
                    continue

                safe_company_name = sanitize_company_name(company_name)
                sent_path = paths.sent_dir / f"{safe_company_name}_outreach.md"
                draft_path = paths.outreach_dir / f"{safe_company_name}_outreach.md"

                if sent_path.exists():
                    skipped_sent += 1
                    continue

                if draft_path.exists():
                    skipped_existing_draft += 1
                    continue

                intelligence_emails = company_record.get("contact_layer", {}).get("emails", [])
                selected_emails = select_target_emails(intelligence_emails or emails)
                if not selected_emails:
                    skipped_no_usable_email += 1
                    continue

                try:
                    generate_documents(
                        company_name,
                        selected_emails,
                        company_record,
                        outreach_template,
                        audit_template,
                        paths.outreach_dir,
                        paths.audits_dir,
                    )
                except Exception as error:  # noqa: BLE001
                    summary["errors"].append(f"{company_name}:{error}")
                    continue

                generated_count += 1
                if generated_count >= args.batch_size:
                    break

            summary["generated_pairs"] = generated_count
            summary["skipped_missing_intelligence"] = skipped_missing_intelligence
            summary["skipped_pending_intelligence"] = skipped_pending_intelligence
            summary["skipped_sent"] = skipped_sent
            summary["skipped_existing_draft"] = skipped_existing_draft
            summary["skipped_no_usable_email"] = skipped_no_usable_email
            summary["status"] = "success"

            logging.info("Orchestration complete. %s pairs generated.", generated_count)
    except Exception as error:  # noqa: BLE001
        logging.error("Orchestration failed: %s", error)
        summary["errors"].append(str(error))
    finally:
        summary["completed_at"] = utc_now_iso()
        summary["duration_seconds"] = round(time.time() - started_time, 3)
        write_json(summary_path, summary)


if __name__ == "__main__":
    main()
