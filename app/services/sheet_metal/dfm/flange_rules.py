from __future__ import annotations

from app.services.sheet_metal.dfm.clearance_rules import (
    pairwise_edge_ligament_mm,
    pairwise_overlap_area_mm2,
)
from app.services.sheet_metal.dfm.rule_context import SheetMetalRuleContext
from app.services.sheet_metal.dfm.rule_registry import register_rule
from app.services.sheet_metal.dfm.rule_result import (
    RuleDefinition,
    RuleEvaluationResult,
    evaluate_numeric_threshold,
)


@register_rule("SM-FLG-01")
def eval_min_flange_height(ctx: SheetMetalRuleContext, rule: RuleDefinition) -> list[RuleEvaluationResult]:
    mult = rule.threshold.get("height_thickness_multiplier")
    req = (
        round(float(mult) * ctx.thickness_mm + (ctx.bend_radius_mm or 0.0), 2)
        if (mult is not None and ctx.thickness_mm is not None and ctx.bend_radius_mm is not None)
        else None
    )
    items = [f for f in ctx.flanges if f.get("height_mm") is not None]
    if not items:
        return [
            evaluate_numeric_threshold(
                rule=rule,
                feature_id="flange-height",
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
            feature_id=str(f.get("feature_id", f"flange-{idx+1}")),
            actual=float(f["height_mm"]),
            threshold=req,
            unit="mm",
            evidence=list(f.get("evidence", [])),
            measurement_source=str(f.get("source", "geometry")),
            calibrated=ctx.thickness_calibrated,
            recommended_correction=f"Increase flange height to >= {req} mm for press-brake die support.",
            bbox=f.get("bbox"),
            page_number=int(f.get("page_number", 1)),
        )
        for idx, f in enumerate(items)
    ]


@register_rule("SM-FLG-02")
def eval_flange_clearance(ctx: SheetMetalRuleContext, rule: RuleDefinition) -> list[RuleEvaluationResult]:
    mult = rule.threshold.get("clearance_thickness_multiplier")
    req = round(float(mult) * ctx.thickness_mm, 2) if (mult is not None and ctx.thickness_mm is not None) else None
    if len(ctx.flanges) < 2:
        return [
            evaluate_numeric_threshold(
                rule=rule,
                feature_id="flange-clearance",
                actual=None,
                threshold=req,
                unit="mm",
                evidence=["Fewer than 2 flanges with 2D/3D bounds."],
                measurement_source="none",
                calibrated=ctx.thickness_calibrated,
            )
        ]
    results: list[RuleEvaluationResult] = []
    for i in range(len(ctx.flanges)):
        for j in range(i + 1, len(ctx.flanges)):
            f1, f2 = ctx.flanges[i], ctx.flanges[j]
            overlap = pairwise_overlap_area_mm2(f1, f2)
            clr = 0.0 if overlap > 0 else pairwise_edge_ligament_mm(f1, f2)
            if clr is None:
                continue
            fid = f"{f1.get('feature_id', f'flange-{i+1}')}->{f2.get('feature_id', f'flange-{j+1}')}"
            results.append(
                evaluate_numeric_threshold(
                    rule=rule,
                    feature_id=fid,
                    actual=clr,
                    threshold=req,
                    unit="mm",
                    evidence=[f"Flange pair {fid} clearance={clr} mm"],
                    measurement_source="shapely_2d",
                    calibrated=ctx.thickness_calibrated,
                    recommended_correction=f"Increase flange-to-flange clearance to >= {req} mm.",
                    bbox=f1.get("bbox"),
                    page_number=int(f1.get("page_number", 1)),
                )
            )
    return results or [
        evaluate_numeric_threshold(
            rule=rule,
            feature_id="flange-clearance",
            actual=None,
            threshold=req,
            unit="mm",
            evidence=[],
            measurement_source="none",
        )
    ]
