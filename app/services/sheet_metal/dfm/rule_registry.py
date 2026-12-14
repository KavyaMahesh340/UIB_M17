from __future__ import annotations

from typing import Callable

from app.services.sheet_metal.dfm.rule_context import SheetMetalRuleContext
from app.services.sheet_metal.dfm.rule_result import RuleDefinition, RuleEvaluationResult


RuleEvaluatorFn = Callable[[SheetMetalRuleContext, RuleDefinition], list[RuleEvaluationResult]]

_RULE_EVALUATORS: dict[str, RuleEvaluatorFn] = {}


def register_rule(rule_id: str) -> Callable[[RuleEvaluatorFn], RuleEvaluatorFn]:
    """Decorator to register a deterministic Python evaluator for a sheet-metal rule ID."""
    def _decorator(fn: RuleEvaluatorFn) -> RuleEvaluatorFn:
        _RULE_EVALUATORS[rule_id] = fn
        return fn
    return _decorator


def get_rule_evaluator(rule_id: str) -> RuleEvaluatorFn | None:
    return _RULE_EVALUATORS.get(rule_id)


def list_registered_rule_ids() -> list[str]:
    return sorted(_RULE_EVALUATORS.keys())
