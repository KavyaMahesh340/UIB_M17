from dataclasses import dataclass
from pathlib import Path
import cv2
import numpy as np
import pymupdf
from PIL import Image

from app.models.schemas import OcrBlockCreate
from app.services.ocr_classifier import classify_ocr_block, normalize_engineering_text


SUPPORTED_EXTENSIONS = {".pdf", ".png", ".jpg", ".jpeg", ".bmp", ".tif", ".tiff", ".webp"}


def _load_bgr_image(file_path: Path) -> np.ndarray | None:
    """Decode raster image robustly via OpenCV imdecode with Pillow fallback (handles WebP/RGBA/16-bit/non-ASCII)."""
    try:
        raw_bytes = file_path.read_bytes()
        if raw_bytes:
            arr = np.frombuffer(raw_bytes, dtype=np.uint8)
            bgr = cv2.imdecode(arr, cv2.IMREAD_COLOR)
            if bgr is not None:
                return bgr
    except Exception:
        pass

    try:
        with Image.open(file_path) as pil_img:
            rgb = pil_img.convert("RGB")
            return cv2.cvtColor(np.array(rgb), cv2.COLOR_RGB2BGR)
    except Exception:
        return None


@dataclass
class PreprocessedPage:
    page_number: int
    dpi: int
    width_px: int
    height_px: int
    skew_angle_deg: float
    is_vector_pdf: bool
    preprocessed_image_path: Path
    ocr_input_image: np.ndarray
    vector_blocks: list[OcrBlockCreate]


def _estimate_skew_angle(gray: np.ndarray) -> float:
    """Estimate small document skew angle (degrees) using foreground pixel minAreaRect."""
    blurred = cv2.GaussianBlur(gray, (5, 5), 0)
    _, thresh = cv2.threshold(blurred, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
    coords = np.column_stack(np.where(thresh > 0))
    if len(coords) < 200:
        return 0.0

    # Sample up to 25k points to keep deskew calculation fast on 300-DPI blueprints
    if len(coords) > 25000:
        step = len(coords) // 25000
        coords = coords[::step]

    angle = cv2.minAreaRect(coords[:, ::-1].astype(np.float32))[-1]
    if angle < -45:
        angle = 90 + angle
    elif angle > 45:
        angle = angle - 90

    # Only deskew plausible scan tilt (ignore 90-degree orthogonal line artifacts)
    if abs(angle) < 0.25 or abs(angle) > 12.0:
        return 0.0
    return round(float(angle), 2)


def _rotate_image(image: np.ndarray, angle_deg: float) -> np.ndarray:
    """Rotate image around its center with white background padding."""
    if abs(angle_deg) < 0.25:
        return image
    h, w = image.shape[:2]
    center = (w / 2.0, h / 2.0)
    matrix = cv2.getRotationMatrix2D(center, angle_deg, 1.0)
    border_val = (255, 255, 255) if image.ndim == 3 else 255
    return cv2.warpAffine(
        image,
        matrix,
        (w, h),
        flags=cv2.INTER_CUBIC,
        borderMode=cv2.BORDER_CONSTANT,
        borderValue=border_val,
    )


def _enhance_for_ocr(bgr_image: np.ndarray) -> tuple[np.ndarray, np.ndarray, float]:
    """
    Upscale low-resolution CAD raster images, deskew, and apply mild sharpening
    so small dimension/note callouts are crisp for OCR and geometry detection.
    """
    h, w = bgr_image.shape[:2]
    max_dim = max(h, w)
    if max_dim < 2200:
        scale = min(3.0, 2400.0 / max(1, max_dim))
        bgr_image = cv2.resize(
            bgr_image,
            (int(round(w * scale)), int(round(h * scale))),
            interpolation=cv2.INTER_CUBIC,
        )

    gray = cv2.cvtColor(bgr_image, cv2.COLOR_BGR2GRAY)
    skew = _estimate_skew_angle(gray)
    deskewed_bgr = _rotate_image(bgr_image, skew)
    deskewed_gray = cv2.cvtColor(deskewed_bgr, cv2.COLOR_BGR2GRAY)

    # Mild unsharp mask + gentle CLAHE improves faint CAD labels without blowing out lines
    blurred = cv2.GaussianBlur(deskewed_gray, (0, 0), sigmaX=1.0)
    sharpened = cv2.addWeighted(deskewed_gray, 1.35, blurred, -0.35, 0)
    clahe = cv2.createCLAHE(clipLimit=1.4, tileGridSize=(8, 8))
    enhanced_gray = clahe.apply(sharpened)
    return deskewed_bgr, enhanced_gray, skew


def _extract_pdf_vector_blocks(
    page: pymupdf.Page, page_number: int, zoom: float
) -> list[OcrBlockCreate]:
    """Extract embedded vector text spans from a PDF page in 300-DPI pixel coordinates."""
    blocks: list[OcrBlockCreate] = []
    text_dict = page.get_text("dict")
    for block in text_dict.get("blocks", []):
        if block.get("type") != 0:
            continue
        for line in block.get("lines", []):
            spans = line.get("spans", [])
            line_text = " ".join(s.get("text", "") for s in spans).strip()
            norm = normalize_engineering_text(line_text)
            if not norm:
                continue
            x0, y0, x1, y1 = line.get("bbox", (0, 0, 0, 0))
            px0, py0, px1, py1 = x0 * zoom, y0 * zoom, x1 * zoom, y1 * zoom
            w = max(1.0, px1 - px0)
            h = max(1.0, py1 - py0)
            category, parsed_meta = classify_ocr_block(norm)
            blocks.append(
                OcrBlockCreate(
                    page_number=page_number,
                    text=norm,
                    normalized_text=norm,
                    confidence=0.99,
                    bbox_x=round(px0, 2),
                    bbox_y=round(py0, 2),
                    bbox_w=round(w, 2),
                    bbox_h=round(h, 2),
                    polygon=[
                        [round(px0, 2), round(py0, 2)],
                        [round(px1, 2), round(py0, 2)],
                        [round(px1, 2), round(py1, 2)],
                        [round(px0, 2), round(py1, 2)],
                    ],
                    source_type="pdf_vector",
                    category=category,
                    parsed_metadata=parsed_meta,
                )
            )
    return blocks


def ingest_drawing(
    file_path: Path,
    output_dir: Path,
    drawing_id: str,
    dpi: int = 300,
) -> list[PreprocessedPage]:
    """
    Convert an uploaded PDF or raster drawing into preprocessed 300-DPI PNG pages
    plus any embedded PDF vector text spans.
    """
    ext = file_path.suffix.lower()
    if ext not in SUPPORTED_EXTENSIONS:
        raise ValueError(f"Unsupported file type '{ext}'. Allowed: {sorted(SUPPORTED_EXTENSIONS)}")

    page_dir = output_dir / drawing_id
    page_dir.mkdir(parents=True, exist_ok=True)
    results: list[PreprocessedPage] = []

    if ext == ".pdf":
        zoom = dpi / 72.0
        matrix = pymupdf.Matrix(zoom, zoom)
        with pymupdf.open(file_path) as doc:
            for idx, page in enumerate(doc, start=1):
                pix = page.get_pixmap(matrix=matrix, alpha=False)
                img_np = np.frombuffer(pix.samples, dtype=np.uint8).reshape(
                    pix.height, pix.width, pix.n
                )
                bgr = cv2.cvtColor(img_np, cv2.COLOR_RGB2BGR)
                vector_blocks = _extract_pdf_vector_blocks(page, idx, zoom)
                is_vector = len(vector_blocks) > 0

                # Skip aggressive rotation if vector coordinates already exist cleanly
                if is_vector:
                    deskewed_bgr = bgr
                    gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
                    clahe = cv2.createCLAHE(clipLimit=1.8, tileGridSize=(8, 8))
                    enhanced_gray = clahe.apply(gray)
                    skew = 0.0
                else:
                    deskewed_bgr, enhanced_gray, skew = _enhance_for_ocr(bgr)

                out_img_path = page_dir / f"page_{idx}.png"
                cv2.imwrite(str(out_img_path), deskewed_bgr)
                h_px, w_px = deskewed_bgr.shape[:2]

                results.append(
                    PreprocessedPage(
                        page_number=idx,
                        dpi=dpi,
                        width_px=w_px,
                        height_px=h_px,
                        skew_angle_deg=skew,
                        is_vector_pdf=is_vector,
                        preprocessed_image_path=out_img_path,
                        ocr_input_image=enhanced_gray,
                        vector_blocks=vector_blocks,
                    )
                )
    else:
        bgr = _load_bgr_image(file_path)
        if bgr is None:
            raise ValueError(f"Unable to decode image file: {file_path.name}")
        deskewed_bgr, enhanced_gray, skew = _enhance_for_ocr(bgr)
        out_img_path = page_dir / "page_1.png"
        cv2.imwrite(str(out_img_path), deskewed_bgr)
        h_px, w_px = deskewed_bgr.shape[:2]
        results.append(
            PreprocessedPage(
                page_number=1,
                dpi=dpi,
                width_px=w_px,
                height_px=h_px,
                skew_angle_deg=skew,
                is_vector_pdf=False,
                preprocessed_image_path=out_img_path,
                ocr_input_image=enhanced_gray,
                vector_blocks=[],
            )
        )

    return results
