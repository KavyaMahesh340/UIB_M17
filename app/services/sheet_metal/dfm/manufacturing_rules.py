from __future__ import annotations

from app.services.sheet_metal.dfm.rule_context import SheetMetalRuleContext
from app.services.sheet_metal.dfm.rule_registry import register_rule
from app.services.sheet_metal.dfm.rule_result import (
    RuleDefinition,
    RuleEvaluationResult,
    evaluate_numeric_threshold,
)


@register_rule("SM-MFG-01")
def eval_machine_envelope_and_tooling(ctx: SheetMetalRuleContext, rule: RuleDefinition) -> list[RuleEvaluationResult]:
    m = ctx.machine
    if not m.configured:
        return [
            RuleEvaluationResult(
                rule_id=rule.rule_id,
                rule_name=rule.rule_name,
                category=rule.category,
                feature_id="machine-envelope",
                expected_value="Client machine envelope & tooling configuration",
                actual_value=None,
                unit="mm",
                applicable_threshold=None,
                evidence=[],
                measurement_source="machine_config",
                uncertainty=["Client machine limits (laser/punch/press brake) not configured."],
                explanation="SM-MFG-01 NOT_EVALUABLE: client machine configuration is not provided.",
                recommended_correction="Provide client machine envelope & tooling limits in tenant configuration.",
                verdict="NOT_EVALUABLE",
                severity="review",
            )
        ]

    results: list[RuleEvaluationResult] = []
    if m.laser_max_sheet_x_mm is not None and ctx.part_bounds_mm:
        max_w = max(b.get("w_mm", 0.0) for b in ctx.part_bounds_mm)
        results.append(
            evaluate_numeric_threshold(
                rule=rule,
                feature_id="laser-envelope-x",
                actual=max_w,
                threshold=m.laser_max_sheet_x_mm,
                unit="mm",
                evidence=[f"Max part span X={max_w} mm"],
                measurement_source="geometry",
                calibrated=ctx.scale_source == "ocr_calibrated" or ctx.mcp_connected,
                recommended_correction=f"Part width {max_w} mm exceeds laser bed {m.laser_max_sheet_x_mm} mm.",
            )
        )

    if m.punch_min_hole_mm is not None and ctx.holes:
        gt_rule = rule.model_copy(update={"comparison_operator": ">="})
        for idx, h in enumerate(ctx.holes):
            results.append(
                evaluate_numeric_threshold(
                    rule=gt_rule,
                    feature_id=f"punch-tool-{h.get('feature_id', idx+1)}",
                    actual=h.get("diameter_mm"),
                    threshold=m.punch_min_hole_mm,
                    unit="mm",
                    evidence=list(h.get("evidence", [])),
                    measurement_source=str(h.get("source", "geometry")),
                    calibrated=bool(h.get("calibrated", ctx.scale_source == "ocr_calibrated" or ctx.mcp_connected)),
                    recommended_correction=f"Use laser cutting or increase hole >= {m.punch_min_hole_mm} mm punch minimum.",
                    bbox=h.get("bbox"),
                    page_number=int(h.get("page_number", 1)),
                )
            )

    return results or [
        evaluate_numeric_threshold(
            rule=rule,
            feature_id="machine-envelope",
            actual=None,
            threshold=m.laser_max_sheet_x_mm or m.punch_min_hole_mm,
            unit="mm",
            evidence=[],
            measurement_source="machine_config",
        )
    ]
