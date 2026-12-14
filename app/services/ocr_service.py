from __future__ import annotations

import os
import re
import shutil
import threading
from pathlib import Path
from typing import Any, Iterable

import cv2
import numpy as np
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
    min_conf: float = 0.38,
) -> OcrBlockCreate | None:
    norm = normalize_engineering_text(str(text))
    if not norm:
        return None
    eff_conf = float(conf)
    if eff_conf < min_conf:
        return None
    # Short 1-3 char fragments need higher confidence to avoid CAD hatch/line noise
    if len(norm) <= 3 and eff_conf < 0.55 and not any(ch.isdigit() for ch in norm):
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
        confidence=round(eff_conf, 4),
        bbox_x=round(min_x, 2),
        bbox_y=round(min_y, 2),
        bbox_w=round(w, 2),
        bbox_h=round(h, 2),
        polygon=[[round(float(p[0]), 2), round(float(p[1]), 2)] for p in bbox_pts],
        source_type="ocr",
        category=category,
        parsed_metadata=parsed_meta,
    )


def _resolve_tesseract_cmd() -> str | None:
    """Locate the Tesseract executable from config, PATH, or standard Windows install paths."""
    settings = get_settings()
    candidates: list[Path] = []
    if settings.tesseract_cmd:
        candidates.append(Path(settings.tesseract_cmd))

    which_path = shutil.which("tesseract")
    if which_path:
        candidates.append(Path(which_path))

    local_app_data = os.environ.get("LOCALAPPDATA", "")
    candidates.extend(
        [
            Path(r"C:\Program Files\Tesseract-OCR\tesseract.exe"),
            Path(r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe"),
            Path.home() / "scoop" / "apps" / "tesseract" / "current" / "tesseract.exe",
            Path(r"C:\ProgramData\chocolatey\bin\tesseract.exe"),
        ]
    )
    if local_app_data:
        candidates.append(Path(local_app_data) / "Programs" / "Tesseract-OCR" / "tesseract.exe")

    for candidate in candidates:
        if candidate.is_file():
            return str(candidate)
    return None


def _detect_title_block_crop_box(img: Any) -> tuple[int, int, int, int] | None:
    """Detect lower-right bordered title block rectangle and return an inset crop box."""
    if img is None or len(img.shape) < 2:
        return None
    h, w = img.shape[:2]
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY) if img.ndim == 3 else img
    _, thresh = cv2.threshold(gray, 200, 255, cv2.THRESH_BINARY_INV)
    contours, _ = cv2.findContours(thresh, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)

    best_box: tuple[int, int, int, int] | None = None
    best_area = 0
    for cnt in contours:
        x, y, bw, bh = cv2.boundingRect(cnt)
        if bw < w * 0.18 or bh < h * 0.10 or bw > w * 0.80 or bh > h * 0.55:
            continue
        if x + bw * 0.5 < w * 0.45 or y + bh * 0.5 < h * 0.50:
            continue
        area = bw * bh
        if area > best_area:
            best_area = area
            inset = max(8, int(round(min(bw, bh) * 0.03)))
            x0 = max(0, x + inset)
            y0 = max(0, y + inset)
            x1 = min(w, x + bw - inset)
            y1 = min(h, y + bh - inset)
            if x1 - x0 > 40 and y1 - y0 > 40:
                best_box = (x0, y0, x1, y1)
    return best_box


def _remove_table_and_border_lines(img: Any, min_horiz: int = 55, min_vert: int = 45) -> Any:
    """Erase long horizontal/vertical table and border lines so Tesseract reads bordered cells cleanly."""
    if img is None or len(img.shape) < 2:
        return img
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY) if img.ndim == 3 else img.copy()
    inv = cv2.threshold(gray, 185, 255, cv2.THRESH_BINARY_INV)[1]
    horiz = cv2.morphologyEx(inv, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (min_horiz, 1)))
    vert = cv2.morphologyEx(inv, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (1, min_vert)))
    lines = cv2.dilate(cv2.bitwise_or(horiz, vert), np.ones((2, 2), np.uint8))
    cleaned = gray.copy()
    cleaned[lines > 0] = 255
    return cleaned


def _is_hatch_noise(text: str, conf: float) -> bool:
    """Filter out short non-numeric hatch/dashed-line artifacts from line-removed OCR."""
    t = text.strip()
    if not t:
        return True
    if re.fullmatch(r"[^A-Za-z0-9]+", t):
        return True
    if any(ch.isdigit() for ch in t):
        # Single-digit fragments with low confidence are usually dashed-line/hatch artifacts
        if len(t) == 1 and conf < 0.78:
            return True
        return False
    if len(t) <= 2:
        return not (t.isupper() and conf >= 0.78)
    if len(t) <= 3 and conf < 0.72:
        return True
    return False


def _extract_tesseract_lines(
    data: dict[str, list[Any]],
    page_number: int,
    offset_x: float = 0.0,
    offset_y: float = 0.0,
    scale: float = 1.0,
    filter_noise: bool = False,
    min_conf: float = 0.38,
) -> list[OcrBlockCreate]:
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
    inv_scale = 1.0 / scale if scale > 0 else 1.0
    for idxs in lines.values():
        line_text = " ".join(data["text"][i].strip() for i in idxs)
        confs = [max(0.0, float(data["conf"][i]) / 100.0) for i in idxs]
        avg_conf = sum(confs) / len(confs) if confs else 0.0
        if filter_noise and _is_hatch_noise(line_text, avg_conf):
            continue
        x0 = min(float(data["left"][i]) for i in idxs) * inv_scale + offset_x
        y0 = min(float(data["top"][i]) for i in idxs) * inv_scale + offset_y
        x1 = max(float(data["left"][i]) + float(data["width"][i]) for i in idxs) * inv_scale + offset_x
        y1 = max(float(data["top"][i]) + float(data["height"][i]) for i in idxs) * inv_scale + offset_y
        pts = [[x0, y0], [x1, y0], [x1, y1], [x0, y1]]
        blk = _build_block(page_number, pts, line_text, avg_conf, min_conf=min_conf)
        if blk is not None:
            blocks.append(blk)
    return blocks


def _scan_with_tesseract(page: PreprocessedPage) -> list[OcrBlockCreate]:
    """Run Tesseract OCR via pytesseract, grouping words into line-level blocks."""
    resolved_cmd = _resolve_tesseract_cmd()
    if resolved_cmd:
        pytesseract.pytesseract.tesseract_cmd = resolved_cmd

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

    raw_blocks = _extract_tesseract_lines(data, page.page_number, filter_noise=True, min_conf=0.45)

    # 1. Dedicated line-removed + 1.5x upscaled pass on the lower-right title block region
    tb_blocks: list[OcrBlockCreate] = []
    if page.ocr_input_image is not None and len(page.ocr_input_image.shape) >= 2:
        h, w = page.ocr_input_image.shape[:2]
        tb_box = _detect_title_block_crop_box(page.ocr_input_image)
        if tb_box is not None:
            tx0, ty0, tx1, ty1 = tb_box
        else:
            tx0, ty0, tx1, ty1 = int(w * 0.54), int(h * 0.68), int(w * 0.99), int(h * 0.98)

        if tx1 - tx0 > 40 and ty1 - ty0 > 40:
            tb_crop = _remove_table_and_border_lines(
                page.ocr_input_image[ty0:ty1, tx0:tx1], min_horiz=45, min_vert=35
            )
            tb_scale = 1.5
            tb_up = cv2.resize(
                tb_crop,
                (int(round(tb_crop.shape[1] * tb_scale)), int(round(tb_crop.shape[0] * tb_scale))),
                interpolation=cv2.INTER_CUBIC,
            )
            tb_data = pytesseract.image_to_data(
                tb_up,
                lang="eng",
                config="--psm 11",
                output_type=pytesseract.Output.DICT,
            )
            tb_blocks = _extract_tesseract_lines(
                tb_data,
                page.page_number,
                offset_x=float(tx0),
                offset_y=float(ty0),
                scale=tb_scale,
                filter_noise=True,
                min_conf=0.45,
            )

        # 2. Full-page line-removed pass rescues numeric dimensions near border/extension lines
        clean_full = _remove_table_and_border_lines(page.ocr_input_image, min_horiz=60, min_vert=60)
        clean_data = pytesseract.image_to_data(
            clean_full,
            lang="eng",
            config="--psm 11",
            output_type=pytesseract.Output.DICT,
        )
        clean_blocks = [
            b
            for b in _extract_tesseract_lines(clean_data, page.page_number, filter_noise=True, min_conf=0.62)
            if any(ch.isdigit() for ch in b.text) or len(b.text) >= 4
        ]
        merged = _merge_blocks(tb_blocks, raw_blocks)
        return _merge_blocks(merged, clean_blocks)

    return raw_blocks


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
