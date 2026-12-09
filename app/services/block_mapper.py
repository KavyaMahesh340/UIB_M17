from __future__ import annotations

import re
from typing import Any

from app.models.schemas import OcrBlockCreate


def _bbox_dict(b: OcrBlockCreate) -> dict[str, Any]:
    return {"x": b.bbox_x, "y": b.bbox_y, "w": b.bbox_w, "h": b.bbox_h}


def _map_title_blocks(
    drawing_id: str, blocks: list[OcrBlockCreate]
) -> list[dict[str, Any]]:
    """Aggregate and validate title-block fields per page into m17_title_blocks rows."""
    by_page: dict[int, list[OcrBlockCreate]] = {}
    for b in blocks:
        if b.category == "title_block" or re.search(
            r"\b(PART\s*NO|PART\s*\d+|DWG\s*NO|REV|SCALE|UNITS|DRAWN\s*BY|CHECKED\s*BY|APPROVED\s*BY|GENERAL\s*TOLERANCE)\b",
            b.text,
            re.I,
        ):
            by_page.setdefault(b.page_number, []).append(b)

    rows: list[dict[str, Any]] = []
    for page_num, tb_blocks in by_page.items():
        combined = "\n".join(b.text for b in tb_blocks)
        proj_m = re.search(r"\bPROJECT\s*(?:NAME)?\s*[:=]?\s*([A-Z0-9 ._-]+)", combined, re.I)
        title_m = re.search(r"\b(?:DRAWING\s*TITLE|TITLE)\s*[:=]?\s*([A-Z0-9 ._-]+)", combined, re.I)
        part_m = re.search(r"(?:PART\s*NO\s*[:=]?\s*([A-Z0-9._-]+)|\bPART\s*(\d+)\b)", combined, re.I)
        dwg_m = re.search(r"(?:DWG\s*NO|DRAWING\s*NO|DRAWING\s*NUMBER)\s*[:=]?\s*([A-Z0-9._-]+)", combined, re.I)
        rev_m = re.search(r"\bREV(?:ISION)?(?:\s*DETAILS)?\s*[:=]?\s*([A-Z0-9._-]+)\b", combined, re.I)
        scale_m = re.search(r"\bSCALE\s*[:=]?\s*([0-9]+\s*[:.]\s*[0-9]+)\b", combined, re.I)
        date_m = re.search(r"\bDATE\s*[:=]?\s*([0-9]{1,4}[./-][0-9]{1,2}[./-][0-9]{1,4})", combined, re.I)
        units_m = re.search(r"\bUNITS?\s*[:=]?\s*(MM|CM|IN|INCH)\b", combined, re.I)
        if not units_m and re.search(r"\bDIMENSIONS?\s+IN\s+(MM|IN)\b", combined, re.I):
            units_m = re.search(r"\bDIMENSIONS?\s+IN\s+(MM|IN)\b", combined, re.I)
        mat_m = re.search(r"\bMATERIAL\s*[:=]?\s*([A-Z0-9 .-]+)", combined, re.I)
        drawn_m = re.search(r"\bDRAWN\s*BY\s*[:=]?\s*([A-Z0-9 ._]+)", combined, re.I)
        chk_m = re.search(r"\bCHECKED\s*BY?\s*[:=]?\s*([A-Z0-9 ._]+)", combined, re.I)
        app_m = re.search(r"\bAPPROVED\s*BY\s*[:=]?\s*([A-Z0-9 ._]+)", combined, re.I)
        comp_m = re.search(r"\b(?:COMPANY|CONSULTANT)\s*[:=]?\s*([A-Z0-9 .&_]+)", combined, re.I)

        part_number = (part_m.group(1) or part_m.group(2)) if part_m else None
        drawing_number = dwg_m.group(1) if dwg_m else None
        revision = rev_m.group(1).strip() if rev_m else None
        scale = scale_m.group(1).replace(" ", "") if scale_m else None
        units = units_m.group(1).upper() if units_m else None
        material = mat_m.group(1).strip() if mat_m else None

        missing: list[str] = []
        if not part_number:
            missing.append("part_number")
        if not drawing_number:
            missing.append("drawing_number")
        if not revision:
            missing.append("revision")
        if not scale:
            missing.append("scale")
        if not units:
            missing.append("units")

        notes: list[str] = []
        if missing:
            notes.append(f"Missing mandatory title block fields: {', '.join(missing)}")
        else:
            notes.append("All mandatory title block fields present.")

        x0 = min(b.bbox_x for b in tb_blocks)
        y0 = min(b.bbox_y for b in tb_blocks)
        x1 = max(b.bbox_x + b.bbox_w for b in tb_blocks)
        y1 = max(b.bbox_y + b.bbox_h for b in tb_blocks)

        rows.append(
            {
                "drawing_id": drawing_id,
                "page_number": page_num,
                "project_name": proj_m.group(1).strip() if proj_m else None,
                "drawing_title": title_m.group(1).strip() if title_m else part_number,
                "part_number": part_number,
                "drawing_number": drawing_number,
                "revision_details": revision,
                "scale": scale,
                "date": date_m.group(1) if date_m else None,
                "units": units,
                "material": material,
                "drawn_by": drawn_m.group(1).strip() if drawn_m else None,
                "checked_by": chk_m.group(1).strip() if chk_m else None,
                "approved_by": app_m.group(1).strip() if app_m else None,
                "company_consultant": comp_m.group(1).strip() if comp_m else None,
                "raw_text": combined,
                "bbox": {"x": x0, "y": y0, "w": x1 - x0, "h": y1 - y0},
                "is_valid": len(missing) == 0,
                "missing_fields": missing,
                "validation_notes": notes,
            }
        )
    return rows


def _map_notes_blocks(
    drawing_id: str, blocks: list[OcrBlockCreate]
) -> list[dict[str, Any]]:
    """Map and validate engineering notes into m17_notes_blocks rows."""
    rows: list[dict[str, Any]] = []
    idx = 0
    for b in blocks:
        if b.category != "note" and not re.match(r"^\s*\d+\.\s*[A-Z]", b.text):
            continue
        idx += 1
        note_type = "general"
        if re.search(r"MATERIAL", b.text, re.I):
            note_type = "material"
        elif re.search(r"FINISH|ANODIZ|PLATING|COAT|Ra", b.text, re.I):
            note_type = "finish"
        elif re.search(r"TOLERANCE|ISO\s*2768", b.text, re.I):
            note_type = "tolerance"
        elif re.search(r"EDGE|DEBURR|CHAMFER", b.text, re.I):
            note_type = "edge_break"

        stds = re.findall(r"\b(?:ISO\s*\d+(?:-[A-Za-z]+)?|ASME\s*Y\d+(?:\.\d+)?|IS\s*\d+|ASTM\s*[A-Z]?\d+)\b", b.text, re.I)
        issues: list[str] = []
        if len(b.text.strip()) < 4:
            issues.append("Note text too short / truncated.")

        rows.append(
            {
                "drawing_id": drawing_id,
                "page_number": b.page_number,
                "note_index": idx,
                "note_text": b.text,
                "note_type": note_type,
                "standard_refs": stds,
                "bbox": _bbox_dict(b),
                "is_valid": len(issues) == 0,
                "validation_issues": issues,
            }
        )
    return rows


def _map_dimension_blocks(
    drawing_id: str, blocks: list[OcrBlockCreate]
) -> list[dict[str, Any]]:
    """Map and validate dimensions, tolerances, and threads into m17_dimension_blocks rows."""
    rows: list[dict[str, Any]] = []
    for b in blocks:
        if b.category not in ("dimension", "tolerance", "thread"):
            continue

        dim_type = "linear"
        if b.category == "thread":
            dim_type = "thread"
        elif b.category == "tolerance":
            dim_type = "tolerance"
        elif re.search(r"[Ø]|DIA", b.text, re.I):
            dim_type = "diameter"
        elif re.search(r"\bR\s*\d", b.text, re.I):
            dim_type = "radius"
        elif re.search(r"[°]|DEG", b.text, re.I):
            dim_type = "angle"

        nums = re.findall(r"\d+(?:[.,]\d+)?", b.text)
        nominal = float(nums[0].replace(",", ".")) if nums else None

        unit = None
        um = re.search(r"\b(MM|CM|IN|DEG)\b|[°]", b.text, re.I)
        if um:
            unit = "deg" if um.group(0) == "°" else um.group(1).lower()

        upper_tol = None
        lower_tol = None
        tm = re.search(r"(?:±|\+\s*/\s*-)\s*(\d+(?:[.,]\d+)?)", b.text)
        if tm:
            val = float(tm.group(1).replace(",", "."))
            upper_tol = val
            lower_tol = -val

        thread_m = re.search(r"\bM\d+(?:\.\d+)?(?:\s*[xX×]\s*\d+(?:\.\d+)?)?", b.text, re.I)
        issues: list[str] = []
        if nominal is not None and nominal <= 0:
            issues.append("Non-positive nominal dimension.")

        rows.append(
            {
                "drawing_id": drawing_id,
                "page_number": b.page_number,
                "raw_text": b.text,
                "dimension_type": dim_type,
                "nominal_value": nominal,
                "unit": unit,
                "upper_tol": upper_tol,
                "lower_tol": lower_tol,
                "thread_spec": thread_m.group(0) if thread_m else None,
                "bbox": _bbox_dict(b),
                "is_valid": len(issues) == 0,
                "validation_issues": issues,
            }
        )
    return rows


def _map_gdt_blocks(
    drawing_id: str, blocks: list[OcrBlockCreate]
) -> list[dict[str, Any]]:
    """Map and validate GD&T feature control frames into m17_gdt_blocks rows."""
    rows: list[dict[str, Any]] = []
    for b in blocks:
        if b.category != "gdt":
            continue
        char = "other"
        for key in ("flatness", "perpendicularity", "concentricity", "runout", "profile", "true position", "datum"):
            if key in b.text.lower():
                char = key.replace(" ", "_")
                break

        tol_m = re.search(r"(\d+(?:[.,]\d+)?)", b.text)
        tol_val = float(tol_m.group(1).replace(",", ".")) if tol_m else None
        datums = re.findall(r"\bDATUM\s*([A-Z])\b", b.text, re.I)
        mod_m = re.search(r"\b(MMC|LMC|RFS)\b", b.text, re.I)

        issues: list[str] = []
        if tol_val is None and char != "datum":
            issues.append("Missing GD&T tolerance value.")

        rows.append(
            {
                "drawing_id": drawing_id,
                "page_number": b.page_number,
                "raw_text": b.text,
                "characteristic": char,
                "tolerance_value": tol_val,
                "datum_refs": [d.upper() for d in datums],
                "modifier": mod_m.group(1).upper() if mod_m else None,
                "bbox": _bbox_dict(b),
                "is_valid": len(issues) == 0,
                "validation_issues": issues,
            }
        )
    return rows


def _map_material_finish_blocks(
    drawing_id: str, blocks: list[OcrBlockCreate]
) -> list[dict[str, Any]]:
    """Map and validate material and surface-finish blocks into m17_material_finish_blocks."""
    rows: list[dict[str, Any]] = []
    for b in blocks:
        if b.category not in ("material", "surface_finish"):
            continue
        ra_m = re.search(r"\bRa\s*(\d+(?:[.,]\d+)?)", b.text, re.I)
        ra_val = float(ra_m.group(1).replace(",", ".")) if ra_m else None

        coat_m = re.search(
            r"\b(ANODIZE[D]?|PASSIVAT(?:E|ION)|ZINC\s*PLAT(?:E|ED|ING)|POWDER\s*COAT|GALVANIZ(?:E|ED)|BLACK\s*OXIDE|MILLED|TURNED|GROUND)\b",
            b.text,
            re.I,
        )
        mat_spec = b.text if b.category == "material" else None
        rows.append(
            {
                "drawing_id": drawing_id,
                "page_number": b.page_number,
                "raw_text": b.text,
                "material_spec": mat_spec,
                "surface_finish_ra": ra_val,
                "coating_or_treatment": coat_m.group(1) if coat_m else None,
                "bbox": _bbox_dict(b),
                "is_valid": True,
                "validation_issues": [],
            }
        )
    return rows


def map_and_validate_blocks(
    drawing_id: str, blocks: list[OcrBlockCreate]
) -> dict[str, list[dict[str, Any]]]:
    """
    Map scanned OCR blocks into dedicated, validated Supabase table payloads:
    - m17_title_blocks
    - m17_notes_blocks
    - m17_dimension_blocks
    - m17_gdt_blocks
    - m17_material_finish_blocks
    """
    return {
        "title_block": _map_title_blocks(drawing_id, blocks),
        "notes_block": _map_notes_blocks(drawing_id, blocks),
        "dimension_block": _map_dimension_blocks(drawing_id, blocks),
        "gdt_block": _map_gdt_blocks(drawing_id, blocks),
        "material_finish_block": _map_material_finish_blocks(drawing_id, blocks),
    }
