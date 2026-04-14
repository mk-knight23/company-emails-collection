from __future__ import annotations
import argparse
import json
from pathlib import Path

try:
    from intelligence_schema import is_record_enriched, normalize_intelligence_record
except ImportError:
    from intelligence_pipeline.intelligence_schema import is_record_enriched, normalize_intelligence_record


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Normalize intelligence schema in place")
    parser.add_argument(
        "--input",
        type=str,
        default="intelligence_pipeline/company_intelligence.json",
        help="Path to company intelligence json",
    )
    parser.add_argument(
        "--output",
        type=str,
        default="",
        help="Optional output path. Defaults to overwrite input.",
    )
    parser.add_argument(
        "--summary-path",
        type=str,
        default="intelligence_pipeline/run_state/normalize_last_run.json",
        help="Path to normalization summary json",
    )
    return parser.parse_args()


def build_summary(normalized: dict[str, dict], output_path: Path) -> dict:
    total = len(normalized)
    enriched = 0
    partial = 0
    pending = 0
    low_confidence = 0
    confidence_values: list[float] = []

    for record in normalized.values():
        status = str(record.get("research_meta", {}).get("status", "")).lower()
        confidence = float(record.get("research_meta", {}).get("confidence", 0.0))
        confidence_values.append(confidence)

        if is_record_enriched(record):
            enriched += 1
        elif status == "partial_enrichment":
            partial += 1
        else:
            pending += 1

        if confidence < 0.35:
            low_confidence += 1

    avg_conf = (sum(confidence_values) / len(confidence_values)) if confidence_values else 0.0

    return {
        "status": "success",
        "output_path": str(output_path),
        "total_records": total,
        "enriched_records": enriched,
        "partial_records": partial,
        "pending_records": pending,
        "low_confidence_records": low_confidence,
        "average_confidence": round(avg_conf, 4),
    }


def main() -> None:
    args = parse_args()
    input_path = Path(args.input).expanduser().resolve()
    output_path = Path(args.output).expanduser().resolve() if args.output else input_path
    summary_path = Path(args.summary_path).expanduser().resolve()

    if not input_path.exists():
        raise FileNotFoundError(f"Input file not found: {input_path}")

    with input_path.open("r", encoding="utf-8") as file:
        intelligence_data = json.load(file)

    normalized = {
        company: normalize_intelligence_record(company, record)
        for company, record in intelligence_data.items()
    }

    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", encoding="utf-8") as file:
        json.dump(normalized, file, indent=4)

    summary = build_summary(normalized, output_path)
    summary_path.parent.mkdir(parents=True, exist_ok=True)
    with summary_path.open("w", encoding="utf-8") as file:
        json.dump(summary, file, indent=2)

    print(f"Normalized {len(normalized)} records -> {output_path}")
    print(
        "Summary: "
        f"enriched={summary['enriched_records']}, "
        f"partial={summary['partial_records']}, "
        f"pending={summary['pending_records']}, "
        f"avg_conf={summary['average_confidence']}"
    )


if __name__ == "__main__":
    main()
