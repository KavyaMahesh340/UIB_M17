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


@register_rule("SM-CUT-01")
def eval_cutout_to_edge(ctx: SheetMetalRuleContext, rule: RuleDefinition) -> list[RuleEvaluationResult]:
    mult = rule.threshold.get("thickness_multiplier")
    req = round(float(mult) * ctx.thickness_mm, 2) if (mult is not None and ctx.thickness_mm is not None) else None
    items = [c for c in ctx.cutouts if c.get("edge_clearance_mm") is not None]
    if not items:
        return [
            evaluate_numeric_threshold(
                rule=rule,
                feature_id="cutout-edge",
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
            feature_id=str(c.get("feature_id", f"cutout-{idx+1}")),
            actual=float(c["edge_clearance_mm"]),
            threshold=req,
            unit="mm",
            evidence=list(c.get("evidence", [])),
            measurement_source=str(c.get("source", "shapely_2d")),
            calibrated=ctx.thickness_calibrated,
            recommended_correction=f"Maintain >= {req} mm between cutout and part edge.",
            bbox=c.get("bbox"),
            page_number=int(c.get("page_number", 1)),
        )
        for idx, c in enumerate(items)
    ]


@register_rule("SM-CUT-02")
def eval_cutout_to_bend(ctx: SheetMetalRuleContext, rule: RuleDefinition) -> list[RuleEvaluationResult]:
    mult = rule.threshold.get("thickness_multiplier")
    include_r = bool(rule.threshold.get("include_bend_radius", True))
    req = None
    if mult is not None and ctx.thickness_mm is not None and (not include_r or ctx.bend_radius_mm is not None):
        req = round(float(mult) * ctx.thickness_mm + (ctx.bend_radius_mm or 0.0 if include_r else 0.0), 2)
    items = [c for c in ctx.cutouts if c.get("bend_clearance_mm") is not None]
    if not items:
        return [
            evaluate_numeric_threshold(
                rule=rule,
                feature_id="cutout-bend",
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
            feature_id=str(c.get("feature_id", f"cutout-{idx+1}")),
            actual=float(c["bend_clearance_mm"]),
            threshold=req,
            unit="mm",
            evidence=list(c.get("evidence", [])),
            measurement_source=str(c.get("source", "shapely_2d")),
            calibrated=ctx.thickness_calibrated,
            recommended_correction=f"Shift cutout >= {req} mm from bend line to avoid flange distortion.",
            bbox=c.get("bbox"),
            page_number=int(c.get("page_number", 1)),
        )
        for idx, c in enumerate(items)
    ]


@register_rule("SM-CUT-03")
def eval_cutout_to_cutout_ligament(ctx: SheetMetalRuleContext, rule: RuleDefinition) -> list[RuleEvaluationResult]:
    mult = rule.threshold.get("ligament_thickness_multiplier")
    req = round(float(mult) * ctx.thickness_mm, 2) if (mult is not None and ctx.thickness_mm is not None) else None
    if len(ctx.cutouts) < 2:
        return [
            evaluate_numeric_threshold(
                rule=rule,
                feature_id="cutout-ligament",
                actual=None,
                threshold=req,
                unit="mm",
                evidence=["Fewer than 2 cutouts detected."],
                measurement_source="shapely_2d",
                calibrated=ctx.thickness_calibrated,
            )
        ]
    results: list[RuleEvaluationResult] = []
    for i in range(len(ctx.cutouts)):
        for j in range(i + 1, len(ctx.cutouts)):
            c1, c2 = ctx.cutouts[i], ctx.cutouts[j]
            overlap = pairwise_overlap_area_mm2(c1, c2)
            b1 = c1.get("bbox_mm") or {}
            b2 = c2.get("bbox_mm") or {}
            min_area = min(float(b1.get("w", 0)) * float(b1.get("h", 0)), float(b2.get("w", 0)) * float(b2.get("h", 0)))
            # Ignore strictly nested orthographic view projections
            if min_area > 0 and abs(overlap - min_area) <= 1.0:
                continue
            lig = 0.0 if overlap > 0 else pairwise_edge_ligament_mm(c1, c2)
            fid = f"{c1.get('feature_id', f'cutout-{i+1}')}->{c2.get('feature_id', f'cutout-{j+1}')}"
            results.append(
                evaluate_numeric_threshold(
                    rule=rule,
                    feature_id=fid,
                    actual=lig,
                    threshold=req,
                    unit="mm",
                    evidence=[f"Cutout pair {fid} ligament={lig} mm, overlap={overlap} mm2"],
                    measurement_source="shapely_2d",
                    calibrated=ctx.thickness_calibrated,
                    recommended_correction=f"Separate cutouts by at least {req} mm to prevent web tearing.",
                    bbox=c1.get("bbox"),
                    page_number=int(c1.get("page_number", 1)),
                )
            )
    return results
