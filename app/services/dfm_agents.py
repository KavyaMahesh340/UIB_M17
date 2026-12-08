from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from app.models.schemas import (
    DfmCheckEvaluation,
    DfmFindingOut,
    DfmRuleOut,
    DrawingPageOut,
    OcrBlockOut,
    ProcessType,
)
from app.services.geometry_extractor import ExtractedGeometry, extract_page_geometry


_DEFAULT_RULES: list[DfmRuleOut] = [
    DfmRuleOut(
        process_type="cnc_machining",
        rule_code="CNC-01",
        title="Internal Pocket Corner Radius",
        severity="critical",
        formula_description="Radius >= 1.5 mm (>= 1/3 depth)",
        thresholds={"min_radius_mm": 1.5, "depth_ratio": 0.333},
    ),
    DfmRuleOut(
        process_type="cnc_machining",
        rule_code="CNC-02",
        title="Blind Tap-Drill Clearance",
        severity="critical",
        formula_description="Drill depth >= thread + 1.5 * pitch",
        thresholds={"pitch_multiplier": 1.5},
    ),
    DfmRuleOut(
        process_type="cnc_machining",
        rule_code="CNC-03",
        title="Deep Narrow Pocket Tool Reach",
        severity="warning",
        formula_description="Pocket depth / min width <= 4.0",
        thresholds={"max_aspect_ratio": 4.0},
    ),
    DfmRuleOut(
        process_type="sheet_metal",
        rule_code="SM-01",
        title="Hole-to-Part Edge Spacing",
        severity="warning",
        formula_description="Clearance >= 2.0 * sheet thickness",
        thresholds={"thickness_multiplier": 2.0},
    ),
    DfmRuleOut(
        process_type="sheet_metal",
        rule_code="SM-02",
        title="Hole-to-Bend Line Distance",
        severity="critical",
        formula_description="Clearance >= 2.5 * thickness + bend radius",
        thresholds={"thickness_multiplier": 2.5, "include_bend_radius": True},
    ),
    DfmRuleOut(
        process_type="sheet_metal",
        rule_code="SM-03",
        title="Corner Bend Relief Notches",
        severity="review",
        formula_description="Relief width >= sheet thickness",
        thresholds={"min_relief_thickness_multiplier": 1.0},
    ),
    DfmRuleOut(
        process_type="casting_forging",
        rule_code="CF-01",
        title="Wall Draft Angle & Uniformity",
        severity="warning",
        formula_description=">= 1 deg external / 2 deg internal draft",
        thresholds={"min_external_deg": 1.0, "min_internal_deg": 2.0},
    ),
    DfmRuleOut(
        process_type="casting_forging",
        rule_code="CF-02",
        title="Wall-Thickness Uniformity & Junctions",
        severity="warning",
        formula_description="Max wall ratio <= 2.0x nominal wall thickness",
        thresholds={"max_wall_ratio": 2.0},
    ),
]

_AGENT_LABELS: dict[ProcessType, str] = {
    "cnc_machining": "CNC Machining Agent",
    "sheet_metal": "Sheet Metal Agent",
    "casting_forging": "Casting & Forging Agent",
    "unknown": "General DFM Agent",
}


def _block_bbox_dict(block: OcrBlockOut) -> dict[str, Any]:
    return {
        "x": block.bbox_x,
        "y": block.bbox_y,
        "w": block.bbox_w,
        "h": block.bbox_h,
        "page_number": block.page_number,
    }


def _select_rules_for_process(
    db_rules: list[DfmRuleOut], process_type: ProcessType
) -> dict[str, DfmRuleOut]:
    """Merge default baseline rules with any Supabase tenant rules for the target process."""
    merged: dict[str, DfmRuleOut] = {
        r.rule_code: r for r in _DEFAULT_RULES if r.process_type == process_type
    }
    for r in db_rules:
        if r.process_type == process_type and r.is_active:
            merged[r.rule_code] = r
    return merged


def _run_cnc_agent(
    drawing_id: str,
    rules: dict[str, DfmRuleOut],
    ocr_blocks: list[OcrBlockOut],
    geometries: list[ExtractedGeometry],
) -> tuple[list[DfmCheckEvaluation], list[DfmFindingOut]]:
    evaluations: list[DfmCheckEvaluation] = []
    findings: list[DfmFindingOut] = []

    # 1. CNC-01: Internal Pocket Corner Radius
    r_cnc01 = rules.get("CNC-01")
    if r_cnc01:
        min_rad = float(r_cnc01.thresholds.get("min_radius_mm", 1.5))
        depth_ratio = float(r_cnc01.thresholds.get("depth_ratio", 0.333))
        pocket_depth_mm: float | None = None
        for b in ocr_blocks:
            dm = re.search(r"POCKET\s*(?:DEPTH|DP)\s*[:=]?\s*(\d+(?:\.\d+)?)", b.text, re.I)
            if dm:
                pocket_depth_mm = float(dm.group(1))
                break

        required_rad = (
            max(min_rad, round(pocket_depth_mm * depth_ratio, 2))
            if pocket_depth_mm is not None
            else min_rad
        )

        flagged_cnc01 = False
        for b in ocr_blocks:
            if re.search(r"(POCKET|CORNER|FILLET|INTERNAL)", b.text, re.I):
                rm = re.search(r"\bR\s*(\d+(?:\.\d+)?)\b", b.text, re.I)
                if rm:
                    measured = float(rm.group(1))
                    if measured < required_rad:
                        flagged_cnc01 = True
                        findings.append(
                            DfmFindingOut(
                                drawing_id=drawing_id,
                                rule_id=r_cnc01.id,
                                page_number=b.page_number,
                                rule_code="CNC-01",
                                title=r_cnc01.title,
                                severity=r_cnc01.severity,
                                measured_value=measured,
                                threshold_limit=required_rad,
                                unit="mm",
                                bbox=_block_bbox_dict(b),
                                ai_advice=(
                                    f"Measured internal corner radius R{measured} mm is below the "
                                    f"minimum {required_rad} mm needed for a standard CNC endmill. "
                                    f"Increase pocket corner fillet to at least R{required_rad} mm to avoid EDM rework."
                                ),
                            )
                        )

        # Also inspect sharp 90-degree pocket corners from 2D contour geometry when no safe R >= required is noted
        has_valid_pocket_radius_note = any(
            (m := re.search(r"\bR\s*(\d+(?:[.,]\d+)?)\b", b.text, re.I))
            and float(m.group(1).replace(",", ".")) >= required_rad
            for b in ocr_blocks
        )
        if not flagged_cnc01 and not has_valid_pocket_radius_note:
            for geo in geometries:
                for pocket in geo.pockets:
                    if pocket.sharp_corners:
                        flagged_cnc01 = True
                        corner = pocket.sharp_corners[0]
                        findings.append(
                            DfmFindingOut(
                                drawing_id=drawing_id,
                                page_number=geo.page_number,
                                rule_id=r_cnc01.id,
                                rule_code="CNC-01",
                                title=r_cnc01.title,
                                severity=r_cnc01.severity,
                                measured_value=0.0,
                                threshold_limit=required_rad,
                                unit="mm",
                                bbox=corner,
                                ai_advice=(
                                    f"Detected {len(pocket.sharp_corners)} sharp ~{corner.get('angle_deg', 90)}° "
                                    f"internal pocket corner(s) without a fillet callout. A round CNC cutter cannot cut "
                                    f"a dead-sharp internal corner; add >= R{required_rad} mm corner fillets."
                                ),
                            )
                        )
                        break

        evaluations.append(
            DfmCheckEvaluation(
                rule_code="CNC-01",
                title=r_cnc01.title,
                formula=r_cnc01.formula_description,
                status="flagged" if flagged_cnc01 else "passed",
                details=(
                    "Sharp or undersized pocket corner radius detected."
                    if flagged_cnc01
                    else f"Internal corner radius callout satisfies >= R{required_rad} mm."
                ),
            )
        )

    # 2. CNC-02: Blind Tap-Drill Clearance
    r_cnc02 = rules.get("CNC-02")
    if r_cnc02:
        pitch_mult = float(r_cnc02.thresholds.get("pitch_multiplier", 1.5))
        flagged_cnc02 = False
        thread_blocks = [
            b
            for b in ocr_blocks
            if b.category == "thread" or re.search(r"\bM\d+(?:\.\d+)?\s*[xX×]\s*\d+(?:\.\d+)?", b.text, re.I)
        ]
        for b in thread_blocks:
            tm = re.search(r"\bM(\d+(?:[.,]\d+)?)\s*[xX×]\s*(\d+(?:[.,]\d+)?)", b.text, re.I)
            if not tm:
                continue
            pitch = float(tm.group(2).replace(",", "."))
            required_extra = round(pitch_mult * pitch, 2)
            # Recognize both "DEPTH 16" and "- 12 DEEP" / "12DEEP" CAD callouts
            dm = re.search(
                r"(?:DEPTH\s*[:=]?\s*(\d+(?:[.,]\d+)?)|(\d+(?:[.,]\d+)?)\s*DEEP\b)",
                b.text,
                re.I,
            )
            drill_m = re.search(r"DRILL\s*(?:DEPTH)?\s*[:=]?\s*(\d+(?:[.,]\d+)?)", b.text, re.I)
            is_thru = bool(re.search(r"\bTHRU\b", b.text, re.I))
            if is_thru or not dm:
                continue
            depth_raw = dm.group(1) or dm.group(2)
            thread_depth = float(depth_raw.replace(",", "."))
            if drill_m:
                drill_depth = float(drill_m.group(1).replace(",", "."))
                req_drill = round(thread_depth + required_extra, 2)
                if drill_depth < req_drill:
                    flagged_cnc02 = True
                    findings.append(
                        DfmFindingOut(
                            drawing_id=drawing_id,
                            rule_id=r_cnc02.id,
                            page_number=b.page_number,
                            rule_code="CNC-02",
                            title=r_cnc02.title,
                            severity=r_cnc02.severity,
                            measured_value=drill_depth,
                            threshold_limit=req_drill,
                            unit="mm",
                            bbox=_block_bbox_dict(b),
                            ai_advice=(
                                f"Blind tap '{b.text}' specifies drill depth {drill_depth} mm, which is less than "
                                f"required {req_drill} mm (thread {thread_depth} mm + 1.5× pitch {pitch} mm). "
                                f"Increase pilot drill depth to >= {req_drill} mm to prevent tap breakage."
                            ),
                        )
                    )
            else:
                req_drill = round(thread_depth + required_extra, 2)
                flagged_cnc02 = True
                findings.append(
                    DfmFindingOut(
                        drawing_id=drawing_id,
                        rule_id=r_cnc02.id,
                        page_number=b.page_number,
                        rule_code="CNC-02",
                        title=r_cnc02.title,
                        severity="warning",
                        measured_value=thread_depth,
                        threshold_limit=req_drill,
                        unit="mm",
                        bbox=_block_bbox_dict(b),
                        ai_advice=(
                            f"Tapped hole '{b.text}' specifies thread depth {thread_depth} mm without explicit pilot "
                            f"drill clearance (or THRU callout). Specify DRILL DEPTH >= {req_drill} mm "
                            f"(+{required_extra} mm = 1.5× pitch) to prevent bottoming tap breakage."
                        ),
                    )
                )

        evaluations.append(
            DfmCheckEvaluation(
                rule_code="CNC-02",
                title=r_cnc02.title,
                formula=r_cnc02.formula_description,
                status="flagged" if flagged_cnc02 else "passed",
                details=(
                    f"Checked {len(thread_blocks)} tapped hole callout(s); blind clearance issue flagged."
                    if flagged_cnc02
                    else f"Checked {len(thread_blocks)} tapped hole callout(s); no blind tap-drill issues."
                ),
            )
        )

    # 3. CNC-03: Deep Narrow Pocket Tool Reach
    r_cnc03 = rules.get("CNC-03")
    if r_cnc03:
        max_ratio = float(r_cnc03.thresholds.get("max_aspect_ratio", 4.0))
        flagged_cnc03 = False
        pocket_depth = None
        pocket_blk = None
        for b in ocr_blocks:
            dm = re.search(r"POCKET\s*(?:DEPTH|DP)\s*[:=]?\s*(\d+(?:\.\d+)?)", b.text, re.I)
            if dm:
                pocket_depth = float(dm.group(1))
                pocket_blk = b
                break
        if pocket_depth is not None:
            for geo in geometries:
                for pocket in geo.pockets:
                    min_span = max(1.0, min(pocket.width_mm, pocket.height_mm))
                    ratio = round(pocket_depth / min_span, 2)
                    if ratio > max_ratio:
                        flagged_cnc03 = True
                        findings.append(
                            DfmFindingOut(
                                drawing_id=drawing_id,
                                rule_id=r_cnc03.id,
                                page_number=geo.page_number,
                                rule_code="CNC-03",
                                title=r_cnc03.title,
                                severity=r_cnc03.severity,
                                measured_value=ratio,
                                threshold_limit=max_ratio,
                                unit="ratio",
                                bbox=pocket.bbox or (_block_bbox_dict(pocket_blk) if pocket_blk else {}),
                                ai_advice=(
                                    f"Pocket depth-to-width ratio ({ratio}:1) exceeds {max_ratio}:1, risking "
                                    f"endmill deflection and tool chatter. Widen pocket slot or reduce depth."
                                ),
                            )
                        )
        evaluations.append(
            DfmCheckEvaluation(
                rule_code="CNC-03",
                title=r_cnc03.title,
                formula=r_cnc03.formula_description,
                status="flagged" if flagged_cnc03 else "passed",
                details="Pocket aspect ratio checked against tool reach limits.",
            )
        )

    return evaluations, findings


def _parse_sheet_thickness_and_bend(ocr_blocks: list[OcrBlockOut]) -> tuple[float, float, OcrBlockOut | None]:
    thickness_mm = 2.0
    bend_radius_mm = 2.0
    bend_block: OcrBlockOut | None = None

    for b in ocr_blocks:
        tm = re.search(r"(?:THK|THICKNESS)\s*[:=]?\s*(\d+(?:\.\d+)?)", b.text, re.I)
        if tm:
            thickness_mm = float(tm.group(1))
        bm = re.search(r"BEND\s*(?:RADIUS|RAD)?\s*[:=]?\s*R?\s*(\d+(?:\.\d+)?)", b.text, re.I)
        if bm:
            bend_radius_mm = float(bm.group(1))
            bend_block = b
        elif re.search(r"\b(BEND|FLANGE|FLAT\s*PATTERN)\b", b.text, re.I) and bend_block is None:
            bend_block = b
    return thickness_mm, bend_radius_mm, bend_block


def _run_sheet_metal_agent(
    drawing_id: str,
    rules: dict[str, DfmRuleOut],
    ocr_blocks: list[OcrBlockOut],
    geometries: list[ExtractedGeometry],
) -> tuple[list[DfmCheckEvaluation], list[DfmFindingOut]]:
    evaluations: list[DfmCheckEvaluation] = []
    findings: list[DfmFindingOut] = []

    thickness_mm, bend_radius_mm, bend_block = _parse_sheet_thickness_and_bend(ocr_blocks)

    # 1. SM-01: Hole-to-Part Edge Spacing >= 2.0 * thickness
    r_sm01 = rules.get("SM-01")
    if r_sm01:
        mult = float(r_sm01.thresholds.get("thickness_multiplier", 2.0))
        req_edge = round(mult * thickness_mm, 2)
        flagged_sm01 = False
        holes_checked = 0

        for geo in geometries:
            for hole in geo.holes:
                if hole.edge_clearance_mm is None:
                    continue
                holes_checked += 1
                if hole.edge_clearance_mm < req_edge:
                    flagged_sm01 = True
                    findings.append(
                        DfmFindingOut(
                            drawing_id=drawing_id,
                            rule_id=r_sm01.id,
                            page_number=geo.page_number,
                            rule_code="SM-01",
                            title=r_sm01.title,
                            severity=r_sm01.severity,
                            measured_value=hole.edge_clearance_mm,
                            threshold_limit=req_edge,
                            unit="mm",
                            bbox={**hole.bbox, "page_number": geo.page_number},
                            ai_advice=(
                                f"Hole (Ø{hole.diameter_mm} mm) is {hole.edge_clearance_mm} mm from the part edge, "
                                f"below the minimum {req_edge} mm (2.0× {thickness_mm} mm sheet thickness). "
                                f"Shift hole inward by at least {round(req_edge - hole.edge_clearance_mm, 2)} mm to prevent edge bulging."
                            ),
                        )
                    )

        evaluations.append(
            DfmCheckEvaluation(
                rule_code="SM-01",
                title=r_sm01.title,
                formula=r_sm01.formula_description,
                status="flagged" if flagged_sm01 else "passed",
                details=f"Evaluated {holes_checked} hole(s) against >= {req_edge} mm edge margin (THK {thickness_mm} mm).",
            )
        )

    # 2. SM-02: Hole-to-Bend Line Distance >= 2.5 * thickness + bend_radius
    r_sm02 = rules.get("SM-02")
    if r_sm02:
        mult = float(r_sm02.thresholds.get("thickness_multiplier", 2.5))
        req_bend = round(mult * thickness_mm + bend_radius_mm, 2)
        flagged_sm02 = False
        bend_holes_checked = 0

        for geo in geometries:
            for hole in geo.holes:
                if hole.bend_clearance_mm is None:
                    continue
                bend_holes_checked += 1
                if hole.bend_clearance_mm < req_bend:
                    flagged_sm02 = True
                    findings.append(
                        DfmFindingOut(
                            drawing_id=drawing_id,
                            rule_id=r_sm02.id,
                            page_number=geo.page_number,
                            rule_code="SM-02",
                            title=r_sm02.title,
                            severity=r_sm02.severity,
                            measured_value=hole.bend_clearance_mm,
                            threshold_limit=req_bend,
                            unit="mm",
                            bbox={**hole.bbox, "page_number": geo.page_number},
                            ai_advice=(
                                f"Hole (Ø{hole.diameter_mm} mm) lies {hole.bend_clearance_mm} mm from the bend line, "
                                f"violating minimum {req_bend} mm (2.5× {thickness_mm} mm + R{bend_radius_mm} mm). "
                                f"Move the hole away from the press-brake bend zone or convert to a slot to avoid oval warping."
                            ),
                        )
                    )

        evaluations.append(
            DfmCheckEvaluation(
                rule_code="SM-02",
                title=r_sm02.title,
                formula=r_sm02.formula_description,
                status="flagged" if flagged_sm02 else "passed",
                details=f"Evaluated {bend_holes_checked} hole-to-bend distance(s) against >= {req_bend} mm.",
            )
        )

    # 3. SM-03: Corner Bend Relief Notches
    r_sm03 = rules.get("SM-03")
    if r_sm03:
        has_relief = any(re.search(r"RELIEF|NOTCH", b.text, re.I) for b in ocr_blocks)
        has_bend = bend_block is not None or any(g.bend_line_count > 0 for g in geometries)
        flagged_sm03 = has_bend and not has_relief
        if flagged_sm03 and bend_block is not None:
            findings.append(
                DfmFindingOut(
                    drawing_id=drawing_id,
                    rule_id=r_sm03.id,
                    page_number=bend_block.page_number,
                    rule_code="SM-03",
                    title=r_sm03.title,
                    severity=r_sm03.severity,
                    measured_value=0.0,
                    threshold_limit=thickness_mm,
                    unit="mm",
                    bbox=_block_bbox_dict(bend_block),
                    ai_advice=(
                        f"Bend feature detected without an explicit bend-relief notch note. Add corner bend "
                        f"relief notches >= {thickness_mm} mm wide (1.0× sheet thickness) to prevent edge tearing."
                    ),
                )
            )
        evaluations.append(
            DfmCheckEvaluation(
                rule_code="SM-03",
                title=r_sm03.title,
                formula=r_sm03.formula_description,
                status="flagged" if flagged_sm03 else "passed",
                details="Verified bend relief notch callout presence.",
            )
        )

    return evaluations, findings


def _run_casting_agent(
    drawing_id: str,
    rules: dict[str, DfmRuleOut],
    ocr_blocks: list[OcrBlockOut],
    geometries: list[ExtractedGeometry],
) -> tuple[list[DfmCheckEvaluation], list[DfmFindingOut]]:
    evaluations: list[DfmCheckEvaluation] = []
    findings: list[DfmFindingOut] = []

    # 1. CF-01: Wall Draft Angle >= 1 deg external / 2 deg internal
    r_cf01 = rules.get("CF-01")
    if r_cf01:
        min_ext = float(r_cf01.thresholds.get("min_external_deg", 1.0))
        min_int = float(r_cf01.thresholds.get("min_internal_deg", 2.0))
        draft_blocks = [b for b in ocr_blocks if re.search(r"\bDRAFT\b", b.text, re.I)]
        flagged_cf01 = False

        if not draft_blocks:
            flagged_cf01 = True
            anchor_bbox = _block_bbox_dict(ocr_blocks[0]) if ocr_blocks else {"x": 80, "y": 80, "w": 240, "h": 60, "page_number": 1}
            findings.append(
                DfmFindingOut(
                    drawing_id=drawing_id,
                    rule_id=r_cf01.id,
                    page_number=anchor_bbox.get("page_number", 1),
                    rule_code="CF-01",
                    title=r_cf01.title,
                    severity=r_cf01.severity,
                    measured_value=0.0,
                    threshold_limit=min_ext,
                    unit="deg",
                    bbox=anchor_bbox,
                    ai_advice=(
                        f"No mold draft angle callout detected on this casting/forging drawing. Specify "
                        f"minimum {min_ext}° external draft and {min_int}° internal draft for clean mold ejection."
                    ),
                )
            )
        else:
            for b in draft_blocks:
                am = re.search(r"(\d+(?:\.\d+)?)\s*(?:°|DEG)", b.text, re.I)
                if am:
                    deg = float(am.group(1))
                    is_internal = bool(re.search(r"\bINTERNAL\b", b.text, re.I))
                    req = min_int if is_internal else min_ext
                    if deg < req:
                        flagged_cf01 = True
                        findings.append(
                            DfmFindingOut(
                                drawing_id=drawing_id,
                                rule_id=r_cf01.id,
                                page_number=b.page_number,
                                rule_code="CF-01",
                                title=r_cf01.title,
                                severity="critical",
                                measured_value=deg,
                                threshold_limit=req,
                                unit="deg",
                                bbox=_block_bbox_dict(b),
                                ai_advice=(
                                    f"Draft angle {deg}° in '{b.text}' is below the minimum {req}° required "
                                    f"to prevent mold sticking and surface drag. Increase wall draft to >= {req}°."
                                ),
                            )
                        )

        evaluations.append(
            DfmCheckEvaluation(
                rule_code="CF-01",
                title=r_cf01.title,
                formula=r_cf01.formula_description,
                status="flagged" if flagged_cf01 else "passed",
                details=(
                    "Insufficient or missing casting draft angle callout."
                    if flagged_cf01
                    else "Draft angle meets >= 1° external / >= 2° internal requirement."
                ),
            )
        )

    # 2. CF-02: Wall-Thickness Uniformity & Junctions
    r_cf02 = rules.get("CF-02")
    if r_cf02:
        max_ratio = float(r_cf02.thresholds.get("max_wall_ratio", 2.0))
        flagged_cf02 = False

        # Check explicit wall thickness callouts in OCR
        wall_vals: list[tuple[float, OcrBlockOut]] = []
        for b in ocr_blocks:
            wm = re.search(r"WALL\s*[:=]?\s*(\d+(?:\.\d+)?)\s*(?:MM)?", b.text, re.I)
            if wm:
                wall_vals.append((float(wm.group(1)), b))

        if len(wall_vals) >= 2:
            min_w = min(v for v, _ in wall_vals)
            max_w, max_blk = max(wall_vals, key=lambda x: x[0])
            ratio = round(max_w / max(0.1, min_w), 2)
            if ratio > max_ratio:
                flagged_cf02 = True
                findings.append(
                    DfmFindingOut(
                        drawing_id=drawing_id,
                        rule_id=r_cf02.id,
                        page_number=max_blk.page_number,
                        rule_code="CF-02",
                        title=r_cf02.title,
                        severity=r_cf02.severity,
                        measured_value=ratio,
                        threshold_limit=max_ratio,
                        unit="ratio",
                        bbox=_block_bbox_dict(max_blk),
                        ai_advice=(
                            f"Abrupt wall-thickness transition detected ({min_w} mm to {max_w} mm = {ratio}× ratio, "
                            f"limit {max_ratio}×). Core out thick junctions or add gradual tapers to avoid shrinkage porosity."
                        ),
                    )
                )
        else:
            for geo in geometries:
                if geo.wall_thickness_ratio and geo.wall_thickness_ratio > max_ratio:
                    flagged_cf02 = True
                    findings.append(
                        DfmFindingOut(
                            drawing_id=drawing_id,
                            rule_id=r_cf02.id,
                            page_number=geo.page_number,
                            rule_code="CF-02",
                            title=r_cf02.title,
                            severity=r_cf02.severity,
                            measured_value=geo.wall_thickness_ratio,
                            threshold_limit=max_ratio,
                            unit="ratio",
                            bbox={"x": 180, "y": 180, "w": 220, "h": 140, "page_number": geo.page_number},
                            ai_advice=(
                                f"Detected asymmetric wall thickness ratio ({geo.wall_thickness_ratio}× > {max_ratio}×). "
                                f"Equalize wall sections or add ribs/coring to prevent thermal hot-spots and shrinkage voids."
                            ),
                        )
                    )

        evaluations.append(
            DfmCheckEvaluation(
                rule_code="CF-02",
                title=r_cf02.title,
                formula=r_cf02.formula_description,
                status="flagged" if flagged_cf02 else "passed",
                details="Wall-thickness uniformity and thick-junction risk evaluated.",
            )
        )

    return evaluations, findings


AGENT_ROUTER: dict[
    ProcessType,
    tuple[
        str,
        Any,
    ],
] = {
    "cnc_machining": ("CNC Machining Agent", _run_cnc_agent),
    "sheet_metal": ("Sheet Metal Agent", _run_sheet_metal_agent),
    "casting_forging": ("Casting & Forging Agent", _run_casting_agent),
}


def execute_dfm_domain_agent(
    *,
    drawing_id: str,
    process_type: ProcessType,
    pages: list[DrawingPageOut],
    ocr_blocks: list[OcrBlockOut],
    db_rules: list[DfmRuleOut],
) -> tuple[str, list[dict[str, Any]], list[DfmCheckEvaluation], list[DfmFindingOut]]:
    """Route confirmed process to its dedicated M17 Domain Agent (CNC, Sheet Metal, or Casting/Forging)."""
    geometries: list[ExtractedGeometry] = []
    for p in pages:
        if p.preprocessed_image_path:
            img_path = Path(p.preprocessed_image_path)
            if img_path.exists():
                page_blocks = [b for b in ocr_blocks if b.page_number == p.page_number]
                geometries.append(extract_page_geometry(img_path, p.page_number, page_blocks))

    rules_map = _select_rules_for_process(db_rules, process_type)
    route = AGENT_ROUTER.get(process_type)
    if route is not None:
        agent_name, agent_fn = route
        evaluations, findings = agent_fn(drawing_id, rules_map, ocr_blocks, geometries)
    else:
        agent_name = _AGENT_LABELS.get(process_type, "Manufacturing Domain Agent")
        evaluations = []
        findings = []

    geo_summaries = [g.summary for g in geometries]
    return agent_name, geo_summaries, evaluations, findings
