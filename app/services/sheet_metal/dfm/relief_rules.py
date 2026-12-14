from __future__ import annotations

from app.services.sheet_metal.dfm.rule_context import SheetMetalRuleContext
from app.services.sheet_metal.dfm.rule_registry import register_rule
from app.services.sheet_metal.dfm.rule_result import (
    RuleDefinition,
    RuleEvaluationResult,
    evaluate_numeric_threshold,
)


@register_rule("SM-03")
def eval_bend_relief_presence_and_width(ctx: SheetMetalRuleContext, rule: RuleDefinition) -> list[RuleEvaluationResult]:
    mult = rule.threshold.get("min_relief_thickness_multiplier")
    req_w = round(float(mult) * ctx.thickness_mm, 2) if (mult is not None and ctx.thickness_mm is not None) else None

    if not ctx.bends:
        return [
            evaluate_numeric_threshold(
                rule=rule,
                feature_id="bend-relief",
                actual=None,
                threshold=req_w,
                unit="mm",
                evidence=["No bend features detected."],
                measurement_source="none",
            )
        ]

    if not ctx.reliefs:
        b0 = ctx.bends[0]
        return [
            RuleEvaluationResult(
                rule_id=rule.rule_id,
                rule_name=rule.rule_name,
                category=rule.category,
                feature_id=str(b0.get("feature_id", "bend-1")),
                expected_value=f"Relief width >= {req_w} mm" if req_w is not None else "Bend relief present",
                actual_value=0.0,
                unit="mm",
                applicable_threshold=req_w,
                evidence=list(b0.get("evidence", [])),
                measurement_source=str(b0.get("source", "ocr")),
                uncertainty=[],
                explanation=f"{rule.rule_id} FAILED: bend feature detected without bend relief notch.",
                recommended_correction=f"Add bend relief notches >= {req_w or '1.0xT'} mm wide to prevent corner tearing.",
                verdict="FAIL",
                severity=rule.severity,
                bbox=b0.get("bbox") or {},
                page_number=int(b0.get("page_number", 1)),
            )
        ]

    results: list[RuleEvaluationResult] = []
    for idx, rel in enumerate(ctx.reliefs):
        w = rel.get("width_mm")
        if w is None:
            results.append(
                RuleEvaluationResult(
                    rule_id=rule.rule_id,
                    rule_name=rule.rule_name,
                    category=rule.category,
                    feature_id=str(rel.get("feature_id", f"relief-{idx+1}")),
                    expected_value=f">= {req_w} mm" if req_w is not None else "Explicit relief width",
                    actual_value=None,
                    unit="mm",
                    applicable_threshold=req_w,
                    evidence=list(rel.get("evidence", [])),
                    measurement_source=str(rel.get("source", "ocr")),
                    uncertainty=["Relief callout found without numeric width dimension."],
                    explanation=f"{rule.rule_id} REVIEW: relief callout present, but width dimension is not explicit.",
                    recommended_correction=f"Dimension bend relief width explicitly (>= {req_w} mm).",
                    verdict="REVIEW",
                    severity="review",
                    bbox=rel.get("bbox") or {},
                    page_number=int(rel.get("page_number", 1)),
                )
            )
        else:
            results.append(
                evaluate_numeric_threshold(
                    rule=rule,
                    feature_id=str(rel.get("feature_id", f"relief-{idx+1}")),
                    actual=float(w),
                    threshold=req_w,
                    unit="mm",
                    evidence=list(rel.get("evidence", [])),
                    measurement_source=str(rel.get("source", "ocr")),
                    calibrated=ctx.thickness_calibrated,
                    recommended_correction=f"Increase bend relief width to >= {req_w} mm.",
                    bbox=rel.get("bbox"),
                    page_number=int(rel.get("page_number", 1)),
                )
            )
    return results


@register_rule("SM-REL-02")
def eval_bend_relief_depth(ctx: SheetMetalRuleContext, rule: RuleDefinition) -> list[RuleEvaluationResult]:
    mult = rule.threshold.get("depth_offset_multiplier", 1.0)
    req_d = (
        round(ctx.bend_radius_mm + float(mult) * ctx.thickness_mm, 2)
        if (ctx.bend_radius_mm is not None and ctx.thickness_mm is not None)
        else None
    )
    items = [r for r in ctx.reliefs if r.get("depth_mm") is not None]
    if not items:
        return [
            evaluate_numeric_threshold(
                rule=rule,
                feature_id="relief-depth",
                actual=None,
                threshold=req_d,
                unit="mm",
                evidence=[],
                measurement_source="none",
                calibrated=ctx.thickness_calibrated,
            )
        ]
    return [
        evaluate_numeric_threshold(
            rule=rule,
            feature_id=str(r.get("feature_id", f"relief-{idx+1}")),
            actual=float(r["depth_mm"]),
            threshold=req_d,
            unit="mm",
            evidence=list(r.get("evidence", [])),
            measurement_source=str(r.get("source", "geometry")),
            calibrated=ctx.thickness_calibrated,
            recommended_correction=f"Increase relief depth to >= {req_d} mm (bend radius + thickness).",
            bbox=r.get("bbox"),
            page_number=int(r.get("page_number", 1)),
        )
        for idx, r in enumerate(items)
    ]
