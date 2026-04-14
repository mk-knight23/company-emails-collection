from __future__ import annotations
import argparse
import json
import re
import time
import urllib.request
from pathlib import Path

try:
    from intelligence_schema import (
        dedupe_emails,
        infer_primary_domain,
        is_record_enriched,
        normalize_intelligence_record,
        utc_now_iso as schema_utc_now_iso,
    )
    from pipeline_paths import (
        ensure_pipeline_dirs,
        file_lock,
        get_pipeline_paths,
        utc_now_iso,
        write_json,
    )
except ImportError:
    from intelligence_pipeline.intelligence_schema import (
        dedupe_emails,
        infer_primary_domain,
        is_record_enriched,
        normalize_intelligence_record,
        utc_now_iso as schema_utc_now_iso,
    )
    from intelligence_pipeline.pipeline_paths import (
        ensure_pipeline_dirs,
        file_lock,
        get_pipeline_paths,
        utc_now_iso,
        write_json,
    )


COMMON_PUBLIC_DOMAINS = {
    "gmail.com",
    "yahoo.com",
    "outlook.com",
    "hotmail.com",
    "aol.com",
}

INDUSTRY_KEYWORDS = {
    "Healthcare & Life Sciences": ["health", "pharma", "biotech", "medical", "patient"],
    "Financial Services": ["bank", "capital", "insurance", "payments", "wealth"],
    "Energy & Utilities": ["energy", "oil", "gas", "power", "utility", "renewable"],
    "Retail & Consumer": ["retail", "consumer", "shopping", "store", "ecommerce", "marketplace"],
    "Manufacturing & Industrial": [
        "manufacturing",
        "industrial",
        "supply chain",
        "logistics",
        "equipment",
        "automation",
    ],
    "Technology & Software": ["software", "cloud", "platform", "developer", "saas", "api"],
}

STACK_SIGNALS = {
    "frontend": ["react", "next.js", "vue", "angular"],
    "backend": ["python", "java", "node", "go", "dotnet"],
    "cloud_infra": ["aws", "azure", "gcp", "kubernetes", "docker"],
    "crm_tools": ["salesforce", "hubspot", "dynamics"],
    "marketing_tools": ["marketo", "mailchimp", "pardot", "google analytics"],
    "security_and_auth": ["okta", "auth0", "sso", "oauth", "zero trust"],
}


def get_domain_from_email(email_address: str) -> str | None:
    try:
        domain = email_address.split("@", 1)[1].lower().strip()
    except IndexError:
        return None

    if not domain or domain in COMMON_PUBLIC_DOMAINS:
        return None
    return domain


def fetch_website_metadata(domain: str | None) -> dict:
    if not domain:
        return {
            "source_url": None,
            "status": "missing_domain",
            "title": "",
            "description": "",
            "snippet": "",
            "error": "",
        }

    headers = {
        "User-Agent": "Mozilla/5.0 (compatible; CompanyResearchBot/1.0)",
        "Accept": "text/html,application/xhtml+xml",
    }
    urls = [f"https://{domain}", f"https://www.{domain}"]
    last_error = ""

    for url in urls:
        request = urllib.request.Request(url, headers=headers)
        try:
            with urllib.request.urlopen(request, timeout=8) as response:
                payload = response.read(220000).decode("utf-8", errors="ignore")

            title_match = re.search(r"<title[^>]*>(.*?)</title>", payload, flags=re.IGNORECASE | re.DOTALL)
            title = re.sub(r"\s+", " ", title_match.group(1)).strip() if title_match else ""

            description_match = re.search(
                r'<meta[^>]+name=["\']description["\'][^>]+content=["\'](.*?)["\']',
                payload,
                flags=re.IGNORECASE | re.DOTALL,
            )
            description = (
                re.sub(r"\s+", " ", description_match.group(1)).strip() if description_match else ""
            )

            visible_snippet = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", payload[:50000])).strip()
            return {
                "source_url": url,
                "status": "ok",
                "title": title,
                "description": description,
                "snippet": visible_snippet,
                "error": "",
            }
        except Exception as error:  # noqa: BLE001
            last_error = str(error)

    return {
        "source_url": urls[0],
        "status": "fetch_failed",
        "title": "",
        "description": "",
        "snippet": "",
        "error": last_error,
    }


def classify_industry(company_name: str, domain: str | None, text_blob: str) -> tuple[str, float]:
    lowered = f"{company_name} {domain or ''} {text_blob}".lower()
    scored: list[tuple[str, int]] = []

    for industry, keywords in INDUSTRY_KEYWORDS.items():
        score = sum(1 for keyword in keywords if keyword in lowered)
        scored.append((industry, score))

    scored.sort(key=lambda item: item[1], reverse=True)
    top_industry, top_score = scored[0]
    if top_score == 0:
        return "General Enterprise", 0.4

    confidence = min(0.92, 0.45 + (0.12 * top_score))
    return top_industry, round(confidence, 2)


def infer_customer_type(text_blob: str) -> str:
    lowered = text_blob.lower()
    b2b_markers = ["enterprise", "business", "workflow", "platform", "team"]
    b2c_markers = ["consumer", "shop", "home", "personal", "lifestyle"]

    b2b_score = sum(1 for marker in b2b_markers if marker in lowered)
    b2c_score = sum(1 for marker in b2c_markers if marker in lowered)

    if b2b_score > b2c_score:
        return "B2B"
    if b2c_score > b2b_score:
        return "B2C"
    return "Mixed"


def estimate_size_from_email_count(count: int) -> str:
    if count >= 20:
        return "Large Enterprise"
    if count >= 8:
        return "Mid-Market"
    if count >= 3:
        return "Small-Mid"
    if count >= 1:
        return "Small"
    return "Unknown"


def infer_funding_stage(company_name: str) -> str:
    lowered = company_name.lower()
    public_markers = ["inc", "corp", "plc", "ltd", "co", "holdings", "group"]
    if any(marker in lowered for marker in public_markers):
        return "Public/Established"
    return "Private/Unknown"


def detect_stack_signals(text_blob: str) -> dict[str, list[str]]:
    lowered = text_blob.lower()
    signals: dict[str, list[str]] = {}
    for key, markers in STACK_SIGNALS.items():
        signals[key] = [marker for marker in markers if marker in lowered]
    return signals


def build_ai_opportunities(industry: str, customer_type: str) -> tuple[list[str], list[str]]:
    gaps = {
        "Technology & Software": "Feature rollout and customer feedback loops are fragmented across tools.",
        "Financial Services": "Manual compliance checks and review handoffs slow decision cycles.",
        "Healthcare & Life Sciences": "Care/operations coordination creates high context-switch overhead.",
        "Manufacturing & Industrial": "Planning and exception management are spread across disconnected systems.",
        "Retail & Consumer": "Campaign, inventory, and service workflows are not orchestrated in real time.",
        "Energy & Utilities": "Asset and workflow visibility is delayed by siloed operational data.",
        "General Enterprise": "Cross-functional workflow execution is fragmented and manual.",
    }

    solutions = {
        "Technology & Software": [
            "Introduce an AI triage layer to route product, support, and engineering signals to the right squads.",
            "Deploy autonomous workflow agents for release coordination, customer communication, and post-release QA.",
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

    identified_gap = gaps.get(industry, gaps["General Enterprise"])
    proposed = list(solutions.get(industry, solutions["General Enterprise"]))

    if customer_type == "B2C":
        proposed.append("Add AI-powered journey orchestration to improve customer response velocity.")

    return [identified_gap], proposed


def generate_intelligence_profile(company_name: str, emails: list[str]) -> dict:
    deduped_emails = dedupe_emails(emails)
    primary_domain = infer_primary_domain(deduped_emails)
    website_metadata = fetch_website_metadata(primary_domain)

    text_blob = " ".join(
        [
            company_name,
            website_metadata.get("title", ""),
            website_metadata.get("description", ""),
            website_metadata.get("snippet", ""),
        ]
    )

    industry, industry_confidence = classify_industry(company_name, primary_domain, text_blob)
    customer_type = infer_customer_type(text_blob)
    tech_signals = detect_stack_signals(text_blob)
    identified_gaps, proposed_solutions = build_ai_opportunities(industry, customer_type)

    base_confidence = industry_confidence
    if website_metadata.get("status") != "ok":
        base_confidence = round(max(0.35, base_confidence - 0.2), 2)

    profile = {
        "identity_layer": {
            "website": f"https://{primary_domain}" if primary_domain else None,
            "industry": industry,
            "size_estimate": estimate_size_from_email_count(len(deduped_emails)),
            "funding_stage": infer_funding_stage(company_name),
            "target_customers": customer_type,
        },
        "tech_dna_layer": tech_signals,
        "operations_layer": {
            "product_summary": website_metadata.get("description")
            or website_metadata.get("title")
            or f"{company_name} operating in {industry}",
            "observed_workflows": [
                "cross-functional workflow orchestration",
                "data and communication routing",
                "operational exception handling",
            ],
        },
        "ai_opportunity_engine": {
            "status": "Synthesized from web and email domain signals",
            "identified_gaps": identified_gaps,
            "proposed_agentic_solutions": proposed_solutions,
            "workflow_optimization_roi": "Estimated 25-40% manual cycle-time reduction",
            "trust_and_identity_architecture": "Policy-based, auditable autonomous agent identity",
            "visual_storytelling_upgrade": "Journey-centric operational cockpit replacing fragmented reporting views",
        },
        "contact_layer": {
            "primary_domain": primary_domain,
            "validated_emails_count": len(deduped_emails),
            "emails": deduped_emails,
        },
        "research_meta": {
            "status": "enriched" if website_metadata.get("status") == "ok" else "partial_enrichment",
            "confidence": base_confidence,
            "sources": [
                {
                    "type": "website",
                    "url": website_metadata.get("source_url"),
                    "status": website_metadata.get("status"),
                    "title": website_metadata.get("title"),
                    "error": website_metadata.get("error"),
                },
                {
                    "type": "email_domain",
                    "domain": primary_domain,
                    "signals_count": len(deduped_emails),
                },
            ],
            "last_updated_at": schema_utc_now_iso(),
        },
    }

    return normalize_intelligence_record(company_name, profile)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Harvest Deep Intelligence for companies")
    parser.add_argument(
        "--batch-size",
        type=int,
        default=20,
        help="Number of new companies to enrich",
    )
    parser.add_argument(
        "--id-limit",
        type=int,
        default=None,
        help="Internal limit for identity layer discovery",
    )
    parser.add_argument(
        "--summary-path",
        type=str,
        default=None,
        help="Path to write the run summary JSON",
    )
    parser.add_argument(
        "--input-path",
        type=str,
        default=None,
        help="Path to input company data JSON",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    paths = get_pipeline_paths()
    ensure_pipeline_dirs(paths)

    if args.batch_size <= 0:
        print("Error: --batch-size must be greater than 0.")
        return

    started_at = utc_now_iso()
    started_time = time.time()
    lock_path = paths.run_state_dir / "harvest.lock"

    summary_path = (
        Path(args.summary_path).expanduser().resolve()
        if args.summary_path
        else paths.run_state_dir / "harvest_last_run.json"
    )

    summary = {
        "started_at": started_at,
        "completed_at": None,
        "duration_seconds": 0,
        "status": "failed",
        "batch_size": args.batch_size,
        "input_path": str(paths.company_data_path),
        "output_path": str(paths.intelligence_path),
        "total_companies_in_input": 0,
        "processed": 0,
        "skipped_existing_schema": 0,
        "normalized_existing_records": 0,
        "errors": [],
    }

    try:
        with file_lock(lock_path):
            input_path = Path(args.input_path).expanduser().resolve() if args.input_path else paths.company_data_path
            if not input_path.exists():
                raise FileNotFoundError(f"Input file not found: {input_path}")

            with input_path.open("r", encoding="utf-8") as file:
                company_data = json.load(file)

            intelligence_data: dict = {}
            if paths.intelligence_path.exists():
                with paths.intelligence_path.open("r", encoding="utf-8") as file:
                    intelligence_data = json.load(file)
                intelligence_data = {
                    company: normalize_intelligence_record(company, record)
                    for company, record in intelligence_data.items()
                }
                summary["normalized_existing_records"] = len(intelligence_data)

            summary["total_companies_in_input"] = len(company_data)
            print("Initiating Deep Intelligence Harvester...")

            processed_count = 0
            skipped_existing_schema = 0

            for company_name, emails in company_data.items():
                existing_record = intelligence_data.get(company_name)
                if existing_record and is_record_enriched(existing_record):
                    skipped_existing_schema += 1
                    continue

                print(f"Generating Deep Profile for: {company_name}")
                intelligence_data[company_name] = generate_intelligence_profile(company_name, emails)

                processed_count += 1
                if processed_count >= args.batch_size:
                    break

            with paths.intelligence_path.open("w", encoding="utf-8") as file:
                json.dump(intelligence_data, file, indent=4)

            summary["processed"] = processed_count
            summary["skipped_existing_schema"] = skipped_existing_schema
            summary["status"] = "success"

            print(
                "Pipeline Upgrade Complete. "
                f"{processed_count} profiles generated/refreshed at {paths.intelligence_path}"
            )
    except Exception as error:
        summary["errors"].append(str(error))
        print(f"Harvester failed: {error}")
    finally:
        summary["completed_at"] = utc_now_iso()
        summary["duration_seconds"] = round(time.time() - started_time, 3)
        write_json(summary_path, summary)


if __name__ == "__main__":
    main()
