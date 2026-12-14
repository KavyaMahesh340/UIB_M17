from __future__ import annotations

from app.services.sheet_metal.dfm.rule_context import SheetMetalRuleContext
from app.services.sheet_metal.dfm.rule_registry import register_rule
from app.services.sheet_metal.dfm.rule_result import (
    RuleDefinition,
    RuleEvaluationResult,
    evaluate_numeric_threshold,
)


@register_rule("SM-SLOT-01")
def eval_min_slot_width(ctx: SheetMetalRuleContext, rule: RuleDefinition) -> list[RuleEvaluationResult]:
    min_w = rule.threshold.get("min_slot_width_mm")
    ratio = rule.threshold.get("width_thickness_ratio")
    req = None
    if min_w is not None and ratio is not None and ctx.thickness_mm is not None:
        req = round(max(float(min_w), float(ratio) * ctx.thickness_mm), 2)
    elif min_w is not None:
        req = float(min_w)

    if not ctx.slots:
        return [
            evaluate_numeric_threshold(
                rule=rule,
                feature_id="slot-width",
                actual=None,
                threshold=req,
                unit="mm",
                evidence=[],
                measurement_source="none",
                calibrated=ctx.thickness_calibrated,
            )
        ]
    return [
        evaluate_numeric_threshold(
            rule=rule,
            feature_id=str(s.get("feature_id", f"slot-{idx+1}")),
            actual=s.get("width_mm"),
            threshold=req,
            unit="mm",
            evidence=list(s.get("evidence", [])),
            measurement_source=str(s.get("source", "ocr")),
            calibrated=bool(s.get("calibrated", True)),
            recommended_correction=f"Widen slot to >= {req} mm.",
            bbox=s.get("bbox"),
            page_number=int(s.get("page_number", 1)),
        )
        for idx, s in enumerate(ctx.slots)
    ]


@register_rule("SM-SLOT-02")
def eval_slot_aspect_ratio(ctx: SheetMetalRuleContext, rule: RuleDefinition) -> list[RuleEvaluationResult]:
    max_ratio = rule.threshold.get("max_aspect_ratio")
    max_ratio_val = float(max_ratio) if max_ratio is not None else None
    valid_slots = [s for s in ctx.slots if s.get("width_mm") and s.get("length_mm")]
    if not valid_slots:
        return [
            evaluate_numeric_threshold(
                rule=rule,
                feature_id="slot-aspect",
                actual=None,
                threshold=max_ratio_val,
                unit="ratio",
                evidence=[],
                measurement_source="none",
            )
        ]
    return [
        evaluate_numeric_threshold(
            rule=rule,
            feature_id=str(s.get("feature_id", f"slot-{idx+1}")),
            actual=round(float(s["length_mm"]) / float(s["width_mm"]), 2),
            threshold=max_ratio_val,
            unit="ratio",
            evidence=list(s.get("evidence", [])),
            measurement_source=str(s.get("source", "ocr")),
            recommended_correction=f"Reduce slot length-to-width ratio below {max_ratio_val}:1 or split into two slots.",
            bbox=s.get("bbox"),
            page_number=int(s.get("page_number", 1)),
        )
        for idx, s in enumerate(valid_slots)
    ]


@register_rule("SM-SLOT-03")
def eval_slot_clearances(ctx: SheetMetalRuleContext, rule: RuleDefinition) -> list[RuleEvaluationResult]:
    edge_m = rule.threshold.get("edge_multiplier")
    bend_m = rule.threshold.get("bend_multiplier")
    req_edge = round(float(edge_m) * ctx.thickness_mm, 2) if (edge_m is not None and ctx.thickness_mm is not None) else None
    req_bend = (
        round(float(bend_m) * ctx.thickness_mm + ctx.bend_radius_mm, 2)
        if (bend_m is not None and ctx.thickness_mm is not None and ctx.bend_radius_mm is not None)
        else None
    )
    results: list[RuleEvaluationResult] = []
    for idx, s in enumerate(ctx.slots):
        fid = str(s.get("feature_id", f"slot-{idx+1}"))
        if s.get("edge_clearance_mm") is not None:
            results.append(
                evaluate_numeric_threshold(
                    rule=rule,
                    feature_id=f"{fid}-edge",
                    actual=float(s["edge_clearance_mm"]),
                    threshold=req_edge,
                    unit="mm",
                    evidence=list(s.get("evidence", [])),
                    measurement_source=str(s.get("source", "shapely_2d")),
                    calibrated=ctx.thickness_calibrated,
                    recommended_correction=f"Shift slot >= {req_edge} mm from part edge.",
                    bbox=s.get("bbox"),
                    page_number=int(s.get("page_number", 1)),
                )
            )
        if s.get("bend_clearance_mm") is not None:
            results.append(
                evaluate_numeric_threshold(
                    rule=rule,
                    feature_id=f"{fid}-bend",
                    actual=float(s["bend_clearance_mm"]),
                    threshold=req_bend,
                    unit="mm",
                    evidence=list(s.get("evidence", [])),
                    measurement_source=str(s.get("source", "shapely_2d")),
                    calibrated=ctx.thickness_calibrated,
                    recommended_correction=f"Shift slot >= {req_bend} mm from bend line.",
                    bbox=s.get("bbox"),
                    page_number=int(s.get("page_number", 1)),
                )
            )
    return results or [
        evaluate_numeric_threshold(
            rule=rule,
            feature_id="slot-clearance",
            actual=None,
            threshold=req_edge,
            unit="mm",
            evidence=[],
            measurement_source="none",
            calibrated=ctx.thickness_calibrated,
        )
    ]
