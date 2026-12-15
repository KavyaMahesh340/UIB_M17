from __future__ import annotations

import re
from typing import Any

from app.services.sheet_metal.dfm.rule_context import SheetMetalRuleContext
from app.services.sheet_metal.dfm.rule_registry import get_rule_evaluator
from app.services.sheet_metal.dfm.rule_result import (
    RuleDefinition,
    RuleEvaluationResult,
    evaluate_numeric_threshold,
)


def _is_rule_applicable(ctx: SheetMetalRuleContext, rule: RuleDefinition) -> tuple[bool, str]:
    if not rule.is_active:
        return False, "Rule disabled by tenant configuration."

    if "*" not in rule.material_applicability:
        mat = (ctx.material_category or ctx.material or "").lower()
        if mat and not any(m.lower() in mat for m in rule.material_applicability):
            return False, f"Material '{mat}' outside applicability {rule.material_applicability}."

    if rule.thickness_applicability and ctx.thickness_mm is not None:
        min_t = rule.thickness_applicability.get("min_mm")
        max_t = rule.thickness_applicability.get("max_mm")
        if min_t is not None and ctx.thickness_mm < min_t:
            return False, f"Thickness {ctx.thickness_mm} mm < min {min_t} mm."
        if max_t is not None and ctx.thickness_mm > max_t:
            return False, f"Thickness {ctx.thickness_mm} mm > max {max_t} mm."

    if "*" not in rule.machine_applicability:
        m_name = ctx.machine.machine_name.lower()
        if not any(m.lower() in m_name for m in rule.machine_applicability):
            return False, f"Machine '{ctx.machine.machine_name}' outside applicability {rule.machine_applicability}."

    return True, ""


def _metric_values(ctx: SheetMetalRuleContext, metric: str) -> list[tuple[str, float | None, dict[str, Any], str, bool]]:
    """Return (feature_id, value, bbox, source, calibrated) for a named metric."""
    m = metric.strip().lower()
    calibrated_scale = ctx.thickness_calibrated or ctx.scale_source == "ocr_calibrated" or ctx.mcp_connected
    if m in ("thickness_mm", "sheet_thickness_mm"):
        return [("sheet", ctx.thickness_mm, {}, "context", ctx.thickness_calibrated)]
    if m in ("bend_radius_mm", "min_bend_radius_mm"):
        if ctx.bends:
            return [(str(b.get("feature_id", "bend")), b.get("bend_radius_mm", ctx.bend_radius_mm), b.get("bbox", {}), str(b.get("source", "ocr")), True) for b in ctx.bends]
        return [("bend", ctx.bend_radius_mm, {}, "context", ctx.bend_radius_mm is not None)]
    if m in ("hole_count",):
        return [("drawing", float(len(ctx.holes)), {}, "geometry", True)]
    if m in ("min_hole_diameter_mm", "hole_diameter_mm"):
        if not ctx.holes:
            return [("hole-none", None, {}, "none", calibrated_scale)]
        return [(str(h.get("feature_id", "hole")), h.get("diameter_mm"), h.get("bbox", {}), str(h.get("source", "geometry")), bool(h.get("calibrated", calibrated_scale))) for h in ctx.holes]
    if m in ("min_edge_clearance_mm", "hole_edge_clearance_mm", "edge_clearance_mm"):
        vals = [(str(h.get("feature_id", "hole")), h.get("edge_clearance_mm"), h.get("bbox", {}), str(h.get("source", "geometry")), bool(h.get("calibrated", calibrated_scale))) for h in ctx.holes if h.get("edge_clearance_mm") is not None]
        return vals or [("hole-edge", None, {}, "none", calibrated_scale)]
    if m in ("min_bend_clearance_mm", "hole_bend_clearance_mm", "bend_clearance_mm"):
        vals = [(str(h.get("feature_id", "hole")), h.get("bend_clearance_mm"), h.get("bbox", {}), str(h.get("source", "geometry")), bool(h.get("calibrated", calibrated_scale))) for h in ctx.holes if h.get("bend_clearance_mm") is not None]
        return vals or [("hole-bend", None, {}, "none", calibrated_scale)]
    if m in ("max_part_width_mm", "part_width_mm"):
        widths = [float(b.get("width_mm", 0)) for b in ctx.part_bounds_mm if b.get("width_mm") is not None]
        return [("part", max(widths) if widths else None, {}, "geometry", calibrated_scale)]
    if m in ("max_part_height_mm", "part_height_mm"):
        heights = [float(b.get("height_mm", 0)) for b in ctx.part_bounds_mm if b.get("height_mm") is not None]
        return [("part", max(heights) if heights else None, {}, "geometry", calibrated_scale)]
    return [("drawing", None, {}, "unknown_metric", False)]


def _evaluate_generic_rule(ctx: SheetMetalRuleContext, rule: RuleDefinition) -> list[RuleEvaluationResult]:
    """
    Evaluate a client-added custom rule that has no registered evaluator.
    Supported threshold schemas:
      - {metric, operator, value, unit?}                 numeric check against context/geometry
      - {keyword_present: "..."} / {keyword_absent: "..."} OCR/text presence check
      - {ocr_pattern: "...", operator, value, unit?}     numeric capture from OCR text
    """
    th = rule.threshold or {}

    # Keyword presence/absence rule
    if "keyword_present" in th or "keyword_absent" in th:
        text_blob = "\n".join(ctx.ocr_texts).upper()
        if "keyword_present" in th:
            kw = str(th["keyword_present"]).strip()
            ok = kw.upper() in text_blob
            verdict = "PASS" if ok else "FAIL"
            explanation = (
                f"{rule.rule_id} PASSED: required keyword '{kw}' found in drawing text."
                if ok else f"{rule.rule_id} FAILED: required keyword '{kw}' not found in drawing text."
            )
            return [RuleEvaluationResult(
                rule_id=rule.rule_id, rule_name=rule.rule_name, category=rule.category or "custom",
                feature_id="drawing", expected_value=f"text contains '{kw}'", actual_value=kw if ok else None,
                unit="text", applicable_threshold=kw, evidence=[kw] if ok else [],
                measurement_source="ocr_text", uncertainty=[],
                explanation=explanation,
                recommended_correction="" if ok else f"Add '{kw}' to the drawing notes/title block as required.",
                verdict=verdict, severity=rule.severity if not ok else "review",
            )]
        kw = str(th["keyword_absent"]).strip()
        ok = kw.upper() not in text_blob
        verdict = "PASS" if ok else "FAIL"
        explanation = (
            f"{rule.rule_id} PASSED: forbidden keyword '{kw}' not present."
            if ok else f"{rule.rule_id} FAILED: forbidden keyword '{kw}' found in drawing text."
        )
        return [RuleEvaluationResult(
            rule_id=rule.rule_id, rule_name=rule.rule_name, category=rule.category or "custom",
            feature_id="drawing", expected_value=f"text does not contain '{kw}'", actual_value=kw if not ok else None,
            unit="text", applicable_threshold=kw, evidence=[kw] if not ok else [],
            measurement_source="ocr_text", uncertainty=[],
            explanation=explanation,
            recommended_correction="" if ok else f"Remove or replace forbidden keyword '{kw}'.",
            verdict=verdict, severity=rule.severity if not ok else "review",
        )]

    # OCR regex numeric rule
    if "ocr_pattern" in th and "value" in th:
        pattern = str(th["ocr_pattern"])
        op = str(th.get("operator", rule.comparison_operator or ">="))
        try:
            threshold_val = float(th["value"])
        except Exception:
            threshold_val = None
        unit = str(th.get("unit", rule.measurement_unit or ""))
        match_val: float | None = None
        evidence: list[str] = []
        for txt in ctx.ocr_texts:
            m = re.search(pattern, txt, re.I)
            if m:
                grp = m.group(1) if m.groups() else m.group(0)
                try:
                    match_val = float(str(grp).replace(",", "."))
                    evidence = [txt]
                    break
                except Exception:
                    continue
        generic_rule = RuleDefinition(**{**rule.model_dump(), "comparison_operator": op})  # type: ignore[arg-type]
        return [evaluate_numeric_threshold(
            rule=generic_rule, feature_id="ocr-pattern", actual=match_val, threshold=threshold_val,
            unit=unit, evidence=evidence, measurement_source="ocr_text",
            uncertainty=[] if match_val is not None else [f"No OCR match for pattern '{pattern}'."],
            calibrated=match_val is not None,
            recommended_correction=str(th.get("recommendation") or f"Ensure value satisfies {op} {threshold_val} {unit}."),
        )]

    # Generic numeric metric rule
    metric = th.get("metric")
    if metric and "value" in th:
        op = str(th.get("operator", rule.comparison_operator or ">="))
        try:
            threshold_val = float(th["value"])
        except Exception:
            threshold_val = None
        unit = str(th.get("unit", rule.measurement_unit or "mm"))
        values = _metric_values(ctx, str(metric))
        # If metric is a "min_*" check, evaluate the worst case (minimum); for "max_*" evaluate maximum; else all.
        metric_l = str(metric).lower()
        if metric_l.startswith("min_") and any(v[1] is not None for v in values):
            values = [min([v for v in values if v[1] is not None], key=lambda x: float(x[1]))]
        elif metric_l.startswith("max_") and any(v[1] is not None for v in values):
            values = [max([v for v in values if v[1] is not None], key=lambda x: float(x[1]))]
        results: list[RuleEvaluationResult] = []
        for fid, actual, bbox, source, calibrated in values:
            generic_rule = RuleDefinition(**{**rule.model_dump(), "comparison_operator": op})  # type: ignore[arg-type]
            results.append(evaluate_numeric_threshold(
                rule=generic_rule,
                feature_id=fid,
                actual=actual,
                threshold=threshold_val,
                unit=unit,
                evidence=[f"{metric}={actual}"],
                measurement_source=source,
                calibrated=calibrated,
                recommended_correction=str(th.get("recommendation") or f"Adjust {metric} to satisfy {op} {threshold_val} {unit}."),
                bbox=bbox if isinstance(bbox, dict) else {},
                page_number=int((bbox or {}).get("page_number", 1)) if isinstance(bbox, dict) else 1,
            ))
        return results

    # Fallback: cannot evaluate without a known evaluator or supported threshold schema
    return [RuleEvaluationResult(
        rule_id=rule.rule_id,
        rule_name=rule.rule_name,
        category=rule.category or "custom",
        feature_id="drawing",
        expected_value=rule.formula or "Supported threshold schema (metric/operator/value, keyword_present, or ocr_pattern)",
        actual_value=None,
        unit=rule.measurement_unit or "",
        applicable_threshold=None,
        evidence=[],
        measurement_source="rule_executor",
        uncertainty=["No Python evaluator registered for this rule_code and threshold schema is not generic-evaluable."],
        explanation=(
            f"{rule.rule_id} is NOT_EVALUABLE: no registered evaluator. "
            "Provide thresholds like {\"metric\":\"min_hole_diameter_mm\",\"operator\":\">=\",\"value\":2.0} "
            "or {\"keyword_present\":\"DEBURR\"} to make it auto-evaluable."
        ),
        recommended_correction="Register a Python evaluator for this rule_code or use a supported generic threshold schema.",
        verdict="NOT_EVALUABLE",
        severity=rule.severity,
    )]


def execute_rules(
    ctx: SheetMetalRuleContext,
    rules: list[RuleDefinition],
) -> list[RuleEvaluationResult]:
    """Execute all active, applicable rules and return deterministic 4-state verdicts."""
    results: list[RuleEvaluationResult] = []
    for rule in rules:
        applicable, skip_reason = _is_rule_applicable(ctx, rule)
        if not applicable:
            if not rule.is_active:
                continue
            results.append(
                RuleEvaluationResult(
                    rule_id=rule.rule_id,
                    rule_name=rule.rule_name,
                    category=rule.category,
                    feature_id="drawing",
                    expected_value=rule.formula,
                    actual_value=None,
                    unit=rule.measurement_unit,
                    applicable_threshold=None,
                    evidence=[],
                    measurement_source="applicability_filter",
                    uncertainty=[skip_reason],
                    explanation=f"{rule.rule_id} skipped: {skip_reason}",
                    verdict="NOT_EVALUABLE",
                    severity="review",
                )
            )
            continue

        evaluator = get_rule_evaluator(rule.rule_id)
        if evaluator is None:
            # Fallback for client-added custom rules: try generic threshold evaluation
            results.extend(_evaluate_generic_rule(ctx, rule))
            continue

        results.extend(evaluator(ctx, rule))
    return results
