from __future__ import annotations

import time
import uuid
from collections import Counter
from pathlib import Path
from typing import Annotated

import cv2
import numpy as np
from fastapi import APIRouter, File, Form, HTTPException, Query, UploadFile
from fastapi.concurrency import run_in_threadpool

from app.config import get_settings
from app.models.schemas import (
    ConfirmProcessRequest,
    DrawingPageOut,
    DrawingRecordOut,
    OcrBlockCreate,
    OcrBlockOut,
    ProcessType,
    ScanDrawingResponse,
    SupabaseReceipt,
    SupabaseVerifyResponse,
)
from app.services.block_mapper import map_and_validate_blocks
from app.services.ingestion import SUPPORTED_EXTENSIONS, ingest_drawing
from app.services.ocr_classifier import predict_manufacturing_process
from app.services.ocr_service import scan_page_ocr
from app.services.supabase_client import SupabaseService


router = APIRouter(prefix="/api/m17", tags=["M17 OCR & Ingestion"])


def _build_sample_blueprint_image(
    target_path: Path, process: ProcessType = "cnc_machining"
) -> None:
    """Create a synthetic 2D mechanical blueprint PNG for CNC, Sheet Metal, or Casting."""
    img = np.full((1100, 1600, 3), 255, dtype=np.uint8)
    black = (20, 20, 20)
    gray = (90, 90, 90)
    font = cv2.FONT_HERSHEY_SIMPLEX

    # Outer border
    cv2.rectangle(img, (40, 40), (1560, 1060), black, 3)

    if process == "sheet_metal":
        # Sheet metal flat pattern with bend line & holes near edge/bend
        cv2.rectangle(img, (160, 200), (880, 680), black, 3)
        cv2.line(img, (520, 200), (520, 680), gray, 2)  # Interior bend line
        # Hole too close to bend line (520) and hole close to outer edge (160)
        cv2.circle(img, (490, 320), 22, black, 2)
        cv2.circle(img, (192, 240), 20, black, 2)
        cv2.circle(img, (740, 520), 24, black, 2)

        cv2.putText(img, "220.0 MM", (450, 155), font, 0.95, black, 2, cv2.LINE_AA)
        cv2.putText(img, "3X DIA 12.0 THRU", (150, 745), font, 0.85, black, 2, cv2.LINE_AA)
        cv2.putText(img, "BEND LINE 90 DEG", (390, 440), font, 0.75, black, 2, cv2.LINE_AA)
        cv2.putText(img, "BEND RADIUS R3.0", (950, 220), font, 0.85, black, 2, cv2.LINE_AA)
        cv2.putText(img, "GENERAL NOTES:", (950, 320), font, 0.95, black, 2, cv2.LINE_AA)
        cv2.putText(img, "1. MATERIAL: CRCA SHEET", (950, 375), font, 0.8, black, 2, cv2.LINE_AA)
        cv2.putText(img, "2. SHEET THK: 3.0 MM", (950, 425), font, 0.8, black, 2, cv2.LINE_AA)
        cv2.putText(img, "3. FLAT PATTERN LAYOUT", (950, 475), font, 0.8, black, 2, cv2.LINE_AA)
        cv2.putText(img, "4. FINISH: ZINC PLATED", (950, 525), font, 0.8, black, 2, cv2.LINE_AA)

        part_no = "PART NO: M17-SM-108"
        dwg_no = "DWG NO: SM-2026-108   REV: A"
        proc_lbl = "PROCESS: SHEET METAL"
    elif process == "casting_forging":
        # Cast housing with wall transition & low draft callout
        cv2.rectangle(img, (160, 180), (880, 680), black, 3)
        cv2.rectangle(img, (230, 250), (620, 590), gray, 2)
        cv2.circle(img, (750, 430), 55, black, 2)

        cv2.putText(img, "180.0 MM", (440, 145), font, 0.95, black, 2, cv2.LINE_AA)
        cv2.putText(img, "WALL 4.0 MM", (170, 430), font, 0.8, black, 2, cv2.LINE_AA)
        cv2.putText(img, "BOSS WALL 12.0 MM", (610, 330), font, 0.8, black, 2, cv2.LINE_AA)
        cv2.putText(img, "DRAFT 0.5 DEG EXTERNAL", (160, 745), font, 0.85, black, 2, cv2.LINE_AA)
        cv2.putText(img, "DIE CASTING PARTING LINE", (160, 800), font, 0.85, black, 2, cv2.LINE_AA)

        cv2.putText(img, "GENERAL NOTES:", (950, 320), font, 0.95, black, 2, cv2.LINE_AA)
        cv2.putText(img, "1. MATERIAL: AL A356", (950, 375), font, 0.8, black, 2, cv2.LINE_AA)
        cv2.putText(img, "2. ALL DIMENSIONS IN MM", (950, 425), font, 0.8, black, 2, cv2.LINE_AA)
        cv2.putText(img, "3. SHRINKAGE ALLOWANCE 1.2%", (950, 475), font, 0.8, black, 2, cv2.LINE_AA)

        part_no = "PART NO: M17-CST-205"
        dwg_no = "DWG NO: CST-2026-205  REV: C"
        proc_lbl = "PROCESS: CASTING"
    else:
        # CNC machined mounting bracket with pocket, tap depth & sharp corner / small fillet trap
        cv2.rectangle(img, (180, 180), (880, 680), black, 3)
        cv2.rectangle(img, (280, 280), (680, 560), gray, 2)
        cv2.circle(img, (230, 230), 22, black, 2)
        cv2.circle(img, (830, 230), 22, black, 2)
        cv2.circle(img, (230, 630), 22, black, 2)
        cv2.circle(img, (830, 630), 22, black, 2)

        cv2.putText(img, "140.0 +/-0.05 MM", (430, 145), font, 0.95, black, 2, cv2.LINE_AA)
        cv2.putText(img, "4X DIA 12.5 H7", (140, 740), font, 0.9, black, 2, cv2.LINE_AA)
        cv2.putText(img, "2X M8x1.25 TAP DEPTH 16", (140, 795), font, 0.9, black, 2, cv2.LINE_AA)
        cv2.putText(img, "POCKET CORNER R0.8", (310, 430), font, 0.85, black, 2, cv2.LINE_AA)
        cv2.putText(img, "SURFACE FINISH Ra 1.6", (960, 220), font, 0.85, black, 2, cv2.LINE_AA)

        cv2.putText(img, "GENERAL NOTES:", (960, 320), font, 0.95, black, 2, cv2.LINE_AA)
        cv2.putText(img, "1. MATERIAL: AL 6061-T6", (960, 375), font, 0.8, black, 2, cv2.LINE_AA)
        cv2.putText(img, "2. ALL DIMENSIONS IN MM", (960, 425), font, 0.8, black, 2, cv2.LINE_AA)
        cv2.putText(img, "3. FINISH: CLEAR ANODIZED", (960, 475), font, 0.8, black, 2, cv2.LINE_AA)
        cv2.putText(img, "4. BREAK ALL SHARP EDGES 0.5", (960, 525), font, 0.8, black, 2, cv2.LINE_AA)

        part_no = "PART NO: M17-BRKT-004"
        dwg_no = "DWG NO: DWG-2026-017   REV: B"
        proc_lbl = "PROCESS: CNC MACHINING"

    # Title block
    cv2.rectangle(img, (950, 760), (1540, 1040), black, 2)
    cv2.line(img, (950, 830), (1540, 830), black, 2)
    cv2.line(img, (950, 900), (1540, 900), black, 2)
    cv2.line(img, (950, 970), (1540, 970), black, 2)
    cv2.putText(img, part_no, (970, 808), font, 0.85, black, 2, cv2.LINE_AA)
    cv2.putText(img, dwg_no, (970, 878), font, 0.8, black, 2, cv2.LINE_AA)
    cv2.putText(img, "SCALE: 1:1   UNITS: MM", (970, 948), font, 0.8, black, 2, cv2.LINE_AA)
    cv2.putText(img, proc_lbl, (970, 1018), font, 0.8, black, 2, cv2.LINE_AA)

    target_path.parent.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(target_path), img)


def _build_supabase_receipt(
    saved_to_supabase: bool,
    drawing_out: DrawingRecordOut,
    pages: list[DrawingPageOut],
    blocks: list[OcrBlockOut],
    mapped_counts: dict[str, int] | None = None,
) -> SupabaseReceipt:
    settings = get_settings()
    tables_written = {
        "m17_drawings": 1,
        "m17_drawing_pages": len(pages),
        "m17_ocr_blocks": len(blocks),
    }
    if mapped_counts:
        tables_written.update(mapped_counts)
    return SupabaseReceipt(
        target_url=settings.supabase_url if saved_to_supabase else "local-fallback-store",
        tables_written=tables_written,
        drawing_id=drawing_out.id,
        page_ids=[p.id for p in pages if p.id],
        sample_block_ids=[b.id for b in blocks[:5] if b.id],
        storage_path=drawing_out.storage_path,
    )


def _process_and_save_drawing(
    *,
    drawing_id: str,
    raw_file_path: Path,
    filename: str,
    file_size_bytes: int,
    tenant_id: str,
    ocr_engine: str | None = None,
) -> ScanDrawingResponse:
    settings = get_settings()
    started = time.perf_counter()

    preprocessed_pages = ingest_drawing(
        file_path=raw_file_path,
        output_dir=settings.upload_path,
        drawing_id=drawing_id,
        dpi=settings.render_dpi,
    )

    page_outs: list[DrawingPageOut] = []
    all_blocks: list[OcrBlockCreate] = []

    for page in preprocessed_pages:
        page_blocks = scan_page_ocr(page, engine_override=ocr_engine)
        page_raw_text = "\n".join(b.text for b in page_blocks)
        all_blocks.extend(page_blocks)
        page_outs.append(
            DrawingPageOut(
                page_number=page.page_number,
                dpi=page.dpi,
                width_px=page.width_px,
                height_px=page.height_px,
                skew_angle_deg=page.skew_angle_deg,
                is_vector_pdf=page.is_vector_pdf,
                preprocessed_image_path=str(page.preprocessed_image_path),
                preprocessed_image_url=f"/uploads/{drawing_id}/page_{page.page_number}.png",
                page_raw_text=page_raw_text,
            )
        )

    raw_ocr_text = "\n\n".join(
        f"--- Page {p.page_number} ---\n{p.page_raw_text}" if len(page_outs) > 1 else p.page_raw_text
        for p in page_outs
        if p.page_raw_text
    )
    prediction = predict_manufacturing_process(raw_ocr_text)
    elapsed_ms = int((time.perf_counter() - started) * 1000)

    service = SupabaseService()
    saved_to_supabase, note, drawing_out, saved_pages, saved_blocks = service.save_scan_result(
        drawing_id=drawing_id,
        tenant_id=tenant_id,
        filename=filename,
        file_type=raw_file_path.suffix.lower().lstrip("."),
        file_size_bytes=file_size_bytes,
        raw_file_path=raw_file_path,
        pages=page_outs,
        blocks=all_blocks,
        raw_ocr_text=raw_ocr_text,
        prediction=prediction,
        processing_ms=elapsed_ms,
        metadata={
            "render_dpi": settings.render_dpi,
            "process_scores": prediction.process_scores,
            "rule_evidence": prediction.rule_evidence,
            "confirmation_prompt": prediction.confirmation_prompt,
        },
    )

    mapped_blocks = map_and_validate_blocks(drawing_id, all_blocks)
    mapped_counts = service.save_mapped_blocks(drawing_id, mapped_blocks)

    counts = dict(Counter(b.category for b in saved_blocks))
    return ScanDrawingResponse(
        saved_to_supabase=saved_to_supabase,
        persistence_note=note,
        supabase_receipt=_build_supabase_receipt(
            saved_to_supabase, drawing_out, saved_pages, saved_blocks, mapped_counts
        ),
        drawing=drawing_out,
        pages=saved_pages,
        blocks=saved_blocks,
        category_counts=counts,
        mapped_blocks=mapped_blocks,
    )


@router.post("/drawings/scan", response_model=ScanDrawingResponse)
async def scan_drawing_and_save(
    file: Annotated[UploadFile, File(...)],
    tenant_id: Annotated[str | None, Form()] = None,
    ocr_engine: Annotated[str | None, Form()] = None,
) -> ScanDrawingResponse:
    """Upload a 2D engineering drawing (PDF/PNG/JPG), scan OCR text, and save to Supabase."""
    settings = get_settings()
    filename = Path(file.filename or "drawing.png").name
    ext = Path(filename).suffix.lower()
    if ext not in SUPPORTED_EXTENSIONS:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported file format '{ext}'. Supported: {sorted(SUPPORTED_EXTENSIONS)}",
        )

    payload = await file.read()
    if not payload:
        raise HTTPException(status_code=400, detail="Uploaded file is empty.")

    drawing_id = str(uuid.uuid4())
    drawing_dir = settings.upload_path / drawing_id
    drawing_dir.mkdir(parents=True, exist_ok=True)
    raw_file_path = drawing_dir / filename
    raw_file_path.write_bytes(payload)

    effective_tenant = (tenant_id or settings.default_tenant_id).strip() or "default"

    try:
        return await run_in_threadpool(
            _process_and_save_drawing,
            drawing_id=drawing_id,
            raw_file_path=raw_file_path,
            filename=filename,
            file_size_bytes=len(payload),
            tenant_id=effective_tenant,
            ocr_engine=ocr_engine,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"OCR scan failed: {exc}") from exc


@router.post("/drawings/scan-sample", response_model=ScanDrawingResponse)
async def scan_sample_drawing(
    tenant_id: Annotated[str | None, Query()] = None,
    process: Annotated[ProcessType, Query()] = "cnc_machining",
    ocr_engine: Annotated[str | None, Query()] = None,
) -> ScanDrawingResponse:
    """Generate a synthetic mechanical blueprint PNG (CNC, Sheet Metal, or Casting), scan OCR, and save to Supabase."""
    settings = get_settings()
    drawing_id = str(uuid.uuid4())
    sample_names = {
        "cnc_machining": "sample_cnc_bracket.png",
        "sheet_metal": "sample_sheet_metal_bracket.png",
        "casting_forging": "sample_cast_housing.png",
    }
    filename = sample_names.get(process, "sample_cnc_bracket.png")
    raw_file_path = settings.upload_path / drawing_id / filename
    await run_in_threadpool(_build_sample_blueprint_image, raw_file_path, process)
    effective_tenant = (tenant_id or settings.default_tenant_id).strip() or "default"

    return await run_in_threadpool(
        _process_and_save_drawing,
        drawing_id=drawing_id,
        raw_file_path=raw_file_path,
        filename=filename,
        file_size_bytes=raw_file_path.stat().st_size,
        tenant_id=effective_tenant,
        ocr_engine=ocr_engine,
    )


@router.get("/drawings", response_model=dict)
async def list_scanned_drawings(
    tenant_id: str | None = Query(default=None),
    limit: int = Query(default=25, ge=1, le=100),
) -> dict:
    """List recently scanned drawings from Supabase."""
    service = SupabaseService()
    from_supabase, drawings = await run_in_threadpool(service.list_drawings, tenant_id, limit)
    return {
        "from_supabase": from_supabase,
        "count": len(drawings),
        "drawings": [d.model_dump(mode="json") for d in drawings],
    }


@router.get("/drawings/{drawing_id}", response_model=ScanDrawingResponse)
async def get_scanned_drawing(drawing_id: str) -> ScanDrawingResponse:
    """Fetch a single scanned drawing along with its pages and OCR blocks from Supabase."""
    service = SupabaseService()
    result = await run_in_threadpool(service.get_drawing, drawing_id)
    if result is None:
        raise HTTPException(status_code=404, detail=f"Drawing '{drawing_id}' not found.")

    from_supabase, drawing, pages, blocks = result
    counts = dict(Counter(b.category for b in blocks))
    note = (
        "Loaded from Supabase."
        if from_supabase
        else "Loaded from local fallback store (configure Supabase .env for cloud persistence)."
    )
    mapped_blocks = await run_in_threadpool(service.get_mapped_blocks, drawing_id)
    mapped_counts = {k: len(v) for k, v in mapped_blocks.items()}
    return ScanDrawingResponse(
        saved_to_supabase=from_supabase,
        persistence_note=note,
        supabase_receipt=_build_supabase_receipt(
            from_supabase, drawing, pages, blocks, mapped_counts
        ),
        drawing=drawing,
        pages=pages,
        blocks=blocks,
        category_counts=counts,
        mapped_blocks=mapped_blocks,
    )


@router.get("/drawings/{drawing_id}/verify", response_model=SupabaseVerifyResponse)
async def verify_drawing_in_supabase(drawing_id: str) -> SupabaseVerifyResponse:
    """Re-query Supabase tables directly to verify persisted drawing, pages, and OCR blocks."""
    service = SupabaseService()
    result = await run_in_threadpool(service.verify_drawing_in_supabase, drawing_id)
    return SupabaseVerifyResponse(**result)


@router.patch("/drawings/{drawing_id}/process", response_model=DrawingRecordOut)
async def confirm_drawing_process(
    drawing_id: str,
    body: ConfirmProcessRequest,
) -> DrawingRecordOut:
    """Confirm or override the predicted manufacturing process for M17 routing."""
    service = SupabaseService()
    result = await run_in_threadpool(
        service.confirm_process, drawing_id, body.confirmed_process, body.override_reason
    )
    if result is None:
        raise HTTPException(status_code=404, detail=f"Drawing '{drawing_id}' not found.")
    _, updated_drawing = result
    return updated_drawing
