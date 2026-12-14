from __future__ import annotations

from app.services.sheet_metal.dfm.clearance_rules import pairwise_overlap_area_mm2
from app.services.sheet_metal.dfm.rule_context import SheetMetalRuleContext
from app.services.sheet_metal.dfm.rule_registry import register_rule
from app.services.sheet_metal.dfm.rule_result import (
    RuleDefinition,
    RuleEvaluationResult,
    evaluate_numeric_threshold,
)


@register_rule("SM-XFT-01")
def eval_cross_feature_interference(ctx: SheetMetalRuleContext, rule: RuleDefinition) -> list[RuleEvaluationResult]:
    max_ov = rule.threshold.get("max_overlap_mm2")
    max_ov_val = float(max_ov) if max_ov is not None else None
    all_2d = list(ctx.holes) + list(ctx.cutouts) + list(ctx.slots)
    if len(all_2d) < 2:
        return [
            evaluate_numeric_threshold(
                rule=rule,
                feature_id="cross-feature-2d",
                actual=None,
                threshold=max_ov_val,
                unit="mm2",
                evidence=["Fewer than 2 2D features for interference check."],
                measurement_source="shapely_2d",
            )
        ]

    overlaps: list[RuleEvaluationResult] = []
    for i in range(len(all_2d)):
        for j in range(i + 1, len(all_2d)):
            a, b = all_2d[i], all_2d[j]
            if int(a.get("page_number", 1)) != int(b.get("page_number", 1)):
                continue
            ov = pairwise_overlap_area_mm2(a, b)
            ba = a.get("bbox_mm") or {}
            bb = b.get("bbox_mm") or {}
            min_area = min(float(ba.get("w", 0)) * float(ba.get("h", 0)), float(bb.get("w", 0)) * float(bb.get("h", 0)))
            if ov > (max_ov_val or 0.0) and not (min_area > 0 and abs(ov - min_area) <= 1.0):
                fid = f"{a.get('feature_id', f'f-{i+1}')}x{b.get('feature_id', f'f-{j+1}')}"
                overlaps.append(
                    evaluate_numeric_threshold(
                        rule=rule,
                        feature_id=fid,
                        actual=ov,
                        threshold=max_ov_val,
                        unit="mm2",
                        evidence=[f"2D Shapely overlap between {fid}: {ov} mm2"],
                        measurement_source="shapely_2d",
                        recommended_correction="Separate overlapping features so each cutout/hole maintains a valid web.",
                        bbox=a.get("bbox"),
                        page_number=int(a.get("page_number", 1)),
                    )
                )

    if overlaps:
        return overlaps

    return [
        evaluate_numeric_threshold(
            rule=rule,
            feature_id="cross-feature-2d",
            actual=0.0,
            threshold=max_ov_val,
            unit="mm2",
            evidence=[f"Checked {len(all_2d)} 2D features with zero Shapely overlaps."],
            measurement_source="shapely_2d",
        )
    ]
