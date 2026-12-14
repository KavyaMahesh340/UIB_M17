from __future__ import annotations

import csv
import io
from pathlib import Path

import cv2
import pymupdf

from app.models.schemas import DfmFindingOut, DrawingPageOut, DrawingRecordOut
from app.services.ingestion import _load_bgr_image


_SEVERITY_RGB = {
    "critical": (220, 38, 38),
    "warning": (217, 119, 6),
    "review": (37, 99, 235),
}


def generate_dfm_csv(
    drawing: DrawingRecordOut,
    findings: list[DfmFindingOut],
) -> bytes:
    """Export M17 DFM findings as a UTF-8 CSV report suitable for Excel."""
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(
        [
            "Drawing ID",
            "Filename",
            "Process",
            "Rule Code",
            "Severity",
            "Page",
            "Measured Value",
            "Threshold Limit",
            "BBox (x,y,w,h)",
            "Status",
            "Fix Recommendation",
        ]
    )
    active_proc = drawing.confirmed_process or drawing.predicted_process
    for f in findings:
        bbox = f.bbox or {}
        bbox_str = f"({bbox.get('x', 0)}, {bbox.get('y', 0)}, {bbox.get('w', 0)}, {bbox.get('h', 0)})"
        writer.writerow(
            [
                drawing.id,
                drawing.filename,
                active_proc,
                f.rule_code,
                f.severity.upper(),
                f.page_number,
                f.measured_value if f.measured_value is not None else "",
                f.threshold_limit if f.threshold_limit is not None else "",
                bbox_str,
                f.status,
                f.ai_advice,
            ]
        )
    return buf.getvalue().encode("utf-8-sig")


def generate_dfm_pdf(
    drawing: DrawingRecordOut,
    pages: list[DrawingPageOut],
    findings: list[DfmFindingOut],
) -> bytes:
    """Generate an annotated PDF redline report with pinned bounding boxes and fix advice."""
    doc = pymupdf.open()
    active_proc = drawing.confirmed_process or drawing.predicted_process

    # Page 1+: Annotated blueprint pages with redline boxes
    for p in pages:
        if not p.preprocessed_image_path:
            continue
        img_path = Path(p.preprocessed_image_path)
        if not img_path.exists():
            continue
        bgr = _load_bgr_image(img_path)
        if bgr is None:
            continue

        page_findings = [f for f in findings if f.page_number == p.page_number]
        for idx, f in enumerate(page_findings, start=1):
            bbox = f.bbox or {}
            x = int(float(bbox.get("x", 0)))
            y = int(float(bbox.get("y", 0)))
            w = int(float(bbox.get("w", 40)))
            h = int(float(bbox.get("h", 40)))
            r, g, b = _SEVERITY_RGB.get(f.severity, (220, 38, 38))
            bgr_color = (b, g, r)
            cv2.rectangle(bgr, (x, y), (x + w, y + h), bgr_color, 4)
            label = f"#{idx} {f.rule_code} ({f.severity.upper()})"
            cv2.putText(
                bgr,
                label,
                (x, max(24, y - 10)),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.7,
                bgr_color,
                2,
                cv2.LINE_AA,
            )

        ok, encoded = cv2.imencode(".png", bgr)
        if not ok:
            continue
        h_px, w_px = bgr.shape[:2]
        pdf_page = doc.new_page(width=w_px, height=h_px)
        pdf_page.insert_image(pymupdf.Rect(0, 0, w_px, h_px), stream=encoded.tobytes())

    # Summary table page
    summary_page = doc.new_page(width=842, height=595)
    y_cursor = 48
    summary_page.insert_text(
        (40, y_cursor),
        f"M17 Manufacturing Domain Agent Report — {drawing.filename}",
        fontsize=16,
    )
    y_cursor += 24
    summary_page.insert_text(
        (40, y_cursor),
        f"Drawing ID: {drawing.id}  |  Process: {active_proc}  |  Findings: {len(findings)}",
        fontsize=10,
    )
    y_cursor += 28

    if not findings:
        summary_page.insert_text(
            (40, y_cursor),
            "All evaluated M17 DFM checks passed with zero open findings.",
            fontsize=11,
        )
    else:
        for idx, f in enumerate(findings, start=1):
            if y_cursor > 520:
                summary_page = doc.new_page(width=842, height=595)
                y_cursor = 48
            header = (
                f"[{idx}] {f.rule_code} ({f.severity.upper()}) | Page {f.page_number} | "
                f"Measured: {f.measured_value} | Limit: {f.threshold_limit} | Status: {f.status}"
            )
            summary_page.insert_text((40, y_cursor), header, fontsize=10)
            y_cursor += 16
            rect = pymupdf.Rect(52, y_cursor, 800, y_cursor + 44)
            summary_page.insert_textbox(rect, f.ai_advice, fontsize=9)
            y_cursor += 50

    pdf_bytes = doc.tobytes()
    doc.close()
    return pdf_bytes
