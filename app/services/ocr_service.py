from __future__ import annotations

import threading
from typing import Any, Iterable

import pytesseract

from app.config import get_settings
from app.models.schemas import OcrBlockCreate
from app.services.ingestion import PreprocessedPage
from app.services.ocr_classifier import classify_ocr_block, normalize_engineering_text


_READER_LOCK = threading.Lock()
_EASY_READER: Any = None


def get_easyocr_reader() -> Any:
    """Thread-safe lazy singleton for EasyOCR fallback."""
    global _EASY_READER
    if _EASY_READER is None:
        with _READER_LOCK:
            if _EASY_READER is None:
                import easyocr

                settings = get_settings()
                langs = [lang.strip() for lang in settings.ocr_languages.split(",") if lang.strip()]
                _EASY_READER = easyocr.Reader(
                    langs or ["en"],
                    gpu=settings.ocr_use_gpu,
                    verbose=False,
                )
    return _EASY_READER


def _box_iou(a: OcrBlockCreate, b: OcrBlockCreate) -> float:
    ax1, ay1 = a.bbox_x, a.bbox_y
    ax2, ay2 = ax1 + a.bbox_w, ay1 + a.bbox_h
    bx1, by1 = b.bbox_x, b.bbox_y
    bx2, by2 = bx1 + b.bbox_w, by1 + b.bbox_h

    ix1, iy1 = max(ax1, bx1), max(ay1, by1)
    ix2, iy2 = min(ax2, bx2), min(ay2, by2)
    iw, ih = max(0.0, ix2 - ix1), max(0.0, iy2 - iy1)
    inter = iw * ih
    if inter <= 0.0:
        return 0.0
    union = (a.bbox_w * a.bbox_h) + (b.bbox_w * b.bbox_h) - inter
    return inter / union if union > 0.0 else 0.0


def _merge_blocks(
    vector_blocks: Iterable[OcrBlockCreate],
    ocr_blocks: Iterable[OcrBlockCreate],
) -> list[OcrBlockCreate]:
    """Combine PDF vector spans with OCR detections, dropping overlapping duplicates."""
    merged = list(vector_blocks)
    for ocr_blk in ocr_blocks:
        overlaps = any(
            _box_iou(ocr_blk, vec_blk) > 0.35
            or (
                ocr_blk.normalized_text.lower() == vec_blk.normalized_text.lower()
                and _box_iou(ocr_blk, vec_blk) > 0.10
            )
            for vec_blk in merged
        )
        if not overlaps:
            merged.append(ocr_blk)

    merged.sort(key=lambda b: (round(b.bbox_y / 20.0), b.bbox_x))
    return merged


def _build_block(
    page_number: int,
    bbox_pts: list[Any],
    text: str,
    conf: float,
) -> OcrBlockCreate | None:
    norm = normalize_engineering_text(str(text))
    if not norm or float(conf) < 0.35:
        return None
    xs = [float(p[0]) for p in bbox_pts]
    ys = [float(p[1]) for p in bbox_pts]
    min_x, max_x = min(xs), max(xs)
    min_y, max_y = min(ys), max(ys)
    w = max(1.0, max_x - min_x)
    h = max(1.0, max_y - min_y)

    category, parsed_meta = classify_ocr_block(norm)
    return OcrBlockCreate(
        page_number=page_number,
        text=norm,
        normalized_text=norm,
        confidence=round(float(conf), 4),
        bbox_x=round(min_x, 2),
        bbox_y=round(min_y, 2),
        bbox_w=round(w, 2),
        bbox_h=round(h, 2),
        polygon=[[round(float(p[0]), 2), round(float(p[1]), 2)] for p in bbox_pts],
        source_type="ocr",
        category=category,
        parsed_metadata=parsed_meta,
    )


def _scan_with_tesseract(page: PreprocessedPage) -> list[OcrBlockCreate]:
    """Run Tesseract OCR via pytesseract, grouping words into line-level blocks."""
    settings = get_settings()
    if settings.tesseract_cmd:
        pytesseract.pytesseract.tesseract_cmd = settings.tesseract_cmd

    try:
        data = pytesseract.image_to_data(
            page.ocr_input_image,
            lang="eng",
            config="--psm 11",
            output_type=pytesseract.Output.DICT,
        )
    except pytesseract.TesseractNotFoundError as exc:
        raise RuntimeError(
            "Tesseract binary not found. Install Tesseract OCR on Windows and add it to PATH "
            "or set TESSERACT_CMD in .env."
        ) from exc

    lines: dict[tuple[int, int, int], list[int]] = {}
    n_items = len(data.get("text", []))
    for i in range(n_items):
        txt = (data["text"][i] or "").strip()
        conf = float(data["conf"][i])
        if not txt or conf < 0:
            continue
        key = (int(data["block_num"][i]), int(data["par_num"][i]), int(data["line_num"][i]))
        lines.setdefault(key, []).append(i)

    blocks: list[OcrBlockCreate] = []
    for idxs in lines.values():
        line_text = " ".join(data["text"][i].strip() for i in idxs)
        confs = [max(0.0, float(data["conf"][i]) / 100.0) for i in idxs]
        avg_conf = sum(confs) / len(confs) if confs else 0.0
        x0 = min(float(data["left"][i]) for i in idxs)
        y0 = min(float(data["top"][i]) for i in idxs)
        x1 = max(float(data["left"][i]) + float(data["width"][i]) for i in idxs)
        y1 = max(float(data["top"][i]) + float(data["height"][i]) for i in idxs)
        pts = [[x0, y0], [x1, y0], [x1, y1], [x0, y1]]
        blk = _build_block(page.page_number, pts, line_text, avg_conf)
        if blk is not None:
            blocks.append(blk)
    return blocks


def scan_page_ocr(
    page: PreprocessedPage, engine_override: str | None = None
) -> list[OcrBlockCreate]:
    """Run Tesseract OCR (default) or EasyOCR on a preprocessed page and merge PDF vectors."""
    settings = get_settings()
    engine = (engine_override or settings.ocr_engine).lower().strip()
    ocr_blocks: list[OcrBlockCreate] = []

    if engine == "easyocr":
        reader = get_easyocr_reader()
        raw_results = reader.readtext(
            page.ocr_input_image,
            detail=1,
            paragraph=False,
            min_size=8,
            text_threshold=0.55,
            low_text=0.30,
            link_threshold=0.35,
            width_ths=0.75,
            mag_ratio=1.25,
        )
        for bbox_pts, text, conf in raw_results:
            blk = _build_block(page.page_number, bbox_pts, text, float(conf))
            if blk is not None:
                ocr_blocks.append(blk)
    else:
        ocr_blocks = _scan_with_tesseract(page)

    return _merge_blocks(page.vector_blocks, ocr_blocks)
