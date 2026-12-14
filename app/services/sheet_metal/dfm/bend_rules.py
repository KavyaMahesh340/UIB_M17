from __future__ import annotations

from app.services.sheet_metal.dfm.rule_context import SheetMetalRuleContext
from app.services.sheet_metal.dfm.rule_registry import register_rule
from app.services.sheet_metal.dfm.rule_result import (
    RuleDefinition,
    RuleEvaluationResult,
    evaluate_numeric_threshold,
)


_MATERIAL_BEND_FACTORS: list[tuple[tuple[str, ...], str, float]] = [
    (("6061", "7075", "aluminum_hard"), "aluminum_hard", 1.5),
    (("5052", "3003", "al", "aluminum", "aluminium"), "aluminum_soft", 1.0),
    (("304", "316", "ss", "stainless"), "stainless_steel", 1.0),
    (("crca", "s235", "s355", "mild steel", "gi", "steel"), "mild_steel", 0.8),
]


def _resolve_material_bend_factor(ctx: SheetMetalRuleContext, rule: RuleDefinition) -> float | None:
    mat = (ctx.material_category or ctx.material or "").lower()
    if not mat:
        return None
    for keywords, key, default_factor in _MATERIAL_BEND_FACTORS:
        if any(kw in mat for kw in keywords):
            val = rule.threshold.get(key, default_factor)
            return float(val) if val is not None else None
    return None


@register_rule("SM-BEND-01")
def eval_min_inside_bend_radius(ctx: SheetMetalRuleContext, rule: RuleDefinition) -> list[RuleEvaluationResult]:
    min_r = rule.threshold.get("min_inside_radius_mm")
    min_r_val = float(min_r) if min_r is not None else None
    bends = ctx.bends or ([{"feature_id": "bend-1", "bend_radius_mm": ctx.bend_radius_mm, "source": "ocr"}] if ctx.bend_radius_mm is not None else [])
    if not bends:
        return [
            evaluate_numeric_threshold(
                rule=rule,
                feature_id="bend-missing",
                actual=None,
                threshold=min_r_val,
                unit="mm",
                evidence=[],
                measurement_source="none",
                calibrated=ctx.thickness_calibrated,
            )
        ]

    return [
        evaluate_numeric_threshold(
            rule=rule,
            feature_id=str(b.get("feature_id", f"bend-{idx+1}")),
            actual=b.get("bend_radius_mm", ctx.bend_radius_mm),
            threshold=min_r_val,
            unit="mm",
            evidence=list(b.get("evidence", [])),
            measurement_source=str(b.get("source", "ocr")),
            has_conflict=ctx.bend_radius_conflict,
            calibrated=True if b.get("bend_radius_mm") is not None else False,
            recommended_correction=f"Increase inside bend radius to >= {min_r_val} mm.",
            bbox=b.get("bbox"),
            page_number=int(b.get("page_number", 1)),
        )
        for idx, b in enumerate(bends)
    ]


@register_rule("SM-BEND-02")
def eval_bend_radius_to_thickness_ratio(ctx: SheetMetalRuleContext, rule: RuleDefinition) -> list[RuleEvaluationResult]:
    min_ratio = rule.threshold.get("min_radius_thickness_ratio")
    min_ratio_val = float(min_ratio) if min_ratio is not None else None
    if ctx.thickness_mm is None or ctx.thickness_mm <= 0 or not ctx.thickness_calibrated:
        return [
            evaluate_numeric_threshold(
                rule=rule,
                feature_id="bend-ratio",
                actual=None,
                threshold=min_ratio_val,
                unit="ratio",
                evidence=[],
                measurement_source="none",
                calibrated=False,
            )
        ]
    bends = ctx.bends or ([{"feature_id": "bend-1", "bend_radius_mm": ctx.bend_radius_mm, "source": "ocr"}] if ctx.bend_radius_mm is not None else [])
    if not bends:
        return [
            evaluate_numeric_threshold(
                rule=rule,
                feature_id="bend-ratio",
                actual=None,
                threshold=min_ratio_val,
                unit="ratio",
                evidence=[],
                measurement_source="none",
            )
        ]
    results: list[RuleEvaluationResult] = []
    for idx, b in enumerate(bends):
        r = b.get("bend_radius_mm", ctx.bend_radius_mm)
        ratio = round(float(r) / ctx.thickness_mm, 3) if r is not None else None
        results.append(
            evaluate_numeric_threshold(
                rule=rule,
                feature_id=str(b.get("feature_id", f"bend-{idx+1}")),
                actual=ratio,
                threshold=min_ratio_val,
                unit="ratio",
                evidence=list(b.get("evidence", [])),
                measurement_source=str(b.get("source", "ocr")),
                has_conflict=ctx.bend_radius_conflict or ctx.thickness_conflict,
                calibrated=ctx.thickness_calibrated,
                recommended_correction=f"Increase bend radius to >= {round((min_ratio_val or 1.0) * ctx.thickness_mm, 2)} mm (R/T >= {min_ratio_val}).",
                bbox=b.get("bbox"),
                page_number=int(b.get("page_number", 1)),
            )
        )
    return results


@register_rule("SM-BEND-03")
def eval_bend_angle(ctx: SheetMetalRuleContext, rule: RuleDefinition) -> list[RuleEvaluationResult]:
    min_a = rule.threshold.get("min_angle_deg")
    max_a = rule.threshold.get("max_angle_deg")
    if min_a is None or max_a is None:
        return [
            evaluate_numeric_threshold(
                rule=rule,
                feature_id="bend-angle",
                actual=None,
                threshold=None,
                unit="deg",
                evidence=[],
                measurement_source="none",
            )
        ]
    bends = [b for b in ctx.bends if b.get("angle_deg") is not None]
    if not bends:
        return [
            evaluate_numeric_threshold(
                rule=rule,
                feature_id="bend-angle",
                actual=None,
                threshold=float(min_a),
                unit="deg",
                evidence=[],
                measurement_source="none",
            )
        ]
    results: list[RuleEvaluationResult] = []
    for idx, b in enumerate(bends):
        ang = float(b["angle_deg"])
        # Evaluate against nearest bound
        if ang > float(max_a):
            temp_rule = rule.model_copy(update={"comparison_operator": "<="})
            results.append(
                evaluate_numeric_threshold(
                    rule=temp_rule,
                    feature_id=str(b.get("feature_id", f"bend-{idx+1}")),
                    actual=ang,
                    threshold=float(max_a),
                    unit="deg",
                    evidence=list(b.get("evidence", [])),
                    measurement_source=str(b.get("source", "ocr")),
                    recommended_correction=f"Keep bend angle within {min_a}°–{max_a}°.",
                    bbox=b.get("bbox"),
                    page_number=int(b.get("page_number", 1)),
                )
            )
        else:
            results.append(
                evaluate_numeric_threshold(
                    rule=rule,
                    feature_id=str(b.get("feature_id", f"bend-{idx+1}")),
                    actual=ang,
                    threshold=float(min_a),
                    unit="deg",
                    evidence=list(b.get("evidence", [])),
                    measurement_source=str(b.get("source", "ocr")),
                    recommended_correction=f"Keep bend angle within {min_a}°–{max_a}°.",
                    bbox=b.get("bbox"),
                    page_number=int(b.get("page_number", 1)),
                )
            )
    return results


@register_rule("SM-BEND-04")
def eval_bend_to_edge_clearance(ctx: SheetMetalRuleContext, rule: RuleDefinition) -> list[RuleEvaluationResult]:
    mult = rule.threshold.get("thickness_multiplier")
    req = round(float(mult) * ctx.thickness_mm, 2) if (mult is not None and ctx.thickness_mm is not None) else None
    bends = [b for b in ctx.bends if b.get("edge_clearance_mm") is not None]
    if not bends:
        return [
            evaluate_numeric_threshold(
                rule=rule,
                feature_id="bend-edge",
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
            feature_id=str(b.get("feature_id", f"bend-{idx+1}")),
            actual=float(b["edge_clearance_mm"]),
            threshold=req,
            unit="mm",
            evidence=list(b.get("evidence", [])),
            measurement_source=str(b.get("source", "shapely_2d")),
            calibrated=ctx.thickness_calibrated,
            recommended_correction=f"Maintain >= {req} mm between bend line and part edge.",
            bbox=b.get("bbox"),
            page_number=int(b.get("page_number", 1)),
        )
        for idx, b in enumerate(bends)
    ]


@register_rule("SM-BEND-05")
def eval_material_bend_constraints(ctx: SheetMetalRuleContext, rule: RuleDefinition) -> list[RuleEvaluationResult]:
    factor = _resolve_material_bend_factor(ctx, rule)
    req = round(factor * ctx.thickness_mm, 2) if (factor is not None and ctx.thickness_mm is not None) else None
    bends = ctx.bends or ([{"feature_id": "bend-1", "bend_radius_mm": ctx.bend_radius_mm, "source": "ocr"}] if ctx.bend_radius_mm is not None else [])
    if not bends or req is None:
        return [
            evaluate_numeric_threshold(
                rule=rule,
                feature_id="bend-material",
                actual=ctx.bend_radius_mm,
                threshold=req,
                unit="mm",
                evidence=[ctx.material or "Material unspecified"],
                measurement_source="material_table",
                has_conflict=ctx.material_conflict,
                calibrated=ctx.thickness_calibrated and factor is not None,
                uncertainty=[] if factor is not None else ["Unsupported or missing material for bend-radius factor."],
            )
        ]
    return [
        evaluate_numeric_threshold(
            rule=rule,
            feature_id=str(b.get("feature_id", f"bend-{idx+1}")),
            actual=b.get("bend_radius_mm", ctx.bend_radius_mm),
            threshold=req,
            unit="mm",
            evidence=[f"Material={ctx.material}"] + list(b.get("evidence", [])),
            measurement_source=str(b.get("source", "ocr")),
            has_conflict=ctx.material_conflict or ctx.bend_radius_conflict,
            calibrated=ctx.thickness_calibrated,
            recommended_correction=f"For {ctx.material}, increase bend radius to >= {req} mm to avoid outer-fiber cracking.",
            bbox=b.get("bbox"),
            page_number=int(b.get("page_number", 1)),
        )
        for idx, b in enumerate(bends)
    ]


@register_rule("SM-BEND-06")
def eval_machine_bend_feasibility(ctx: SheetMetalRuleContext, rule: RuleDefinition) -> list[RuleEvaluationResult]:
    max_len = ctx.machine.press_brake_max_bend_length_mm
    if not ctx.machine.configured or max_len is None:
        return [
            evaluate_numeric_threshold(
                rule=rule,
                feature_id="press-brake",
                actual=None,
                threshold=None,
                unit="mm",
                evidence=[],
                measurement_source="machine_config",
                uncertainty=["Client press-brake machine limits not configured."],
            )
        ]
    bends = [b for b in ctx.bends if b.get("length_mm") is not None]
    if not bends:
        return [
            evaluate_numeric_threshold(
                rule=rule,
                feature_id="press-brake",
                actual=None,
                threshold=max_len,
                unit="mm",
                evidence=[],
                measurement_source="none",
            )
        ]
    return [
        evaluate_numeric_threshold(
            rule=rule,
            feature_id=str(b.get("feature_id", f"bend-{idx+1}")),
            actual=float(b["length_mm"]),
            threshold=max_len,
            unit="mm",
            evidence=list(b.get("evidence", [])),
            measurement_source=str(b.get("source", "geometry")),
            recommended_correction=f"Reduce bend length below {max_len} mm or route to larger press brake.",
            bbox=b.get("bbox"),
            page_number=int(b.get("page_number", 1)),
        )
        for idx, b in enumerate(bends)
    ]
