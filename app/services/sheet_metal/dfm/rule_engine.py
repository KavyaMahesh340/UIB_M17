from __future__ import annotations

from app.models.schemas import DfmRuleOut
from app.services.sheet_metal.dfm.rule_context import SheetMetalRuleContext
from app.services.sheet_metal.dfm.rule_executor import execute_rules
from app.services.sheet_metal.dfm.rule_loader import load_sheet_metal_rules
from app.services.sheet_metal.dfm.rule_result import RuleEvaluationResult

# Import all rule modules so @register_rule decorators populate the registry.
from app.services.sheet_metal.dfm import (  # noqa: F401
    bend_rules,
    cutout_rules,
    cross_feature_rules,
    flange_rules,
    hole_rules,
    manufacturing_rules,
    material_rules,
    relief_rules,
    slot_rules,
)


def run_sheet_metal_dfm_engine(
    ctx: SheetMetalRuleContext,
    db_rules: list[DfmRuleOut] | None = None,
) -> list[RuleEvaluationResult]:
    """Load configured + reference rules and execute the deterministic Python Sheet Metal DFM engine."""
    rules = load_sheet_metal_rules(db_rules or [])
    return execute_rules(ctx, rules)
