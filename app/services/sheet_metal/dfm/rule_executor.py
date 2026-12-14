from __future__ import annotations

from app.services.sheet_metal.dfm.rule_context import SheetMetalRuleContext
from app.services.sheet_metal.dfm.rule_registry import get_rule_evaluator
from app.services.sheet_metal.dfm.rule_result import RuleDefinition, RuleEvaluationResult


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
                    measurement_source="rule_executor",
                    uncertainty=["No Python evaluator registered for rule."],
                    explanation=f"{rule.rule_id} is NOT_EVALUABLE: evaluator not registered.",
                    verdict="NOT_EVALUABLE",
                    severity=rule.severity,
                )
            )
            continue

        results.extend(evaluator(ctx, rule))
    return results
