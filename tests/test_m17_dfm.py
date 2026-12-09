from __future__ import annotations

from pathlib import Path

from app.models.schemas import DrawingPageOut, DrawingRecordOut, OcrBlockOut
from app.routers.m17 import _build_sample_blueprint_image
from app.services.dfm_agents import execute_dfm_domain_agent
from app.services.geometry_extractor import extract_page_geometry
from app.services.report_export import generate_dfm_csv, generate_dfm_pdf


def _make_block(text: str, category: str = "general", y: float = 200.0) -> OcrBlockOut:
    return OcrBlockOut(
        id="blk-1",
        drawing_id="dwg-1",
        page_id="page-1",
        page_number=1,
        text=text,
        normalized_text=text,
        confidence=0.95,
        bbox_x=150.0,
        bbox_y=y,
        bbox_w=240.0,
        bbox_h=30.0,
        source_type="ocr",
        category=category,  # type: ignore[arg-type]
    )


def test_cnc_agent_flags_undersized_corner_and_tap_clearance(tmp_path: Path) -> None:
    img_path = tmp_path / "cnc.png"
    _build_sample_blueprint_image(img_path, process="cnc_machining")

    blocks = [
        _make_block("140.0 +/-0.05 MM", "tolerance", 140),
        _make_block("POCKET CORNER R0.8", "dimension", 420),
        _make_block("2X M8x1.25 TAP DEPTH 16", "thread", 780),
    ]
    pages = [
        DrawingPageOut(
            id="page-1",
            drawing_id="dwg-1",
            page_number=1,
            dpi=300,
            width_px=1600,
            height_px=1100,
            preprocessed_image_path=str(img_path),
        )
    ]

    agent_name, geo, evals, findings = execute_dfm_domain_agent(
        drawing_id="dwg-1",
        process_type="cnc_machining",
        pages=pages,
        ocr_blocks=blocks,
        db_rules=[],
    )

    assert agent_name == "CNC Machining Agent"
    assert geo[0]["holes_detected"] >= 4
    codes = {f.rule_code for f in findings}
    assert "CNC-01" in codes
    assert "CNC-02" in codes
    assert any(e.status == "flagged" for e in evals)


def test_sheet_metal_agent_detects_hole_to_edge_and_bend_violations(tmp_path: Path) -> None:
    img_path = tmp_path / "sheet.png"
    _build_sample_blueprint_image(img_path, process="sheet_metal")

    blocks = [
        _make_block("220.0 MM", "dimension", 150),
        _make_block("2. SHEET THK: 3.0 MM", "material", 420),
        _make_block("BEND RADIUS R3.0", "dimension", 220),
    ]
    geo = extract_page_geometry(img_path, 1, blocks)
    assert geo.holes
    assert geo.bend_line_count >= 1

    pages = [
        DrawingPageOut(
            id="page-1",
            drawing_id="dwg-1",
            page_number=1,
            dpi=300,
            width_px=1600,
            height_px=1100,
            preprocessed_image_path=str(img_path),
        )
    ]
    agent_name, _, _, findings = execute_dfm_domain_agent(
        drawing_id="dwg-1",
        process_type="sheet_metal",
        pages=pages,
        ocr_blocks=blocks,
        db_rules=[],
    )

    assert agent_name == "Sheet Metal Agent"
    codes = {f.rule_code for f in findings}
    assert "SM-01" in codes or "SM-02" in codes


def test_casting_agent_flags_insufficient_draft_and_wall_ratio(tmp_path: Path) -> None:
    img_path = tmp_path / "cast.png"
    _build_sample_blueprint_image(img_path, process="casting_forging")

    blocks = [
        _make_block("180.0 MM", "dimension", 140),
        _make_block("DRAFT 0.5 DEG EXTERNAL", "note", 740),
        _make_block("WALL 4.0 MM", "dimension", 420),
        _make_block("BOSS WALL 12.0 MM", "dimension", 320),
    ]
    pages = [
        DrawingPageOut(
            id="page-1",
            drawing_id="dwg-1",
            page_number=1,
            dpi=300,
            width_px=1600,
            height_px=1100,
            preprocessed_image_path=str(img_path),
        )
    ]

    agent_name, _, _, findings = execute_dfm_domain_agent(
        drawing_id="dwg-1",
        process_type="casting_forging",
        pages=pages,
        ocr_blocks=blocks,
        db_rules=[],
    )

    assert agent_name == "Casting & Forging Agent"
    codes = {f.rule_code for f in findings}
    assert "CF-01" in codes
    assert "CF-02" in codes


def test_pdf_and_csv_report_generation(tmp_path: Path) -> None:
    img_path = tmp_path / "cnc.png"
    _build_sample_blueprint_image(img_path, process="cnc_machining")

    drawing = DrawingRecordOut(
        id="dwg-1",
        filename="sample_cnc_bracket.png",
        file_type="png",
        file_size_bytes=1024,
        page_count=1,
        predicted_process="cnc_machining",
        confirmed_process="cnc_machining",
    )
    pages = [
        DrawingPageOut(
            id="page-1",
            drawing_id="dwg-1",
            page_number=1,
            dpi=300,
            width_px=1600,
            height_px=1100,
            preprocessed_image_path=str(img_path),
        )
    ]
    blocks = [_make_block("POCKET CORNER R0.8", "dimension", 420)]
    _, _, _, findings = execute_dfm_domain_agent(
        drawing_id="dwg-1",
        process_type="cnc_machining",
        pages=pages,
        ocr_blocks=blocks,
        db_rules=[],
    )

    csv_bytes = generate_dfm_csv(drawing, findings)
    assert b"CNC-01" in csv_bytes

    pdf_bytes = generate_dfm_pdf(drawing, pages, findings)
    assert pdf_bytes.startswith(b"%PDF")


def test_real_iso_cad_ocr_normalization_and_border_exclusion() -> None:
    from app.services.geometry_extractor import _is_border_grid_or_title_box
    from app.services.ocr_classifier import predict_manufacturing_process

    noisy_ocr = (
        "miled\nRa32\n4XM6X10.12DEEP\n018THRU\n"
        "Material:Aluminium\nGeneraltolorance:1SO02768-mk\nALLDIMENSIONSINMM"
    )
    pred = predict_manufacturing_process(noisy_ocr)
    assert pred.predicted_process == "cnc_machining"
    assert pred.confidence >= 0.85
    assert "cnc_machining" in pred.process_scores
    assert "sheet_metal" in pred.process_scores
    assert "casting_forging" in pred.process_scores
    assert pred.process_scores["cnc_machining"] > pred.process_scores["sheet_metal"]
    assert "Detected CNC Machining" in pred.confirmation_prompt

    # Right-margin zone ruler cell (like F/E border grid) and title block must be excluded
    assert _is_border_grid_or_title_box(2280, 1480, 80, 110, 2400, 1916) is True
    assert _is_border_grid_or_title_box(1300, 1300, 850, 500, 2400, 1916) is True
    # Actual internal part view stays included
    assert _is_border_grid_or_title_box(455, 1004, 397, 473, 2400, 1916) is False


def test_block_mapper_populates_and_validates_dedicated_tables() -> None:
    from app.models.schemas import OcrBlockCreate
    from app.services.block_mapper import map_and_validate_blocks

    blocks = [
        OcrBlockCreate(
            page_number=1,
            text="PART NO: M17-BRKT-004 DWG NO: DWG-2026-017 REV: B SCALE: 1:1 UNITS: MM",
            normalized_text="PART NO: M17-BRKT-004 DWG NO: DWG-2026-017 REV: B SCALE: 1:1 UNITS: MM",
            confidence=0.95,
            bbox_x=970,
            bbox_y=800,
            bbox_w=400,
            bbox_h=120,
            category="title_block",
        ),
        OcrBlockCreate(
            page_number=1,
            text="1. ALL DIMENSIONS IN MM PER ISO 2768-mK",
            normalized_text="1. ALL DIMENSIONS IN MM PER ISO 2768-mK",
            confidence=0.92,
            bbox_x=960,
            bbox_y=360,
            bbox_w=320,
            bbox_h=28,
            category="note",
        ),
        OcrBlockCreate(
            page_number=1,
            text="140.0 +/-0.05 MM",
            normalized_text="140.0 +/-0.05 MM",
            confidence=0.94,
            bbox_x=430,
            bbox_y=145,
            bbox_w=200,
            bbox_h=28,
            category="tolerance",
        ),
        OcrBlockCreate(
            page_number=1,
            text="PERPENDICULARITY 0.2 DATUM B",
            normalized_text="PERPENDICULARITY 0.2 DATUM B",
            confidence=0.90,
            bbox_x=150,
            bbox_y=120,
            bbox_w=180,
            bbox_h=28,
            category="gdt",
        ),
        OcrBlockCreate(
            page_number=1,
            text="MATERIAL: AL 6061-T6",
            normalized_text="MATERIAL: AL 6061-T6",
            confidence=0.96,
            bbox_x=960,
            bbox_y=320,
            bbox_w=220,
            bbox_h=28,
            category="material",
        ),
    ]

    mapped = map_and_validate_blocks("dwg-test-1", blocks)
    assert len(mapped["title_block"]) == 1
    tb = mapped["title_block"][0]
    assert tb["part_number"] == "M17-BRKT-004"
    assert tb["drawing_number"] == "DWG-2026-017"
    assert tb["revision_details"] == "B"
    assert tb["is_valid"] is True

    assert len(mapped["notes_block"]) == 1
    assert "ISO 2768-mK" in mapped["notes_block"][0]["standard_refs"]

    assert len(mapped["dimension_block"]) == 1
    assert mapped["dimension_block"][0]["nominal_value"] == 140.0
    assert mapped["dimension_block"][0]["upper_tol"] == 0.05

    assert len(mapped["gdt_block"]) == 1
    assert mapped["gdt_block"][0]["characteristic"] == "perpendicularity"
    assert mapped["gdt_block"][0]["datum_refs"] == ["B"]

    assert len(mapped["material_finish_block"]) == 1
    assert mapped["material_finish_block"][0]["material_spec"] == "MATERIAL: AL 6061-T6"
