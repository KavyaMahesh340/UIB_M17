from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock, patch

import httpx
import pytest

from app.models.schemas import DfmRuleOut, DrawingPageOut, OcrBlockOut
from app.services.geometry_extractor import DetectedHole, ExtractedGeometry
from app.services.sheet_metal.dfm.rule_context import MachineConstraints, SheetMetalRuleContext
from app.services.sheet_metal.dfm.rule_engine import run_sheet_metal_dfm_engine
from app.services.sheet_metal.dfm.unit_converter import convert_angle, convert_length
from app.services.sheet_metal.freecad_mcp import FreeCADMCPClient
from app.services.sheet_metal.master_agent import run_sheet_metal_master_agent


def _by_rule(results) -> dict[str, list]:
    out: dict[str, list] = {}
    for r in results:
        out.setdefault(r.rule_id, []).append(r)
    return out


def test_unit_converter_lengths_and_angles() -> None:
    assert convert_length(1.0, "in", "mm") == 25.4
    assert convert_length(2.5, "cm", "mm") == 25.0
    assert convert_length(50.8, "mm", "in") == 2.0
    assert round(convert_angle(1.0, "rad", "deg"), 2) == 57.30
    with pytest.raises(ValueError):
        convert_length(10.0, "furlong", "mm")
    with pytest.raises(ValueError):
        convert_angle(10.0, "grad", "deg")


def test_verdict_boundary_conditions_pass_fail_review_not_evaluable() -> None:
    # Exact threshold (edge_clearance == 4.0 >= 4.0) -> near-limit REVIEW (0% margin <= 5%)
    ctx_exact = SheetMetalRuleContext(
        drawing_id="dwg-1",
        thickness_mm=2.0,
        thickness_calibrated=True,
        bend_radius_mm=2.0,
        material="CRCA",
        scale_source="ocr_calibrated",
        holes=[{"feature_id": "h1", "diameter_mm": 6.0, "edge_clearance_mm": 4.0, "bend_clearance_mm": 10.0, "calibrated": True}],
    )
    res_exact = _by_rule(run_sheet_metal_dfm_engine(ctx_exact))
    assert res_exact["SM-01"][0].verdict == "REVIEW"  # exact limit
    assert res_exact["SM-02"][0].verdict == "PASS"    # 10.0 >= 2.5*2 + 2 = 7.0

    # Near threshold (4.1 vs 4.0 -> within 5% = 0.2) -> REVIEW
    ctx_near = ctx_exact.model_copy(update={"holes": [{"feature_id": "h1", "diameter_mm": 6.0, "edge_clearance_mm": 4.1, "calibrated": True}]})
    assert _by_rule(run_sheet_metal_dfm_engine(ctx_near))["SM-01"][0].verdict == "REVIEW"

    # Below threshold (3.5 < 4.0) -> FAIL
    ctx_fail = ctx_exact.model_copy(update={"holes": [{"feature_id": "h1", "diameter_mm": 6.0, "edge_clearance_mm": 3.5, "calibrated": True}]})
    assert _by_rule(run_sheet_metal_dfm_engine(ctx_fail))["SM-01"][0].verdict == "FAIL"

    # Above threshold (6.0 >= 4.0) -> PASS
    ctx_pass = ctx_exact.model_copy(update={"holes": [{"feature_id": "h1", "diameter_mm": 6.0, "edge_clearance_mm": 6.0, "calibrated": True}]})
    assert _by_rule(run_sheet_metal_dfm_engine(ctx_pass))["SM-01"][0].verdict == "PASS"


def test_missing_dimensions_and_missing_calibration_return_not_evaluable() -> None:
    ctx_uncal = SheetMetalRuleContext(
        drawing_id="dwg-uncal",
        thickness_mm=None,
        thickness_calibrated=False,
        scale_source="default_estimated",
        holes=[{"feature_id": "h1", "diameter_mm": 5.0, "edge_clearance_mm": 10.0, "calibrated": False}],
    )
    res = _by_rule(run_sheet_metal_dfm_engine(ctx_uncal))
    assert res["SM-01"][0].verdict == "NOT_EVALUABLE"
    assert res["SM-HOLE-01"][0].verdict == "NOT_EVALUABLE"
    assert res["SM-MAT-01"][0].verdict == "NOT_EVALUABLE"
    assert res["SM-BEND-01"][0].verdict == "NOT_EVALUABLE"


def test_all_sheet_metal_rule_categories_and_cross_feature() -> None:
    ctx = SheetMetalRuleContext(
        drawing_id="dwg-full",
        thickness_mm=2.0,
        thickness_calibrated=True,
        bend_radius_mm=1.5,
        material="AL 6061-T6",
        material_category="AL 6061-T6",
        scale_source="ocr_calibrated",
        part_bounds_mm=[{"w_mm": 400.0, "h_mm": 250.0}],
        machine=MachineConstraints(
            machine_name="amada_cell",
            configured=True,
            laser_max_sheet_x_mm=1500.0,
            punch_min_hole_mm=2.0,
            press_brake_max_bend_length_mm=1200.0,
        ),
        bends=[
            {"feature_id": "b1", "bend_radius_mm": 1.5, "angle_deg": 90.0, "edge_clearance_mm": 6.0, "length_mm": 300.0},
        ],
        holes=[
            {"feature_id": "h1", "diameter_mm": 6.0, "cx_mm": 50.0, "cy_mm": 50.0, "edge_clearance_mm": 8.0, "bend_clearance_mm": 12.0, "bbox_mm": {"x": 47, "y": 47, "w": 6, "h": 6}, "calibrated": True},
            {"feature_id": "h2", "diameter_mm": 6.0, "cx_mm": 58.0, "cy_mm": 50.0, "edge_clearance_mm": 8.0, "bend_clearance_mm": 12.0, "bbox_mm": {"x": 55, "y": 47, "w": 6, "h": 6}, "calibrated": True},
        ],
        cutouts=[
            {"feature_id": "c1", "edge_clearance_mm": 8.0, "bend_clearance_mm": 12.0, "bbox_mm": {"x": 100, "y": 100, "w": 40, "h": 30}},
            {"feature_id": "c2", "edge_clearance_mm": 8.0, "bend_clearance_mm": 12.0, "bbox_mm": {"x": 120, "y": 110, "w": 40, "h": 30}},  # overlaps c1!
        ],
        slots=[
            {"feature_id": "s1", "width_mm": 1.2, "length_mm": 25.0, "edge_clearance_mm": 3.0, "bend_clearance_mm": 5.0, "bbox_mm": {"x": 200, "y": 50, "w": 25, "h": 1.2}},
        ],
        reliefs=[
            {"feature_id": "rel1", "width_mm": 2.5, "depth_mm": 4.0},
        ],
        flanges=[
            {"feature_id": "f1", "height_mm": 6.0, "bbox_mm": {"x": 10, "y": 10, "w": 100, "h": 6}},
            {"feature_id": "f2", "height_mm": 15.0, "bbox_mm": {"x": 10, "y": 18, "w": 100, "h": 15}},
        ],
    )
    res = _by_rule(run_sheet_metal_dfm_engine(ctx))

    # Bend rules
    assert res["SM-BEND-01"][0].verdict == "PASS"     # 1.5 >= 1.0
    assert res["SM-BEND-02"][0].verdict == "FAIL"     # 1.5/2.0 = 0.75 < 1.0
    assert res["SM-BEND-03"][0].verdict == "PASS"     # 90 deg in [15, 165]
    assert res["SM-BEND-04"][0].verdict == "PASS"     # 6.0 >= 4.0
    assert res["SM-BEND-05"][0].verdict == "FAIL"     # AL 6061-T6 requires 1.5*2 = 3.0 > 1.5
    assert res["SM-BEND-06"][0].verdict == "PASS"     # 300 <= 1200

    # Hole rules
    assert res["SM-HOLE-01"][0].verdict == "PASS"     # 6.0 >= 1.5
    assert res["SM-HOLE-02"][0].verdict == "PASS"     # 6.0 >= 2.0
    assert res["SM-HOLE-03"][0].verdict == "FAIL"     # center dist 8 - 6 = 2.0 < 4.0
    assert res["SM-HOLE-04"][0].verdict == "PASS"     # spread 0.0 <= 0.5

    # Cutout rules (c1 overlaps c2 -> ligament 0.0 -> FAIL, and cross-feature overlap FAIL)
    assert res["SM-CUT-01"][0].verdict == "PASS"
    assert res["SM-CUT-02"][0].verdict == "PASS"
    assert res["SM-CUT-03"][0].verdict == "FAIL"
    assert any(r.verdict == "FAIL" for r in res["SM-XFT-01"])

    # Slot rules (width 1.2 < 2.0, aspect 20.8 > 10.0, clearances < req)
    assert res["SM-SLOT-01"][0].verdict == "FAIL"
    assert res["SM-SLOT-02"][0].verdict == "FAIL"
    assert all(r.verdict == "FAIL" for r in res["SM-SLOT-03"])

    # Relief & Flange rules
    assert res["SM-03"][0].verdict == "PASS"          # 2.5 >= 2.0
    assert res["SM-REL-02"][0].verdict == "PASS"      # 4.0 >= 3.5
    assert res["SM-FLG-01"][0].verdict == "FAIL"      # 6.0 < 4*2 + 1.5 = 9.5
    assert res["SM-FLG-02"][0].verdict == "FAIL"      # clearance 2.0 < 1.5*2.0 = 3.0

    # Material & Manufacturing
    assert res["SM-MAT-01"][0].verdict == "PASS"
    assert res["SM-MAT-02"][0].verdict == "PASS"
    assert all(r.verdict == "PASS" for r in res["SM-MFG-01"])


def test_unsupported_material_disabled_rule_and_client_thresholds() -> None:
    ctx = SheetMetalRuleContext(
        drawing_id="dwg-mat",
        thickness_mm=2.0,
        thickness_calibrated=True,
        material="CAST IRON GG25",
        holes=[{"feature_id": "h1", "diameter_mm": 6.0, "edge_clearance_mm": 5.0, "calibrated": True}],
    )
    custom_rules = [
        DfmRuleOut(
            tenant_id="acme_corp",
            process_type="sheet_metal",
            rule_code="SM-01",
            title="Custom Edge Rule",
            severity="critical",
            formula_description=">= 3.0 * thickness",
            thresholds={"thickness_multiplier": 3.0},
            is_active=True,
        ),
        DfmRuleOut(
            tenant_id="acme_corp",
            process_type="sheet_metal",
            rule_code="SM-HOLE-01",
            title="Disabled Hole Rule",
            severity="warning",
            thresholds={"min_hole_diameter_mm": 1.5},
            is_active=False,
        ),
    ]
    res = _by_rule(run_sheet_metal_dfm_engine(ctx, db_rules=custom_rules))
    assert res["SM-MAT-02"][0].verdict == "FAIL"
    assert res["SM-01"][0].verdict == "FAIL"          # 5.0 < 3.0 * 2.0 = 6.0
    assert "SM-HOLE-01" not in res                    # disabled rule skipped


def test_conflicting_measurements_produce_review_and_never_guess() -> None:
    blocks = [
        OcrBlockOut(page_number=1, text="1. SHEET THK: 2.0 MM", normalized_text="1. SHEET THK: 2.0 MM", confidence=0.95, bbox_x=10, bbox_y=10, bbox_w=100, bbox_h=20, category="material"),
        OcrBlockOut(page_number=1, text="THICKNESS: 3.0 MM", normalized_text="THICKNESS: 3.0 MM", confidence=0.92, bbox_x=10, bbox_y=40, bbox_w=100, bbox_h=20, category="material"),
        OcrBlockOut(page_number=1, text="MATERIAL: CRCA", normalized_text="MATERIAL: CRCA", confidence=0.95, bbox_x=10, bbox_y=70, bbox_w=100, bbox_h=20, category="material"),
    ]
    geos = [
        ExtractedGeometry(
            page_number=1,
            mm_per_px=0.2,
            scale_source="ocr_calibrated",
            part_count=1,
            holes=[DetectedHole(page_number=1, cx=100, cy=100, radius_px=15, diameter_mm=6.0, edge_clearance_mm=8.0, bend_clearance_mm=None, bbox={"x": 85, "y": 85, "w": 30, "h": 30})],
        )
    ]
    mcp_mock = MagicMock(spec=FreeCADMCPClient)
    mcp_mock.inspect_document.return_value = MagicMock(connected=False, server_url="", document_name=None, error="disabled", thickness_mm=None, material_name=None, features=[])

    _, _, report = run_sheet_metal_master_agent(
        drawing_id="dwg-conflict",
        pages=[DrawingPageOut(page_number=1, width_px=1000, height_px=800)],
        ocr_blocks=blocks,
        geometries=geos,
        db_rules=[],
        mcp_client=mcp_mock,
    )
    assert report.conflicts
    res = _by_rule(report.dfm_rule_findings)
    assert res["SM-MAT-01"][0].verdict == "REVIEW"
    assert res["SM-01"][0].verdict == "REVIEW"


def test_freecad_mcp_unavailable_timeout_security_and_connected(tmp_path: Path) -> None:
    # 1. Unconfigured
    client_none = FreeCADMCPClient(server_url="")
    res_none = client_none.inspect_document()
    assert res_none.connected is False

    # 2. Timeout
    client_to = FreeCADMCPClient(server_url="http://127.0.0.1:9999/mcp", timeout_sec=0.1, allowed_workspaces=[tmp_path])
    with patch.object(client_to, "list_tools", side_effect=httpx.ReadTimeout("timed out")):
        res_to = client_to.inspect_document()
    assert res_to.connected is False
    assert "timed out" in (res_to.error or "")

    # 3. Security: block execute_code and unauthorized paths
    with pytest.raises(PermissionError):
        client_to.call_readonly_tool("execute_code", {"code": "import os"})
    res_unauth = client_to.inspect_document(document_path=Path("C:/Windows/System32/secret.fcstd"))
    assert res_unauth.connected is False
    assert "Security policy" in (res_unauth.error or "")

    # 4. Connected read-only inspection
    with patch.object(client_to, "_rpc_call") as mock_rpc:
        mock_rpc.side_effect = [
            {"tools": [{"name": "list_documents"}, {"name": "get_objects"}]},
            {"documents": [{"name": "Bracket.FCStd"}]},
            {"objects": [{"Name": "Bend001", "TypeId": "SheetMetal::Bend", "Thickness": 2.5, "Material": "SS 304", "BendRadius": 3.0}]},
        ]
        res_ok = client_to.inspect_document()
    assert res_ok.connected is True
    assert res_ok.document_name == "Bracket.FCStd"
    assert res_ok.thickness_mm == 2.5
    assert res_ok.material_name == "SS 304"
    assert res_ok.features[0].feature_type == "bend"
