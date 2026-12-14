from __future__ import annotations

import re
from typing import Any
from pydantic import BaseModel, Field

from app.models.schemas import (
    DfmCheckEvaluation,
    DfmFindingOut,
    DfmRuleOut,
    DrawingPageOut,
    OcrBlockOut,
)
from app.services.geometry_extractor import ExtractedGeometry
from app.services.sheet_metal.dfm.rule_context import (
    MachineConstraints,
    SheetMetalRuleContext,
    UnifiedEvidence,
)
from app.services.sheet_metal.dfm.rule_engine import run_sheet_metal_dfm_engine
from app.services.sheet_metal.dfm.rule_result import RuleEvaluationResult, Verdict
from app.services.sheet_metal.dfm.unit_converter import convert_length
from app.services.sheet_metal.freecad_mcp import FreeCADInspectionResult, FreeCADMCPClient


class SheetMetalInspectionReport(BaseModel):
    drawing_interpretation: dict[str, Any] = Field(default_factory=dict)
    detected_sheet_metal_features: list[UnifiedEvidence] = Field(default_factory=list)
    feature_measurements: dict[str, Any] = Field(default_factory=dict)
    bend_analysis: list[RuleEvaluationResult] = Field(default_factory=list)
    hole_analysis: list[RuleEvaluationResult] = Field(default_factory=list)
    cutout_analysis: list[RuleEvaluationResult] = Field(default_factory=list)
    relief_analysis: list[RuleEvaluationResult] = Field(default_factory=list)
    material_analysis: list[RuleEvaluationResult] = Field(default_factory=list)
    manufacturing_feasibility: list[RuleEvaluationResult] = Field(default_factory=list)
    dfm_rule_findings: list[RuleEvaluationResult] = Field(default_factory=list)
    redline_annotations: list[DfmFindingOut] = Field(default_factory=list)
    engineering_recommendations: list[str] = Field(default_factory=list)
    final_inspection_verdict: Verdict = "NOT_EVALUABLE"
    mcp_status: dict[str, Any] = Field(default_factory=dict)
    conflicts: list[str] = Field(default_factory=list)


def _extract_thickness_candidates(
    ocr_blocks: list[OcrBlockOut],
    mcp_res: FreeCADInspectionResult,
) -> list[tuple[float, str, OcrBlockOut | None]]:
    candidates: list[tuple[float, str, OcrBlockOut | None]] = []
    if mcp_res.connected and mcp_res.thickness_mm is not None and mcp_res.thickness_mm > 0:
        candidates.append((round(mcp_res.thickness_mm, 4), "freecad_mcp", None))

    for b in ocr_blocks:
        m = re.search(
            r"(?:SHEET\s*)?(?:THK|THICKNESS)\s*[:=]?\s*(\d+(?:[.,]\d+)?)\s*(MM|CM|IN|INCH|INCHES)?\b",
            b.text,
            re.I,
        )
        if m:
            raw_val = float(m.group(1).replace(",", "."))
            unit = (m.group(2) or "mm").lower()
            val_mm = convert_length(raw_val, unit, "mm")
            if val_mm > 0:
                candidates.append((val_mm, f"ocr:page_{b.page_number}", b))
    return candidates


def _extract_material_candidates(
    ocr_blocks: list[OcrBlockOut],
    mcp_res: FreeCADInspectionResult,
) -> list[tuple[str, str]]:
    candidates: list[tuple[str, str]] = []
    if mcp_res.connected and mcp_res.material_name:
        candidates.append((mcp_res.material_name.strip(), "freecad_mcp"))

    for b in ocr_blocks:
        m = re.search(r"\bMATERIAL\s*[:=\-]\s*([A-Z0-9][A-Z0-9 \-./]{1,40})", b.text, re.I)
        if m:
            val = re.sub(r"\s*\(.*?\)\s*$", "", m.group(1)).strip()
            if val and val.upper() not in ("PART NAME", "MATERIAL"):
                candidates.append((val, f"ocr:page_{b.page_number}"))
    return candidates


def _extract_bend_radius_candidates(
    ocr_blocks: list[OcrBlockOut],
    mcp_res: FreeCADInspectionResult,
) -> list[tuple[float, str, OcrBlockOut | None]]:
    candidates: list[tuple[float, str, OcrBlockOut | None]] = []
    if mcp_res.connected:
        for feat in mcp_res.features:
            if feat.feature_type == "bend" and "bendradius" in feat.dimensions_mm:
                candidates.append((float(feat.dimensions_mm["bendradius"]), "freecad_mcp", None))

    for b in ocr_blocks:
        # Match "BEND RADIUS R3.0", "BEND RADII: R2.5", "BEND UP 90° R2.5"
        m = re.search(r"\bBEND\b[^\n]*?\bR\s*(\d+(?:[.,]\d+)?)\b", b.text, re.I)
        if not m:
            m = re.search(r"\bBEND\s*(?:RADIUS|RAD)\s*[:=]?\s*R?\s*(\d+(?:[.,]\d+)?)\b", b.text, re.I)
        if m:
            val = float(m.group(1).replace(",", "."))
            if val > 0:
                candidates.append((val, f"ocr:page_{b.page_number}", b))
    return candidates


def _resolve_numeric_conflict(
    label: str,
    candidates: list[tuple[float, str, Any]],
) -> tuple[float | None, bool, list[str]]:
    if not candidates:
        return None, False, []
    vals = [c[0] for c in candidates]
    if max(vals) - min(vals) > max(0.05, 0.05 * min(vals)):
        sources = ", ".join(f"{v} mm ({src})" for v, src, _ in candidates)
        return vals[0], True, [f"Conflicting {label} measurements: {sources}. Never guessed."]
    return vals[0], False, []


def run_sheet_metal_master_agent(
    *,
    drawing_id: str,
    tenant_id: str = "default",
    pages: list[DrawingPageOut],
    ocr_blocks: list[OcrBlockOut],
    geometries: list[ExtractedGeometry],
    db_rules: list[DfmRuleOut],
    mcp_client: FreeCADMCPClient | None = None,
    machine_constraints: MachineConstraints | None = None,
) -> tuple[list[DfmCheckEvaluation], list[DfmFindingOut], SheetMetalInspectionReport]:
    """
    Sheet Metal Master Agent coordinating 12 specialized intelligence roles,
    optional FreeCAD MCP CAD inspection, and the deterministic Python DFM rule engine.
    """
    # 1. Optional FreeCAD MCP inspection (read-only, graceful fallback)
    client = mcp_client or FreeCADMCPClient()
    mcp_res = client.inspect_document()

    conflicts: list[str] = []

    # 2. Material & Thickness Intelligence + Conflict Resolution
    thk_cands = _extract_thickness_candidates(ocr_blocks, mcp_res)
    thickness_mm, thk_conflict, thk_msgs = _resolve_numeric_conflict("sheet thickness", thk_cands)
    conflicts.extend(thk_msgs)
    thickness_calibrated = thickness_mm is not None and thickness_mm > 0

    mat_cands = _extract_material_candidates(ocr_blocks, mcp_res)
    material_name: str | None = mat_cands[0][0] if mat_cands else None
    mat_conflict = len({m[0].upper() for m in mat_cands}) > 1
    if mat_conflict:
        conflicts.append(
            "Conflicting material specifications: " + ", ".join(f"{m} ({s})" for m, s in mat_cands)
        )

    # 3. Bend Intelligence
    br_cands = _extract_bend_radius_candidates(ocr_blocks, mcp_res)
    bend_radius_mm, br_conflict, br_msgs = _resolve_numeric_conflict("bend radius", br_cands)
    conflicts.extend(br_msgs)

    # 4. Build Unified Evidence & Spatial Feature Lists (Geometry + OCR + MCP)
    unified_features: list[UnifiedEvidence] = []
    holes_ctx: list[dict[str, Any]] = []
    bends_ctx: list[dict[str, Any]] = []
    cutouts_ctx: list[dict[str, Any]] = []
    slots_ctx: list[dict[str, Any]] = []
    reliefs_ctx: list[dict[str, Any]] = []
    flanges_ctx: list[dict[str, Any]] = []
    part_bounds_mm: list[dict[str, float]] = []

    primary_scale_source = geometries[0].scale_source if geometries else ("freecad_mcp" if mcp_res.connected else "unavailable")
    primary_mm_per_px = geometries[0].mm_per_px if geometries else None

    for geo in geometries:
        is_cal = geo.scale_source == "ocr_calibrated"
        detail_blocks = [
            b for b in ocr_blocks
            if b.page_number == geo.page_number and re.search(r"\bDETAIL\b", b.text, re.I)
        ]
        for idx, h in enumerate(geo.holes, start=1):
            # Exclude circular DETAIL view callout frames enclosing "DETAIL B" text
            if any(
                h.bbox.get("x", 0) <= db.bbox_x + db.bbox_w
                and h.bbox.get("x", 0) + h.bbox.get("w", 0) >= db.bbox_x
                and h.bbox.get("y", 0) <= db.bbox_y + db.bbox_h
                and h.bbox.get("y", 0) + h.bbox.get("h", 0) >= db.bbox_y
                and h.diameter_mm > 35.0
                for db in detail_blocks
            ):
                continue
            fid = f"hole-p{geo.page_number}-{idx}"
            bbox_mm = {
                "x": round(h.bbox.get("x", 0.0) * geo.mm_per_px, 2),
                "y": round(h.bbox.get("y", 0.0) * geo.mm_per_px, 2),
                "w": round(h.bbox.get("w", 0.0) * geo.mm_per_px, 2),
                "h": round(h.bbox.get("h", 0.0) * geo.mm_per_px, 2),
            }
            holes_ctx.append(
                {
                    "feature_id": fid,
                    "page_number": geo.page_number,
                    "diameter_mm": h.diameter_mm,
                    "cx_mm": round(h.cx * geo.mm_per_px, 2),
                    "cy_mm": round(h.cy * geo.mm_per_px, 2),
                    "edge_clearance_mm": h.edge_clearance_mm,
                    "bend_clearance_mm": h.bend_clearance_mm,
                    "bbox": {**h.bbox, "page_number": geo.page_number},
                    "bbox_mm": bbox_mm,
                    "calibrated": is_cal,
                    "source": "shapely_2d",
                    "evidence": [f"Ø{h.diameter_mm} mm, edge={h.edge_clearance_mm} mm, bend={h.bend_clearance_mm} mm"],
                }
            )
            unified_features.append(
                UnifiedEvidence(
                    drawing_id=drawing_id,
                    page_number=geo.page_number,
                    feature_id=fid,
                    feature_type="hole",
                    bbox=h.bbox,
                    pixel_coordinates={"cx": h.cx, "cy": h.cy, "r_px": h.radius_px},
                    measured_dimensions={"diameter_mm": h.diameter_mm},
                    calibration_status=geo.scale_source,
                    confidence=0.85 if is_cal else 0.50,
                    uncertainty_flags=[] if is_cal else ["Uncalibrated pixel scale"],
                    source_agent="Hole and Cutout Intelligence Agent",
                    source_reference=f"page_{geo.page_number}",
                )
            )

        for idx, p in enumerate(geo.pockets, start=1):
            fid = f"cutout-p{geo.page_number}-{idx}"
            bbox_mm = {
                "x": round(p.bbox.get("x", 0.0) * geo.mm_per_px, 2),
                "y": round(p.bbox.get("y", 0.0) * geo.mm_per_px, 2),
                "w": p.width_mm,
                "h": p.height_mm,
            }
            cutouts_ctx.append(
                {
                    "feature_id": fid,
                    "page_number": geo.page_number,
                    "width_mm": p.width_mm,
                    "height_mm": p.height_mm,
                    "bbox": {**p.bbox, "page_number": geo.page_number},
                    "bbox_mm": bbox_mm,
                    "source": "shapely_2d",
                    "evidence": [f"Cutout {p.width_mm}x{p.height_mm} mm"],
                }
            )
            unified_features.append(
                UnifiedEvidence(
                    drawing_id=drawing_id,
                    page_number=geo.page_number,
                    feature_id=fid,
                    feature_type="cutout",
                    bbox=p.bbox,
                    measured_dimensions={"width_mm": p.width_mm, "height_mm": p.height_mm},
                    calibration_status=geo.scale_source,
                    confidence=0.80 if is_cal else 0.45,
                    source_agent="Hole and Cutout Intelligence Agent",
                    source_reference=f"page_{geo.page_number}",
                )
            )

    # OCR-derived bends, slots, reliefs, flanges
    seen_bend_sigs: set[tuple[int, float | None, float | None]] = set()
    for b in ocr_blocks:
        if re.search(r"\bBEND\b", b.text, re.I) and not re.search(r"\bBEND\s+RELIEF\b|^\s*\d+\.\s+", b.text, re.I):
            ang_m = re.search(r"(\d+(?:\.\d+)?)\s*(?:°|DEG)", b.text, re.I)
            rad_m = re.search(r"\bR\s*(\d+(?:[.,]\d+)?)\b", b.text, re.I)
            ang_v = float(ang_m.group(1)) if ang_m else None
            rad_v = float(rad_m.group(1).replace(",", ".")) if rad_m else bend_radius_mm
            sig = (b.page_number, ang_v, rad_v)
            if sig not in seen_bend_sigs:
                seen_bend_sigs.add(sig)
                fid = f"bend-ocr-{len(bends_ctx)+1}"
                bends_ctx.append(
                    {
                        "feature_id": fid,
                        "page_number": b.page_number,
                        "bend_radius_mm": rad_v,
                        "angle_deg": ang_v,
                        "bbox": {"x": b.bbox_x, "y": b.bbox_y, "w": b.bbox_w, "h": b.bbox_h, "page_number": b.page_number},
                        "source": "ocr",
                        "evidence": [b.text],
                    }
                )
        # Match slot dimensions after stripping leading quantity prefix like "2x "
        slot_clean = re.sub(r"^\s*\d+\s*[xX×]\s+", "", b.text)
        if re.search(r"\bSLOT\b|\d+(?:\.\d+)?\s*[xX×]\s*\d+(?:\.\d+)?", slot_clean, re.I):
            sm = re.search(r"(\d+(?:[.,]\d+)?)\s*[xX×]\s*(\d+(?:[.,]\d+)?)", slot_clean)
            if sm and not re.search(r"\bM\d+", b.text, re.I):
                d1, d2 = float(sm.group(1).replace(",", ".")), float(sm.group(2).replace(",", "."))
                slots_ctx.append(
                    {
                        "feature_id": f"slot-ocr-{len(slots_ctx)+1}",
                        "page_number": b.page_number,
                        "width_mm": min(d1, d2),
                        "length_mm": max(d1, d2),
                        "bbox": {"x": b.bbox_x, "y": b.bbox_y, "w": b.bbox_w, "h": b.bbox_h, "page_number": b.page_number},
                        "source": "ocr",
                        "evidence": [b.text],
                    }
                )
        if re.search(r"\b(?:RELIEF|NOTCH)\b", b.text, re.I):
            wm = re.search(r"(\d+(?:[.,]\d+)?)\s*MM", b.text, re.I)
            reliefs_ctx.append(
                {
                    "feature_id": f"relief-ocr-{len(reliefs_ctx)+1}",
                    "page_number": b.page_number,
                    "width_mm": float(wm.group(1).replace(",", ".")) if wm else None,
                    "bbox": {"x": b.bbox_x, "y": b.bbox_y, "w": b.bbox_w, "h": b.bbox_h, "page_number": b.page_number},
                    "source": "ocr",
                    "evidence": [b.text],
                }
            )
        if re.search(r"\bFLANGE\b", b.text, re.I):
            hm = re.search(r"(\d+(?:[.,]\d+)?)\s*MM", b.text, re.I)
            flanges_ctx.append(
                {
                    "feature_id": f"flange-ocr-{len(flanges_ctx)+1}",
                    "page_number": b.page_number,
                    "height_mm": float(hm.group(1).replace(",", ".")) if hm else None,
                    "bbox": {"x": b.bbox_x, "y": b.bbox_y, "w": b.bbox_w, "h": b.bbox_h, "page_number": b.page_number},
                    "source": "ocr",
                    "evidence": [b.text],
                }
            )

    # Ensure bend_line_count from geometry also creates bend context if no OCR bend text existed
    if not bends_ctx and any(g.bend_line_count > 0 for g in geometries):
        bends_ctx.append(
            {
                "feature_id": "bend-geo-1",
                "page_number": geometries[0].page_number,
                "bend_radius_mm": bend_radius_mm,
                "source": "geometry",
                "evidence": [f"Detected {sum(g.bend_line_count for g in geometries)} bend line(s) in 2D geometry"],
            }
        )

    # Incorporate FreeCAD MCP CAD features if connected
    if mcp_res.connected:
        for feat in mcp_res.features:
            unified_features.append(
                UnifiedEvidence(
                    drawing_id=drawing_id,
                    page_number=1,
                    feature_id=feat.object_name,
                    feature_type=feat.feature_type,
                    cad_coordinates=feat.bbox_mm or None,
                    measured_dimensions=feat.dimensions_mm,
                    calibration_status="cad_native",
                    confidence=0.98,
                    source_agent="Geometry Intelligence Agent (FreeCAD MCP)",
                    source_reference=feat.source_reference,
                )
            )

    ctx = SheetMetalRuleContext(
        drawing_id=drawing_id,
        tenant_id=tenant_id,
        thickness_mm=thickness_mm,
        thickness_calibrated=thickness_calibrated,
        thickness_conflict=thk_conflict,
        material=material_name,
        material_category=material_name,
        material_conflict=mat_conflict,
        bend_radius_mm=bend_radius_mm,
        bend_radius_conflict=br_conflict,
        scale_source=primary_scale_source,
        mm_per_px=primary_mm_per_px,
        mcp_connected=mcp_res.connected,
        mcp_document=mcp_res.document_name,
        machine=machine_constraints or MachineConstraints(),
        features=unified_features,
        conflicts=conflicts,
        ocr_texts=[b.text for b in ocr_blocks],
        part_bounds_mm=part_bounds_mm,
        holes=holes_ctx,
        bends=bends_ctx,
        cutouts=cutouts_ctx,
        slots=slots_ctx,
        reliefs=reliefs_ctx,
        flanges=flanges_ctx,
    )

    # 5. Execute Python DFM Rule Engine
    rule_results = run_sheet_metal_dfm_engine(ctx, db_rules=db_rules)

    # 6. Build backward-compatible DfmCheckEvaluation & DfmFindingOut redlines
    evaluations: list[DfmCheckEvaluation] = []
    findings: list[DfmFindingOut] = []
    recommendations: list[str] = []

    by_rule: dict[str, list[RuleEvaluationResult]] = {}
    for res in rule_results:
        by_rule.setdefault(res.rule_id, []).append(res)

    rule_id_map = {r.rule_code: r.id for r in db_rules}
    for r_code, r_list in by_rule.items():
        has_fail = any(x.verdict == "FAIL" for x in r_list)
        has_review = any(x.verdict == "REVIEW" for x in r_list)
        flagged = has_fail or has_review
        first = r_list[0]
        evaluations.append(
            DfmCheckEvaluation(
                rule_code=r_code,
                title=first.rule_name or r_code,
                formula=first.expected_value,
                status="flagged" if flagged else "passed",
                details=first.explanation,
            )
        )
        for item in r_list:
            if item.verdict in ("FAIL", "REVIEW"):
                if item.recommended_correction and item.recommended_correction not in recommendations:
                    recommendations.append(item.recommended_correction)
                findings.append(
                    DfmFindingOut(
                        drawing_id=drawing_id,
                        rule_id=rule_id_map.get(r_code),
                        page_number=item.page_number,
                        rule_code=r_code,
                        title=item.rule_name or r_code,
                        severity=item.severity,
                        measured_value=item.actual_value if isinstance(item.actual_value, (int, float)) else None,
                        threshold_limit=item.applicable_threshold if isinstance(item.applicable_threshold, (int, float)) else None,
                        unit=item.unit,
                        bbox=item.bbox,
                        ai_advice=item.recommended_correction or item.explanation,
                    )
                )

    verdicts = {r.verdict for r in rule_results}
    if "FAIL" in verdicts:
        final_verdict: Verdict = "FAIL"
    elif "REVIEW" in verdicts:
        final_verdict = "REVIEW"
    elif "PASS" in verdicts:
        final_verdict = "PASS"
    else:
        final_verdict = "NOT_EVALUABLE"

    report = SheetMetalInspectionReport(
        drawing_interpretation={
            "page_count": len(pages),
            "ocr_blocks": len(ocr_blocks),
            "scale_source": primary_scale_source,
            "mm_per_px": primary_mm_per_px,
            "thickness_mm": thickness_mm,
            "material": material_name,
            "bend_radius_mm": bend_radius_mm,
        },
        detected_sheet_metal_features=unified_features,
        feature_measurements={
            "holes": len(holes_ctx),
            "bends": len(bends_ctx),
            "cutouts": len(cutouts_ctx),
            "slots": len(slots_ctx),
            "reliefs": len(reliefs_ctx),
            "flanges": len(flanges_ctx),
        },
        bend_analysis=[r for r in rule_results if r.category == "bend"],
        hole_analysis=[r for r in rule_results if r.category == "hole"],
        cutout_analysis=[r for r in rule_results if r.category == "cutout"],
        relief_analysis=[r for r in rule_results if r.category == "relief"],
        material_analysis=[r for r in rule_results if r.category == "material"],
        manufacturing_feasibility=[r for r in rule_results if r.category == "manufacturing"],
        dfm_rule_findings=rule_results,
        redline_annotations=findings,
        engineering_recommendations=recommendations,
        final_inspection_verdict=final_verdict,
        mcp_status={
            "connected": mcp_res.connected,
            "server_url": mcp_res.server_url,
            "document_name": mcp_res.document_name,
            "error": mcp_res.error,
        },
        conflicts=conflicts,
    )
    return evaluations, findings, report
