from __future__ import annotations

from app.services.sheet_metal.dfm.rule_context import SheetMetalRuleContext
from app.services.sheet_metal.dfm.rule_registry import register_rule
from app.services.sheet_metal.dfm.rule_result import RuleDefinition, RuleEvaluationResult


@register_rule("SM-MAT-01")
def eval_material_and_thickness(ctx: SheetMetalRuleContext, rule: RuleDefinition) -> list[RuleEvaluationResult]:
    has_mat = bool(ctx.material and ctx.material.strip())
    has_thk = ctx.thickness_mm is not None and ctx.thickness_mm > 0 and ctx.thickness_calibrated

    if ctx.material_conflict or ctx.thickness_conflict:
        return [
            RuleEvaluationResult(
                rule_id=rule.rule_id,
                rule_name=rule.rule_name,
                category=rule.category,
                feature_id="material-thickness",
                expected_value="Consistent material and thickness specification",
                actual_value=f"{ctx.material or '?'} / {ctx.thickness_mm or '?'} mm",
                unit="mm",
                applicable_threshold="Non-conflicting",
                evidence=ctx.conflicts,
                measurement_source="ocr+mcp",
                uncertainty=ctx.conflicts,
                explanation="SM-MAT-01 REVIEW: conflicting material or thickness values detected across sources.",
                recommended_correction="Resolve contradictory material/thickness callouts in title block and notes.",
                verdict="REVIEW",
                severity="review",
            )
        ]

    if not has_mat or not has_thk:
        missing = []
        if not has_mat:
            missing.append("material specification")
        if not has_thk:
            missing.append("calibrated sheet thickness")
        return [
            RuleEvaluationResult(
                rule_id=rule.rule_id,
                rule_name=rule.rule_name,
                category=rule.category,
                feature_id="material-thickness",
                expected_value="Material + calibrated thickness",
                actual_value=ctx.thickness_mm,
                unit="mm",
                applicable_threshold="Present",
                evidence=[f"Missing: {', '.join(missing)}"],
                measurement_source="ocr",
                uncertainty=[f"Missing {', '.join(missing)}."],
                explanation=f"SM-MAT-01 NOT_EVALUABLE: missing {', '.join(missing)}.",
                recommended_correction="Specify sheet material and thickness (e.g. MATERIAL: CRCA, THK: 2.0 MM).",
                verdict="NOT_EVALUABLE",
                severity=rule.severity,
            )
        ]

    return [
        RuleEvaluationResult(
            rule_id=rule.rule_id,
            rule_name=rule.rule_name,
            category=rule.category,
            feature_id="material-thickness",
            expected_value="Material + calibrated thickness",
            actual_value=f"{ctx.material} ({ctx.thickness_mm} mm)",
            unit="mm",
            applicable_threshold="Present",
            evidence=[f"Material: {ctx.material}", f"Thickness: {ctx.thickness_mm} mm"],
            measurement_source="mcp" if ctx.mcp_connected else "ocr",
            explanation=f"SM-MAT-01 PASSED: verified {ctx.material} at {ctx.thickness_mm} mm.",
            verdict="PASS",
            severity=rule.severity,
        )
    ]


@register_rule("SM-MAT-02")
def eval_material_compatibility(ctx: SheetMetalRuleContext, rule: RuleDefinition) -> list[RuleEvaluationResult]:
    if not ctx.material:
        return [
            RuleEvaluationResult(
                rule_id=rule.rule_id,
                rule_name=rule.rule_name,
                category=rule.category,
                feature_id="material-compat",
                expected_value="Supported sheet-metal alloy",
                actual_value=None,
                unit="text",
                applicable_threshold="Supported alloy list",
                evidence=[],
                measurement_source="none",
                uncertainty=["Material not specified."],
                explanation="SM-MAT-02 NOT_EVALUABLE: material specification missing.",
                recommended_correction="Specify a formable sheet-metal alloy.",
                verdict="NOT_EVALUABLE",
                severity=rule.severity,
            )
        ]

    supported = [str(k).upper() for k in rule.threshold.get("supported_keywords", [])]
    if not supported:
        return [
            RuleEvaluationResult(
                rule_id=rule.rule_id,
                rule_name=rule.rule_name,
                category=rule.category,
                feature_id="material-compat",
                expected_value="Configured supported alloy list",
                actual_value=ctx.material,
                unit="text",
                applicable_threshold=None,
                evidence=[ctx.material],
                measurement_source="rule_config",
                uncertainty=["Rule threshold 'supported_keywords' is missing."],
                explanation="SM-MAT-02 NOT_EVALUABLE: supported material keywords not configured.",
                verdict="NOT_EVALUABLE",
                severity=rule.severity,
            )
        ]

    mat_u = ctx.material.upper()
    matched = any(kw in mat_u for kw in supported)
    return [
        RuleEvaluationResult(
            rule_id=rule.rule_id,
            rule_name=rule.rule_name,
            category=rule.category,
            feature_id="material-compat",
            expected_value="Sheet-metal formable alloy",
            actual_value=ctx.material,
            unit="text",
            applicable_threshold=", ".join(supported[:6]) + "...",
            evidence=[f"Material='{ctx.material}'"],
            measurement_source="ocr",
            explanation=(
                f"SM-MAT-02 PASSED: '{ctx.material}' is compatible with sheet-metal forming."
                if matched
                else f"SM-MAT-02 FAILED: '{ctx.material}' is not in supported sheet-metal alloy list."
            ),
            recommended_correction="" if matched else "Verify sheet-metal bending/laser compatibility for this material.",
            verdict="PASS" if matched else "FAIL",
            severity=rule.severity,
        )
    ]
