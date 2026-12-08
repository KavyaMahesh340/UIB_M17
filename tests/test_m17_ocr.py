from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock, patch
import pymupdf
from fastapi.testclient import TestClient

from app.main import app
from app.services.ocr_classifier import classify_ocr_block, predict_manufacturing_process


def test_engineering_ocr_classifier_categories() -> None:
    cat, meta = classify_ocr_block("2X M8x1.25 TAP DEPTH 16")
    assert cat == "thread"
    assert "thread_match" in meta

    cat_tol, _ = classify_ocr_block("140.0 ±0.05")
    assert cat_tol == "tolerance"

    cat_mat, _ = classify_ocr_block("MATERIAL: AL 6061-T6")
    assert cat_mat == "material"

    cat_dim, _ = classify_ocr_block("Ø12.5 MM")
    assert cat_dim == "dimension"


def test_process_prediction_signals() -> None:
    pred = predict_manufacturing_process(
        "MATERIAL: AL 6061-T6\nPOCKET CORNER R2.0\n2X M8x1.25 TAP\nRa 1.6"
    )
    assert pred.predicted_process == "cnc_machining"
    assert pred.confidence >= 0.7

    sm_pred = predict_manufacturing_process(
        "CRCA SHEET THK 2.0 MM\nBEND RADIUS R3.0\nFLAT PATTERN"
    )
    assert sm_pred.predicted_process == "sheet_metal"


def test_health_endpoint() -> None:
    client = TestClient(app)
    res = client.get("/api/health")
    assert res.status_code == 200
    body = res.json()
    assert body["status"] == "ok"
    assert body["ocr_engine"] in ("paddleocr", "easyocr")


def test_scan_sample_cnc_blueprint_and_fallback_history(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("UPLOAD_DIR", str(tmp_path))
    monkeypatch.setenv("SUPABASE_URL", "")
    monkeypatch.setenv("SUPABASE_KEY", "")

    from app.config import get_settings

    get_settings.cache_clear()

    client = TestClient(app)
    res = client.post("/api/m17/drawings/scan-sample?tenant_id=test_co")
    assert res.status_code == 200
    data = res.json()

    assert data["drawing"]["filename"] == "sample_cnc_bracket.png"
    assert data["drawing"]["tenant_id"] == "test_co"
    assert data["drawing"]["ocr_block_count"] >= 5
    assert "AL 6061" in data["drawing"]["raw_ocr_text"] or "6061" in data["drawing"]["raw_ocr_text"]
    assert data["drawing"]["predicted_process"] == "cnc_machining"
    assert len(data["pages"]) == 1
    assert len(data["blocks"]) == data["drawing"]["ocr_block_count"]

    drawing_id = data["drawing"]["id"]

    # Confirm process endpoint
    patch_res = client.patch(
        f"/api/m17/drawings/{drawing_id}/process",
        json={"confirmed_process": "cnc_machining"},
    )
    assert patch_res.status_code == 200
    assert patch_res.json()["confirmed_process"] == "cnc_machining"

    # Fetch drawing back
    get_res = client.get(f"/api/m17/drawings/{drawing_id}")
    assert get_res.status_code == 200
    assert get_res.json()["drawing"]["id"] == drawing_id

    get_settings.cache_clear()


def test_vector_pdf_ingestion_and_ocr(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("UPLOAD_DIR", str(tmp_path / "uploads"))
    monkeypatch.setenv("SUPABASE_URL", "")
    monkeypatch.setenv("SUPABASE_KEY", "")

    from app.config import get_settings

    get_settings.cache_clear()

    pdf_path = tmp_path / "vector_sheet.pdf"
    doc = pymupdf.open()
    page = doc.new_page(width=842, height=595)
    page.insert_text((72, 100), "MATERIAL: CRCA SHEET THK 2.0 MM", fontsize=14)
    page.insert_text((72, 130), "BEND RADIUS R3.0 FLAT PATTERN", fontsize=14)
    page.insert_text((72, 160), "DWG NO: SM-101 REV A", fontsize=14)
    doc.save(pdf_path)
    doc.close()

    client = TestClient(app)
    with pdf_path.open("rb") as fh:
        res = client.post(
            "/api/m17/drawings/scan",
            files={"file": ("vector_sheet.pdf", fh, "application/pdf")},
        )
    assert res.status_code == 200
    body = res.json()
    assert body["pages"][0]["is_vector_pdf"] is True
    assert body["drawing"]["predicted_process"] == "sheet_metal"
    assert "SM-101" in body["drawing"]["raw_ocr_text"]

    get_settings.cache_clear()


def test_supabase_save_integration_mocked(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("UPLOAD_DIR", str(tmp_path))
    monkeypatch.setenv("SUPABASE_URL", "https://example.supabase.co")
    monkeypatch.setenv("SUPABASE_KEY", "test-service-role-key")

    from app.config import get_settings

    get_settings.cache_clear()

    mock_client = MagicMock()

    def make_table(name: str):
        tbl = MagicMock()
        if name == "m17_drawings":
            tbl.insert.return_value.execute.return_value.data = [
                {
                    "id": "11111111-1111-1111-1111-111111111111",
                    "tenant_id": "default",
                    "filename": "sample_cnc_bracket.png",
                    "file_type": "png",
                    "file_size_bytes": 12345,
                    "storage_path": None,
                    "page_count": 1,
                    "predicted_process": "cnc_machining",
                    "process_confidence": 0.85,
                    "process_signals": ["CNC billet/bar material or process note: 'AL 6061'"],
                    "confirmed_process": None,
                    "status": "ocr_completed",
                    "raw_ocr_text": "MATERIAL: AL 6061-T6",
                    "ocr_block_count": 1,
                    "ocr_engine": "easyocr",
                    "processing_ms": 250,
                    "error_message": None,
                    "metadata": {},
                }
            ]
        elif name == "m17_drawing_pages":
            tbl.insert.return_value.execute.return_value.data = [
                {
                    "id": "22222222-2222-2222-2222-222222222222",
                    "drawing_id": "11111111-1111-1111-1111-111111111111",
                    "page_number": 1,
                    "dpi": 300,
                    "width_px": 1600,
                    "height_px": 1100,
                    "skew_angle_deg": 0.0,
                    "is_vector_pdf": False,
                    "preprocessed_image_path": "page_1.png",
                    "page_raw_text": "MATERIAL: AL 6061-T6",
                }
            ]
        elif name == "m17_ocr_blocks":
            tbl.insert.return_value.execute.return_value.data = [
                {
                    "id": "33333333-3333-3333-3333-333333333333",
                    "drawing_id": "11111111-1111-1111-1111-111111111111",
                    "page_id": "22222222-2222-2222-2222-222222222222",
                    "page_number": 1,
                    "text": "MATERIAL: AL 6061-T6",
                    "normalized_text": "MATERIAL: AL 6061-T6",
                    "confidence": 0.95,
                    "bbox_x": 100.0,
                    "bbox_y": 100.0,
                    "bbox_w": 220.0,
                    "bbox_h": 30.0,
                    "polygon": [[100.0, 100.0], [320.0, 100.0], [320.0, 130.0], [100.0, 130.0]],
                    "source_type": "ocr",
                    "category": "material",
                    "parsed_metadata": {},
                }
            ]
        return tbl

    mock_client.table.side_effect = make_table

    with patch("app.services.supabase_client.create_client", return_value=mock_client):
        client = TestClient(app)
        res = client.post("/api/m17/drawings/scan-sample")

    assert res.status_code == 200
    body = res.json()
    assert body["saved_to_supabase"] is True
    assert "Saved drawing, pages, and OCR blocks to Supabase" in body["persistence_note"]
    assert mock_client.table.call_count >= 3

    get_settings.cache_clear()
