from __future__ import annotations

from typing import Any, Literal
from pydantic import BaseModel, Field


Verdict = Literal["PASS", "FAIL", "REVIEW", "NOT_EVALUABLE"]
ComparisonOp = Literal[">=", "<=", ">", "<", "==", "present"]


class RuleDefinition(BaseModel):
    rule_id: str
    rule_name: str
    category: str
    description: str
    formula: str
    threshold: dict[str, Any] = Field(default_factory=dict)
    comparison_operator: ComparisonOp = ">="
    measurement_unit: str = "mm"
    material_applicability: list[str] = Field(default_factory=lambda: ["*"])
    thickness_applicability: dict[str, float] = Field(default_factory=dict)
    machine_applicability: list[str] = Field(default_factory=lambda: ["*"])
    severity: Literal["critical", "warning", "review"] = "warning"
    rule_revision: str = "1.0"
    source_reference: str = "M17 Reference Guideline"
    is_active: bool = True
    applicability_conditions: dict[str, Any] = Field(default_factory=dict)
    is_reference_guideline: bool = True
    db_rule_id: str | None = None


class RuleEvaluationResult(BaseModel):
    rule_id: str
    rule_name: str = ""
    category: str = ""
    feature_id: str = "drawing"
    expected_value: str = ""
    actual_value: float | str | None = None
    unit: str = "mm"
    applicable_threshold: float | str | None = None
    evidence: list[str] = Field(default_factory=list)
    measurement_source: str = "unknown"
    uncertainty: list[str] = Field(default_factory=list)
    explanation: str = ""
    recommended_correction: str = ""
    verdict: Verdict = "NOT_EVALUABLE"
    severity: Literal["critical", "warning", "review"] = "warning"
    bbox: dict[str, Any] = Field(default_factory=dict)
    page_number: int = 1


def evaluate_numeric_threshold(
    *,
    rule: RuleDefinition,
    feature_id: str,
    actual: float | None,
    threshold: float | None,
    unit: str,
    evidence: list[str],
    measurement_source: str,
    uncertainty: list[str] | None = None,
    has_conflict: bool = False,
    calibrated: bool = True,
    near_limit_ratio: float = 0.05,
    recommended_correction: str = "",
    bbox: dict[str, Any] | None = None,
    page_number: int = 1,
) -> RuleEvaluationResult:
    """
    Deterministic 4-state verdict evaluator:
    - NOT_EVALUABLE: missing actual value, missing threshold, or uncalibrated measurement.
    - REVIEW: conflicting evidence or measurement within near-limit tolerance band.
    - PASS / FAIL: clear compliance or violation against threshold.
    """
    unc = list(uncertainty or [])
    op = rule.comparison_operator
    expected_str = f"{op} {threshold} {unit}".strip() if threshold is not None else "Configured threshold"

    if threshold is None:
        return RuleEvaluationResult(
            rule_id=rule.rule_id,
            rule_name=rule.rule_name,
            category=rule.category,
            feature_id=feature_id,
            expected_value="Configured rule threshold",
            actual_value=actual,
            unit=unit,
            applicable_threshold=None,
            evidence=evidence,
            measurement_source=measurement_source,
            uncertainty=unc + ["Missing rule threshold parameter."],
            explanation=f"{rule.rule_id} cannot be evaluated because the rule threshold parameter is missing.",
            recommended_correction="Configure the rule threshold in Supabase m17_dfm_rules.",
            verdict="NOT_EVALUABLE",
            severity=rule.severity,
            bbox=bbox or {},
            page_number=page_number,
        )

    if actual is None or not calibrated:
        reason = "Uncalibrated measurement scale." if not calibrated else "Missing required feature measurement."
        return RuleEvaluationResult(
            rule_id=rule.rule_id,
            rule_name=rule.rule_name,
            category=rule.category,
            feature_id=feature_id,
            expected_value=expected_str,
            actual_value=actual,
            unit=unit,
            applicable_threshold=threshold,
            evidence=evidence,
            measurement_source=measurement_source,
            uncertainty=unc + [reason],
            explanation=f"{rule.rule_id} is NOT_EVALUABLE: {reason}",
            recommended_correction="Provide explicit calibrated dimensions or sheet thickness in the drawing/CAD model.",
            verdict="NOT_EVALUABLE",
            severity=rule.severity,
            bbox=bbox or {},
            page_number=page_number,
        )

    if has_conflict:
        return RuleEvaluationResult(
            rule_id=rule.rule_id,
            rule_name=rule.rule_name,
            category=rule.category,
            feature_id=feature_id,
            expected_value=expected_str,
            actual_value=actual,
            unit=unit,
            applicable_threshold=threshold,
            evidence=evidence,
            measurement_source=measurement_source,
            uncertainty=unc + ["Conflicting measurements detected across agents."],
            explanation=f"{rule.rule_id} requires REVIEW due to contradictory measurements ({actual} {unit} vs threshold {threshold} {unit}).",
            recommended_correction=recommended_correction or "Verify conflicting callouts on the engineering drawing.",
            verdict="REVIEW",
            severity="review",
            bbox=bbox or {},
            page_number=page_number,
        )

    tol = abs(threshold) * near_limit_ratio
    if op == ">=":
        passed = actual >= threshold
        near_limit = passed and (actual - threshold) <= tol and tol > 0
    elif op == ">":
        passed = actual > threshold
        near_limit = passed and (actual - threshold) <= tol and tol > 0
    elif op == "<=":
        passed = actual <= threshold
        near_limit = passed and (threshold - actual) <= tol and tol > 0
    elif op == "<":
        passed = actual < threshold
        near_limit = passed and (threshold - actual) <= tol and tol > 0
    else:  # "=="
        passed = abs(actual - threshold) <= 1e-6
        near_limit = False

    if not passed:
        verdict: Verdict = "FAIL"
        explanation = f"{rule.rule_id} FAILED: measured {actual} {unit} violates {expected_str} ({rule.formula})."
    elif near_limit:
        verdict = "REVIEW"
        unc.append(f"Near-limit measurement within {int(near_limit_ratio * 100)}% of threshold.")
        explanation = f"{rule.rule_id} REVIEW: measured {actual} {unit} is near the limit {expected_str}."
    else:
        verdict = "PASS"
        explanation = f"{rule.rule_id} PASSED: measured {actual} {unit} satisfies {expected_str}."

    return RuleEvaluationResult(
        rule_id=rule.rule_id,
        rule_name=rule.rule_name,
        category=rule.category,
        feature_id=feature_id,
        expected_value=expected_str,
        actual_value=round(actual, 4),
        unit=unit,
        applicable_threshold=round(threshold, 4),
        evidence=evidence,
        measurement_source=measurement_source,
        uncertainty=unc,
        explanation=explanation,
        recommended_correction=recommended_correction if verdict != "PASS" else "",
        verdict=verdict,
        severity="review" if verdict == "REVIEW" else rule.severity,
        bbox=bbox or {},
        page_number=page_number,
    )
