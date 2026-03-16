from intelligence_pipeline.pipeline_governance import (
    evaluate_dispatch_dry_gate,
    evaluate_normalize_gate,
    evaluate_orchestrate_gate,
)


def test_evaluate_normalize_gate_passes_with_enriched_records() -> None:
    passed, message = evaluate_normalize_gate({"enriched_records": 3}, allow_pending_intelligence=False)
    assert passed is True
    assert message == "normalize_gate_passed"


def test_evaluate_normalize_gate_fails_without_enriched_records_in_strict_mode() -> None:
    passed, message = evaluate_normalize_gate({"enriched_records": 0}, allow_pending_intelligence=False)
    assert passed is False
    assert message == "normalize_gate_failed_no_enriched_records"


def test_evaluate_orchestrate_gate_passes_with_existing_queue() -> None:
    passed, message = evaluate_orchestrate_gate({"generated_pairs": 0}, draft_count=5)
    assert passed is True
    assert message == "orchestrate_gate_passed_existing_queue_available"


def test_evaluate_dispatch_dry_gate_blocks_diligence_failures() -> None:
    passed, message = evaluate_dispatch_dry_gate({"skipped_diligence": 4}, skip_diligence=False)
    assert passed is False
    assert message == "dispatch_dry_gate_failed_skipped_diligence_4"


def test_evaluate_dispatch_dry_gate_bypasses_when_requested() -> None:
    passed, message = evaluate_dispatch_dry_gate({"skipped_diligence": 4}, skip_diligence=True)
    assert passed is True
    assert message == "dispatch_dry_gate_bypassed_skip_diligence"
