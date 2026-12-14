from __future__ import annotations

from app.models.schemas import DfmRuleOut
from app.services.sheet_metal.dfm.rule_result import RuleDefinition


# Reference engineering guidelines (explicitly tagged is_reference_guideline=True).
# Client-specific Supabase rules in m17_dfm_rules override any matching rule_id.
_REFERENCE_GUIDELINES: list[RuleDefinition] = [
    # --- A. Bend Rules ---
    RuleDefinition(
        rule_id="SM-BEND-01",
        rule_name="Minimum Inside Bend Radius",
        category="bend",
        description="Inside bend radius must meet minimum tooling/material radius.",
        formula="bend_radius_mm >= min_inside_radius_mm",
        threshold={"min_inside_radius_mm": 1.0},
        comparison_operator=">=",
        measurement_unit="mm",
        severity="critical",
        source_reference="M17 Reference Guideline (Press Brake Tooling)",
    ),
    RuleDefinition(
        rule_id="SM-BEND-02",
        rule_name="Bend Radius to Thickness Ratio",
        category="bend",
        description="Inside bend radius should be at least 1.0x sheet thickness (material-dependent).",
        formula="bend_radius_mm / thickness_mm >= min_radius_thickness_ratio",
        threshold={"min_radius_thickness_ratio": 1.0},
        comparison_operator=">=",
        measurement_unit="ratio",
        severity="warning",
    ),
    RuleDefinition(
        rule_id="SM-BEND-03",
        rule_name="Bend Angle Validation",
        category="bend",
        description="Bend angle must be within standard forming range (15° to 165°).",
        formula="min_angle_deg <= bend_angle_deg <= max_angle_deg",
        threshold={"min_angle_deg": 15.0, "max_angle_deg": 165.0},
        comparison_operator=">=",
        measurement_unit="deg",
        severity="warning",
    ),
    RuleDefinition(
        rule_id="SM-BEND-04",
        rule_name="Bend-to-Edge Clearance",
        category="bend",
        description="Bend line must maintain minimum distance from part outer edge.",
        formula="bend_edge_clearance_mm >= thickness_multiplier * thickness_mm",
        threshold={"thickness_multiplier": 2.0},
        comparison_operator=">=",
        measurement_unit="mm",
        severity="warning",
    ),
    RuleDefinition(
        rule_id="SM-BEND-05",
        rule_name="Material-Specific Bend Constraints",
        category="bend",
        description="Minimum bend radius scaled by material ductility (e.g., 6061-T6 >= 1.5xT, Stainless >= 1.0xT, Mild Steel >= 0.8xT).",
        formula="bend_radius_mm >= material_factor * thickness_mm",
        threshold={"mild_steel": 0.8, "stainless_steel": 1.0, "aluminum_soft": 1.0, "aluminum_hard": 1.5},
        comparison_operator=">=",
        measurement_unit="mm",
        severity="critical",
    ),
    RuleDefinition(
        rule_id="SM-BEND-06",
        rule_name="Machine-Specific Bend Feasibility",
        category="bend",
        description="Bend length and flange height must fit configured press brake envelope.",
        formula="bend_length_mm <= press_brake_max_bend_length_mm",
        threshold={"requires_machine_config": True},
        comparison_operator="<=",
        measurement_unit="mm",
        severity="critical",
        source_reference="Client Machine Configuration",
        is_reference_guideline=False,
    ),
    # --- B. Hole Rules ---
    RuleDefinition(
        rule_id="SM-HOLE-01",
        rule_name="Minimum Hole Diameter",
        category="hole",
        description="Hole diameter must meet minimum laser/punch capability.",
        formula="diameter_mm >= min_hole_diameter_mm",
        threshold={"min_hole_diameter_mm": 1.5},
        comparison_operator=">=",
        measurement_unit="mm",
        severity="warning",
    ),
    RuleDefinition(
        rule_id="SM-HOLE-02",
        rule_name="Hole-to-Thickness Ratio",
        category="hole",
        description="Hole diameter must be >= 1.0x sheet thickness to prevent punch breakage.",
        formula="diameter_mm >= min_diameter_thickness_ratio * thickness_mm",
        threshold={"min_diameter_thickness_ratio": 1.0},
        comparison_operator=">=",
        measurement_unit="mm",
        severity="critical",
    ),
    RuleDefinition(
        rule_id="SM-01",
        rule_name="Hole-to-Part Edge Spacing",
        category="hole",
        description="Hole edge clearance must be >= 2.0x sheet thickness.",
        formula="edge_clearance_mm >= thickness_multiplier * thickness_mm",
        threshold={"thickness_multiplier": 2.0},
        comparison_operator=">=",
        measurement_unit="mm",
        severity="warning",
    ),
    RuleDefinition(
        rule_id="SM-02",
        rule_name="Hole-to-Bend Line Distance",
        category="hole",
        description="Hole-to-bend distance must be >= 2.5x thickness + bend radius.",
        formula="bend_clearance_mm >= thickness_multiplier * thickness_mm + bend_radius_mm",
        threshold={"thickness_multiplier": 2.5, "include_bend_radius": True},
        comparison_operator=">=",
        measurement_unit="mm",
        severity="critical",
    ),
    RuleDefinition(
        rule_id="SM-HOLE-03",
        rule_name="Hole-to-Hole Spacing & Minimum Ligament",
        category="hole",
        description="Edge-to-edge ligament between adjacent holes must be >= 2.0x sheet thickness.",
        formula="hole_ligament_mm >= ligament_thickness_multiplier * thickness_mm",
        threshold={"ligament_thickness_multiplier": 2.0},
        comparison_operator=">=",
        measurement_unit="mm",
        severity="warning",
    ),
    RuleDefinition(
        rule_id="SM-HOLE-04",
        rule_name="Hole Pattern & Alignment Consistency",
        category="hole",
        description="Repeated hole patterns should maintain consistent diameters and linear/grid alignment.",
        formula="pattern_diameter_spread_mm <= max_diameter_spread_mm",
        threshold={"max_diameter_spread_mm": 0.5},
        comparison_operator="<=",
        measurement_unit="mm",
        severity="review",
    ),
    # --- C. Cutout Rules ---
    RuleDefinition(
        rule_id="SM-CUT-01",
        rule_name="Cutout-to-Edge Clearance",
        category="cutout",
        description="Cutout boundary must maintain >= 2.0x sheet thickness from part edge.",
        formula="cutout_edge_clearance_mm >= thickness_multiplier * thickness_mm",
        threshold={"thickness_multiplier": 2.0},
        comparison_operator=">=",
        measurement_unit="mm",
        severity="warning",
    ),
    RuleDefinition(
        rule_id="SM-CUT-02",
        rule_name="Cutout-to-Bend Clearance",
        category="cutout",
        description="Cutout boundary must maintain >= 2.5x thickness + bend radius from bend line.",
        formula="cutout_bend_clearance_mm >= thickness_multiplier * thickness_mm + bend_radius_mm",
        threshold={"thickness_multiplier": 2.5, "include_bend_radius": True},
        comparison_operator=">=",
        measurement_unit="mm",
        severity="critical",
    ),
    RuleDefinition(
        rule_id="SM-CUT-03",
        rule_name="Cutout-to-Cutout Ligament & Overlap",
        category="cutout",
        description="Adjacent cutouts must not overlap and must preserve >= 2.0x thickness ligament.",
        formula="cutout_ligament_mm >= ligament_thickness_multiplier * thickness_mm",
        threshold={"ligament_thickness_multiplier": 2.0},
        comparison_operator=">=",
        measurement_unit="mm",
        severity="critical",
    ),
    # --- D. Slot Rules ---
    RuleDefinition(
        rule_id="SM-SLOT-01",
        rule_name="Minimum Slot Width",
        category="slot",
        description="Slot width must be >= 1.0x sheet thickness (and >= 1.5 mm).",
        formula="slot_width_mm >= max(min_slot_width_mm, width_thickness_ratio * thickness_mm)",
        threshold={"min_slot_width_mm": 1.5, "width_thickness_ratio": 1.0},
        comparison_operator=">=",
        measurement_unit="mm",
        severity="critical",
    ),
    RuleDefinition(
        rule_id="SM-SLOT-02",
        rule_name="Maximum Slot Length-to-Width Ratio",
        category="slot",
        description="Slot length-to-width ratio must not exceed punching/forming distortion limit.",
        formula="slot_length_mm / slot_width_mm <= max_aspect_ratio",
        threshold={"max_aspect_ratio": 10.0},
        comparison_operator="<=",
        measurement_unit="ratio",
        severity="warning",
    ),
    RuleDefinition(
        rule_id="SM-SLOT-03",
        rule_name="Slot-to-Edge & Slot-to-Bend Distance",
        category="slot",
        description="Slots must maintain >= 2.0x thickness to edges and >= 2.5x thickness + R to bends.",
        formula="slot_clearance_mm >= required_clearance_mm",
        threshold={"edge_multiplier": 2.0, "bend_multiplier": 2.5},
        comparison_operator=">=",
        measurement_unit="mm",
        severity="critical",
    ),
    # --- E. Relief Rules ---
    RuleDefinition(
        rule_id="SM-03",
        rule_name="Bend Relief Presence & Width",
        category="relief",
        description="Bend relief notches must be present for interior bends with width >= sheet thickness.",
        formula="relief_width_mm >= min_relief_thickness_multiplier * thickness_mm",
        threshold={"min_relief_thickness_multiplier": 1.0},
        comparison_operator=">=",
        measurement_unit="mm",
        severity="review",
    ),
    RuleDefinition(
        rule_id="SM-REL-02",
        rule_name="Bend Relief Depth & Corner Relief",
        category="relief",
        description="Bend relief depth must be >= bend_radius + thickness to prevent corner tearing.",
        formula="relief_depth_mm >= bend_radius_mm + thickness_mm",
        threshold={"depth_offset_multiplier": 1.0},
        comparison_operator=">=",
        measurement_unit="mm",
        severity="warning",
    ),
    # --- F. Flange Rules ---
    RuleDefinition(
        rule_id="SM-FLG-01",
        rule_name="Minimum Flange Height",
        category="flange",
        description="Flange height must be >= 4.0x thickness + bend radius for press-brake die support.",
        formula="flange_height_mm >= height_thickness_multiplier * thickness_mm + bend_radius_mm",
        threshold={"height_thickness_multiplier": 4.0},
        comparison_operator=">=",
        measurement_unit="mm",
        severity="critical",
    ),
    RuleDefinition(
        rule_id="SM-FLG-02",
        rule_name="Flange-to-Flange Clearance & Forming Feasibility",
        category="flange",
        description="Adjacent flanges must maintain clearance >= 1.5x thickness to avoid die collision.",
        formula="flange_clearance_mm >= clearance_thickness_multiplier * thickness_mm",
        threshold={"clearance_thickness_multiplier": 1.5},
        comparison_operator=">=",
        measurement_unit="mm",
        severity="warning",
    ),
    # --- G. Material Rules ---
    RuleDefinition(
        rule_id="SM-MAT-01",
        rule_name="Material Identification & Thickness Consistency",
        category="material",
        description="Material specification and sheet thickness must be explicitly present and non-conflicting.",
        formula="material_present and thickness_calibrated and not conflict",
        threshold={"require_material": True, "require_thickness": True},
        comparison_operator="present",
        measurement_unit="mm",
        severity="warning",
    ),
    RuleDefinition(
        rule_id="SM-MAT-02",
        rule_name="Material & Sheet Metal Process Compatibility",
        category="material",
        description="Declared material must be compatible with sheet-metal bending/forming.",
        formula="material in supported_sheet_metal_alloys",
        threshold={"supported_keywords": ["CRCA", "MILD STEEL", "S235", "S355", "SS 304", "SS 316", "304", "316", "AL", "ALUMINUM", "ALUMINIUM", "5052", "6061", "GI", "GALVANIZED", "BRASS", "COPPER"]},
        comparison_operator="present",
        measurement_unit="text",
        severity="warning",
    ),
    # --- H. Manufacturing Rules ---
    RuleDefinition(
        rule_id="SM-MFG-01",
        rule_name="Laser / Punch / Press-Brake Envelope & Tooling",
        category="manufacturing",
        description="Part envelope and minimum feature sizes must satisfy client-configured machine limits.",
        formula="part_bounds <= machine_envelope and min_feature >= machine_min_feature",
        threshold={"requires_machine_config": True},
        comparison_operator="<=",
        measurement_unit="mm",
        severity="critical",
        is_reference_guideline=False,
    ),
    # --- I. Cross-Feature & Clearance Rules ---
    RuleDefinition(
        rule_id="SM-XFT-01",
        rule_name="Cross-Feature 2D Interference Check",
        category="cross_feature",
        description="Shapely 2D check for overlapping holes, cutouts, slots, or bend-zone intrusions.",
        formula="feature_intersection_area_mm2 == 0",
        threshold={"max_overlap_mm2": 0.0},
        comparison_operator="<=",
        measurement_unit="mm2",
        severity="critical",
    ),
]


def load_sheet_metal_rules(db_rules: list[DfmRuleOut]) -> list[RuleDefinition]:
    """
    Merge reference sheet-metal guidelines with Supabase client-specific rules.
    Honors tenant overrides including is_active=False.
    """
    rules_by_id: dict[str, RuleDefinition] = {
        r.rule_id: r.model_copy(deep=True) for r in _REFERENCE_GUIDELINES
    }

    for db_r in db_rules:
        if db_r.process_type != "sheet_metal":
            continue
        existing = rules_by_id.get(db_r.rule_code)
        if existing is not None:
            existing.rule_name = db_r.title or existing.rule_name
            existing.severity = db_r.severity
            existing.formula = db_r.formula_description or existing.formula
            existing.threshold = dict(db_r.thresholds)
            existing.is_active = db_r.is_active
            existing.is_reference_guideline = db_r.tenant_id == "default"
            existing.db_rule_id = db_r.id
            existing.source_reference = f"Supabase m17_dfm_rules (tenant={db_r.tenant_id})"
        else:
            rules_by_id[db_r.rule_code] = RuleDefinition(
                rule_id=db_r.rule_code,
                rule_name=db_r.title,
                category="custom",
                description=db_r.formula_description,
                formula=db_r.formula_description,
                threshold=dict(db_r.thresholds),
                severity=db_r.severity,
                is_active=db_r.is_active,
                is_reference_guideline=False,
                db_rule_id=db_r.id,
                source_reference=f"Supabase m17_dfm_rules (tenant={db_r.tenant_id})",
            )

    return list(rules_by_id.values())
