from __future__ import annotations

from app.services.sheet_metal.dfm.clearance_rules import pairwise_edge_ligament_mm
from app.services.sheet_metal.dfm.rule_context import SheetMetalRuleContext
from app.services.sheet_metal.dfm.rule_registry import register_rule
from app.services.sheet_metal.dfm.rule_result import (
    RuleDefinition,
    RuleEvaluationResult,
    evaluate_numeric_threshold,
)


@register_rule("SM-HOLE-01")
def eval_min_hole_diameter(ctx: SheetMetalRuleContext, rule: RuleDefinition) -> list[RuleEvaluationResult]:
    min_d = rule.threshold.get("min_hole_diameter_mm")
    min_d_val = float(min_d) if min_d is not None else None
    if not ctx.holes:
        return [
            evaluate_numeric_threshold(
                rule=rule,
                feature_id="hole-none",
                actual=None,
                threshold=min_d_val,
                unit="mm",
                evidence=[],
                measurement_source="none",
            )
        ]
    return [
        evaluate_numeric_threshold(
            rule=rule,
            feature_id=str(h.get("feature_id", f"hole-{idx+1}")),
            actual=h.get("diameter_mm"),
            threshold=min_d_val,
            unit="mm",
            evidence=list(h.get("evidence", [])),
            measurement_source=str(h.get("source", "geometry")),
            calibrated=bool(h.get("calibrated", ctx.scale_source == "ocr_calibrated" or ctx.mcp_connected)),
            recommended_correction=f"Increase hole diameter to >= {min_d_val} mm.",
            bbox=h.get("bbox"),
            page_number=int(h.get("page_number", 1)),
        )
        for idx, h in enumerate(ctx.holes)
    ]


@register_rule("SM-HOLE-02")
def eval_hole_to_thickness_ratio(ctx: SheetMetalRuleContext, rule: RuleDefinition) -> list[RuleEvaluationResult]:
    ratio = rule.threshold.get("min_diameter_thickness_ratio")
    req = round(float(ratio) * ctx.thickness_mm, 2) if (ratio is not None and ctx.thickness_mm is not None) else None
    if not ctx.holes:
        return [
            evaluate_numeric_threshold(
                rule=rule,
                feature_id="hole-thickness",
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
            feature_id=str(h.get("feature_id", f"hole-{idx+1}")),
            actual=h.get("diameter_mm"),
            threshold=req,
            unit="mm",
            evidence=list(h.get("evidence", [])),
            measurement_source=str(h.get("source", "geometry")),
            has_conflict=ctx.thickness_conflict,
            calibrated=ctx.thickness_calibrated and bool(h.get("calibrated", ctx.scale_source == "ocr_calibrated" or ctx.mcp_connected)),
            recommended_correction=f"Increase hole diameter to >= {req} mm (>= {ratio}x thickness) or laser-cut instead of punching.",
            bbox=h.get("bbox"),
            page_number=int(h.get("page_number", 1)),
        )
        for idx, h in enumerate(ctx.holes)
    ]


@register_rule("SM-01")
def eval_hole_to_edge(ctx: SheetMetalRuleContext, rule: RuleDefinition) -> list[RuleEvaluationResult]:
    mult = rule.threshold.get("thickness_multiplier")
    req = round(float(mult) * ctx.thickness_mm, 2) if (mult is not None and ctx.thickness_mm is not None) else None
    holes_with_edge = [h for h in ctx.holes if h.get("edge_clearance_mm") is not None]
    if not holes_with_edge:
        return [
            evaluate_numeric_threshold(
                rule=rule,
                feature_id="hole-edge",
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
            feature_id=str(h.get("feature_id", f"hole-{idx+1}")),
            actual=float(h["edge_clearance_mm"]),
            threshold=req,
            unit="mm",
            evidence=list(h.get("evidence", [])),
            measurement_source=str(h.get("source", "shapely_2d")),
            has_conflict=ctx.thickness_conflict,
            calibrated=ctx.thickness_calibrated and bool(h.get("calibrated", ctx.scale_source == "ocr_calibrated" or ctx.mcp_connected)),
            recommended_correction=f"Shift hole inward so edge clearance >= {req} mm to prevent edge bulging.",
            bbox=h.get("bbox"),
            page_number=int(h.get("page_number", 1)),
        )
        for idx, h in enumerate(holes_with_edge)
    ]


@register_rule("SM-02")
def eval_hole_to_bend(ctx: SheetMetalRuleContext, rule: RuleDefinition) -> list[RuleEvaluationResult]:
    mult = rule.threshold.get("thickness_multiplier")
    include_r = bool(rule.threshold.get("include_bend_radius", True))
    req: float | None = None
    if mult is not None and ctx.thickness_mm is not None:
        if include_r and ctx.bend_radius_mm is None:
            req = None
        else:
            req = round(float(mult) * ctx.thickness_mm + (ctx.bend_radius_mm or 0.0 if include_r else 0.0), 2)

    holes_with_bend = [h for h in ctx.holes if h.get("bend_clearance_mm") is not None]
    if not holes_with_bend:
        return [
            evaluate_numeric_threshold(
                rule=rule,
                feature_id="hole-bend",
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
            feature_id=str(h.get("feature_id", f"hole-{idx+1}")),
            actual=float(h["bend_clearance_mm"]),
            threshold=req,
            unit="mm",
            evidence=list(h.get("evidence", [])),
            measurement_source=str(h.get("source", "shapely_2d")),
            has_conflict=ctx.thickness_conflict or ctx.bend_radius_conflict,
            calibrated=ctx.thickness_calibrated and bool(h.get("calibrated", ctx.scale_source == "ocr_calibrated" or ctx.mcp_connected)),
            recommended_correction=f"Move hole >= {req} mm from bend line or convert to a relief slot to prevent ovality.",
            bbox=h.get("bbox"),
            page_number=int(h.get("page_number", 1)),
        )
        for idx, h in enumerate(holes_with_bend)
    ]


@register_rule("SM-HOLE-03")
def eval_hole_to_hole_spacing(ctx: SheetMetalRuleContext, rule: RuleDefinition) -> list[RuleEvaluationResult]:
    mult = rule.threshold.get("ligament_thickness_multiplier")
    req = round(float(mult) * ctx.thickness_mm, 2) if (mult is not None and ctx.thickness_mm is not None) else None
    if len(ctx.holes) < 2:
        return [
            evaluate_numeric_threshold(
                rule=rule,
                feature_id="hole-spacing",
                actual=None,
                threshold=req,
                unit="mm",
                evidence=["Fewer than 2 holes detected."],
                measurement_source="shapely_2d",
                calibrated=ctx.thickness_calibrated,
            )
        ]

    results: list[RuleEvaluationResult] = []
    for i in range(len(ctx.holes)):
        for j in range(i + 1, len(ctx.holes)):
            h1, h2 = ctx.holes[i], ctx.holes[j]
            if int(h1.get("page_number", 1)) != int(h2.get("page_number", 1)):
                continue
            lig = pairwise_edge_ligament_mm(h1, h2)
            if lig is None:
                continue
            fid = f"{h1.get('feature_id', f'hole-{i+1}')}->{h2.get('feature_id', f'hole-{j+1}')}"
            results.append(
                evaluate_numeric_threshold(
                    rule=rule,
                    feature_id=fid,
                    actual=lig,
                    threshold=req,
                    unit="mm",
                    evidence=[f"Hole pair {fid} ligament={lig} mm"],
                    measurement_source="shapely_2d",
                    calibrated=ctx.thickness_calibrated and (ctx.scale_source == "ocr_calibrated" or ctx.mcp_connected),
                    recommended_correction=f"Increase hole-to-hole web ligament to >= {req} mm.",
                    bbox=h1.get("bbox"),
                    page_number=int(h1.get("page_number", 1)),
                )
            )
    return results or [
        evaluate_numeric_threshold(
            rule=rule,
            feature_id="hole-spacing",
            actual=None,
            threshold=req,
            unit="mm",
            evidence=[],
            measurement_source="shapely_2d",
        )
    ]


@register_rule("SM-HOLE-04")
def eval_hole_pattern_consistency(ctx: SheetMetalRuleContext, rule: RuleDefinition) -> list[RuleEvaluationResult]:
    max_spread = rule.threshold.get("max_diameter_spread_mm")
    max_spread_val = float(max_spread) if max_spread is not None else None
    diams = [float(h["diameter_mm"]) for h in ctx.holes if h.get("diameter_mm") is not None]
    if len(diams) < 2:
        return [
            evaluate_numeric_threshold(
                rule=rule,
                feature_id="hole-pattern",
                actual=None,
                threshold=max_spread_val,
                unit="mm",
                evidence=["Fewer than 2 holes for pattern consistency check."],
                measurement_source="geometry",
            )
        ]
    spread = round(max(diams) - min(diams), 3)
    return [
        evaluate_numeric_threshold(
            rule=rule,
            feature_id="hole-pattern",
            actual=spread,
            threshold=max_spread_val,
            unit="mm",
            evidence=[f"Hole diameters (mm): {diams[:8]}"],
            measurement_source="geometry",
            calibrated=ctx.scale_source == "ocr_calibrated" or ctx.mcp_connected,
            recommended_correction="Standardize mounting hole diameters to reduce punch tool changes.",
        )
    ]
