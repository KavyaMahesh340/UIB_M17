from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import cv2
import numpy as np
from shapely.geometry import LineString, Point, Polygon, box as shapely_box

from app.models.schemas import OcrBlockOut


@dataclass
class DetectedHole:
    page_number: int
    cx: float
    cy: float
    radius_px: float
    diameter_mm: float
    edge_clearance_mm: float | None
    bend_clearance_mm: float | None
    bbox: dict[str, float]


@dataclass
class DetectedPocket:
    page_number: int
    width_mm: float
    height_mm: float
    sharp_corners: list[dict[str, float]] = field(default_factory=list)
    bbox: dict[str, float] = field(default_factory=dict)


@dataclass
class ExtractedGeometry:
    page_number: int
    mm_per_px: float
    scale_source: str
    part_count: int
    holes: list[DetectedHole] = field(default_factory=list)
    pockets: list[DetectedPocket] = field(default_factory=list)
    bend_line_count: int = 0
    wall_thickness_ratio: float | None = None
    summary: dict[str, Any] = field(default_factory=dict)


def _calibrate_scale(
    part_boxes: list[tuple[int, int, int, int]],
    ocr_blocks: list[OcrBlockOut],
) -> tuple[float, str]:
    """
    Estimate mm-per-pixel scale by matching the largest linear dimension callout
    against the primary part bounding box width/height.
    """
    if not part_boxes:
        return 0.2, "default_estimated"

    max_part_span_px = max(max(w, h) for _, _, w, h in part_boxes)
    if max_part_span_px <= 0:
        return 0.2, "default_estimated"

    candidate_mms: list[float] = []
    for blk in ocr_blocks:
        if blk.category in ("dimension", "tolerance"):
            m = re.match(r"^\s*(?:\d+[xX]\s*)?(\d+(?:[.,]\d+)?)", blk.text)
            if m:
                val = float(m.group(1).replace(",", "."))
                if 20.0 <= val <= 2000.0:
                    candidate_mms.append(val)

    if candidate_mms:
        largest_mm = max(candidate_mms)
        return round(largest_mm / max_part_span_px, 5), "ocr_calibrated"

    return round(200.0 / max_part_span_px, 5), "default_estimated"


def _is_border_grid_or_title_box(
    x: int, y: int, w: int, h: int, img_w: int, img_h: int
) -> bool:
    """
    Exclude outer CAD drawing frames, A-F / 1-8 zone reference ruler cells,
    corner fiducial squares, and the bottom-right title block / notes area.
    """
    area_ratio = (w * h) / max(1, img_w * img_h)
    # Outer or inner sheet drawing frame
    if area_ratio > 0.42:
        return True
    if w > img_w * 0.72 and h > img_h * 0.72:
        return True

    # Outer 6.5% margin band (zone rulers, corner fiducial marks)
    margin_x = img_w * 0.065
    margin_y = img_h * 0.065
    if x < margin_x or (x + w) > (img_w - margin_x) or y < margin_y or (y + h) > (img_h - margin_y):
        if w < img_w * 0.14 or h < img_h * 0.14 or area_ratio > 0.25:
            return True

    # Bottom-right title block & general notes area
    if x > img_w * 0.48 and y > img_h * 0.58:
        return True

    return False


def _overlaps_ocr_annotation_frame(
    x: int, y: int, w: int, h: int, ocr_blocks: list[OcrBlockOut]
) -> bool:
    """Detect GD&T feature control frames, datum tags, and dimension boxes enclosing OCR text."""
    cnt_area = max(1.0, float(w * h))
    # Tiny rectangular frames (datum boxes [A], [B], basic dims [15], GD&T [|0.2|B])
    if cnt_area < 26000 and (h < 75 or w < 75):
        return True

    cnt_poly = shapely_box(x, y, x + w, y + h)
    covered = 0.0
    for blk in ocr_blocks:
        blk_poly = shapely_box(
            blk.bbox_x, blk.bbox_y, blk.bbox_x + blk.bbox_w, blk.bbox_y + blk.bbox_h
        )
        if cnt_poly.intersects(blk_poly):
            covered += cnt_poly.intersection(blk_poly).area
    return (covered / cnt_area) > 0.18


def _detect_sharp_corners(
    approx_pts: np.ndarray,
    page_number: int,
    ocr_blocks: list[OcrBlockOut],
) -> list[dict[str, float]]:
    """Find near-90-degree sharp corners on an internal pocket contour, avoiding OCR labels."""
    pts = approx_pts.reshape(-1, 2)
    n = len(pts)
    if n < 4 or n > 10:
        return []

    sharp: list[dict[str, float]] = []
    for i in range(n):
        p_prev = pts[(i - 1) % n].astype(float)
        p_curr = pts[i].astype(float)
        p_next = pts[(i + 1) % n].astype(float)

        v1 = p_prev - p_curr
        v2 = p_next - p_curr
        len1 = float(np.linalg.norm(v1))
        len2 = float(np.linalg.norm(v2))
        if len1 < 35.0 or len2 < 35.0:
            continue

        cos_theta = float(np.dot(v1, v2) / (len1 * len2))
        cos_theta = max(-1.0, min(1.0, cos_theta))
        angle_deg = math.degrees(math.acos(cos_theta))
        if 82.0 <= angle_deg <= 98.0:
            cx, cy = float(p_curr[0]), float(p_curr[1])
            # Ignore corners overlapping text callouts
            near_text = any(
                (b.bbox_x - 10 <= cx <= b.bbox_x + b.bbox_w + 10)
                and (b.bbox_y - 10 <= cy <= b.bbox_y + b.bbox_h + 10)
                for b in ocr_blocks
            )
            if near_text:
                continue
            sharp.append(
                {
                    "page_number": page_number,
                    "x": round(max(0.0, cx - 28.0), 1),
                    "y": round(max(0.0, cy - 28.0), 1),
                    "w": 56.0,
                    "h": 56.0,
                    "angle_deg": round(angle_deg, 1),
                }
            )
    return sharp


def extract_page_geometry(
    image_path: Path,
    page_number: int,
    ocr_blocks: list[OcrBlockOut],
) -> ExtractedGeometry:
    """Extract 2D part boundaries, holes, pockets, bend lines, and Shapely clearances."""
    img = cv2.imread(str(image_path), cv2.IMREAD_GRAYSCALE)
    if img is None:
        return ExtractedGeometry(
            page_number=page_number,
            mm_per_px=0.2,
            scale_source="unavailable",
            part_count=0,
            summary={"error": "Image could not be loaded for geometry extraction."},
        )

    img_h, img_w = img.shape[:2]
    scale_factor = max(1.0, max(img_w, img_h) / 1600.0)
    min_hole_w = int(10 * scale_factor)
    max_hole_w = int(280 * scale_factor)
    min_part_area = int(6000 * (scale_factor ** 2))
    min_part_span = int(70 * scale_factor)

    # Separate thick CAD object outlines from thin dimension/extension lines
    _, dark_binary = cv2.threshold(img, 150, 255, cv2.THRESH_BINARY_INV)
    if scale_factor >= 1.25:
        open_k = np.ones((2, 2), np.uint8)
        solid_mask = cv2.morphologyEx(dark_binary, cv2.MORPH_OPEN, open_k, iterations=1)
    else:
        solid_mask = cv2.morphologyEx(dark_binary, cv2.MORPH_CLOSE, np.ones((3, 3), np.uint8), iterations=1)

    contours, hierarchy = cv2.findContours(solid_mask, cv2.RETR_TREE, cv2.CHAIN_APPROX_SIMPLE)
    # Fallback to full binary mask if strict thick-line pass found no contours
    if not contours:
        _, fallback_bin = cv2.threshold(img, 200, 255, cv2.THRESH_BINARY_INV)
        contours, hierarchy = cv2.findContours(
            cv2.morphologyEx(fallback_bin, cv2.MORPH_CLOSE, np.ones((3, 3), np.uint8)),
            cv2.RETR_TREE,
            cv2.CHAIN_APPROX_SIMPLE,
        )

    part_polygons: list[tuple[int, Polygon, tuple[int, int, int, int]]] = []
    pocket_candidates: list[tuple[int, np.ndarray, tuple[int, int, int, int]]] = []
    hole_candidates: list[tuple[float, float, float]] = []

    if hierarchy is not None and len(contours) > 0:
        for idx, cnt in enumerate(contours):
            area = cv2.contourArea(cnt)
            if area < 400 * (scale_factor ** 2):
                continue
            x, y, w, h = cv2.boundingRect(cnt)
            if _is_border_grid_or_title_box(x, y, w, h, img_w, img_h):
                continue

            peri = cv2.arcLength(cnt, True)
            circularity = (4.0 * math.pi * area / (peri * peri)) if peri > 0 else 0.0

            if circularity >= 0.78 and min_hole_w <= w <= max_hole_w and min_hole_w <= h <= max_hole_w:
                (cx, cy), radius = cv2.minEnclosingCircle(cnt)
                if not any(
                    math.hypot(cx - hx, cy - hy) < max(radius, hr) * 0.7
                    for hx, hy, hr in hole_candidates
                ):
                    hole_candidates.append((float(cx), float(cy), float(radius)))
                continue

            if area >= min_part_area and w >= min_part_span and h >= min_part_span:
                if _overlaps_ocr_annotation_frame(x, y, w, h, ocr_blocks):
                    continue
                pts = cnt.reshape(-1, 2)
                if len(pts) >= 3:
                    poly = Polygon(pts).buffer(0)
                    if poly.geom_type == "MultiPolygon":
                        poly = max(poly.geoms, key=lambda g: g.area)
                    if poly.is_valid and not poly.is_empty and poly.geom_type == "Polygon":
                        part_polygons.append((idx, poly, (x, y, w, h)))

        # Separate outer orthographic part views from strictly enclosed internal pockets
        outer_parts: list[tuple[int, Polygon, tuple[int, int, int, int]]] = []
        for idx, poly, box in part_polygons:
            enclosing = [
                (p_idx, p_poly)
                for p_idx, p_poly, _ in part_polygons
                if p_idx != idx
                and p_poly.contains(poly.representative_point())
                and p_poly.area > poly.area * 1.25
            ]
            if enclosing:
                # Ignore nested inner views that occupy > 75% of parent or look like whole views
                parent_area = max(p.area for _, p in enclosing)
                if 0.04 * parent_area <= poly.area <= 0.70 * parent_area:
                    pocket_candidates.append((idx, contours[idx], box))
            else:
                outer_parts.append((idx, poly, box))

        if not outer_parts and part_polygons:
            outer_parts = part_polygons
    else:
        outer_parts = []

    mm_per_px, scale_source = _calibrate_scale([box for _, _, box in outer_parts], ocr_blocks)

    # Detect interior bend lines that span at least 45% of an enclosing part view
    edges = cv2.Canny(img, 50, 150)
    raw_lines = cv2.HoughLinesP(
        edges,
        rho=1,
        theta=np.pi / 180,
        threshold=70,
        minLineLength=int(80 * scale_factor),
        maxLineGap=int(12 * scale_factor),
    )
    bend_lines: list[LineString] = []
    if raw_lines is not None:
        for line in raw_lines.reshape(-1, 4):
            x1, y1, x2, y2 = [float(v) for v in line]
            seg = LineString([(x1, y1), (x2, y2)])
            mid = seg.interpolate(0.5, normalized=True)
            for _, p_poly, (_, _, pw, ph) in outer_parts:
                min_span = 0.45 * min(pw, ph)
                if seg.length >= min_span and p_poly.contains(mid) and p_poly.boundary.distance(mid) > 15.0 * scale_factor:
                    bend_lines.append(seg)
                    break

    # Compute Shapely clearances for every detected hole
    holes: list[DetectedHole] = []
    for cx, cy, rad_px in hole_candidates:
        pt = Point(cx, cy)
        edge_dist_px: float | None = None
        for _, p_poly, _ in outer_parts:
            if p_poly.contains(pt):
                dist = max(0.0, float(p_poly.boundary.distance(pt)) - rad_px)
                edge_dist_px = dist if edge_dist_px is None else min(edge_dist_px, dist)

        bend_dist_px: float | None = None
        for b_line in bend_lines:
            dist = max(0.0, float(b_line.distance(pt)) - rad_px)
            bend_dist_px = dist if bend_dist_px is None else min(bend_dist_px, dist)

        holes.append(
            DetectedHole(
                page_number=page_number,
                cx=round(cx, 1),
                cy=round(cy, 1),
                radius_px=round(rad_px, 1),
                diameter_mm=round(rad_px * 2.0 * mm_per_px, 2),
                edge_clearance_mm=(
                    round(edge_dist_px * mm_per_px, 2) if edge_dist_px is not None else None
                ),
                bend_clearance_mm=(
                    round(bend_dist_px * mm_per_px, 2) if bend_dist_px is not None else None
                ),
                bbox={
                    "x": round(max(0.0, cx - rad_px - 6), 1),
                    "y": round(max(0.0, cy - rad_px - 6), 1),
                    "w": round(rad_px * 2 + 12, 1),
                    "h": round(rad_px * 2 + 12, 1),
                },
            )
        )

    pockets: list[DetectedPocket] = []
    for _, cnt, (px, py, pw, ph) in pocket_candidates:
        peri = cv2.arcLength(cnt, True)
        approx = cv2.approxPolyDP(cnt, 0.02 * peri, True)
        sharp = _detect_sharp_corners(approx, page_number, ocr_blocks)
        pockets.append(
            DetectedPocket(
                page_number=page_number,
                width_mm=round(pw * mm_per_px, 2),
                height_mm=round(ph * mm_per_px, 2),
                sharp_corners=sharp,
                bbox={"x": float(px), "y": float(py), "w": float(pw), "h": float(ph)},
            )
        )

    wall_ratio: float | None = None
    if len(outer_parts) >= 1 and pockets:
        _, main_poly, _ = max(outer_parts, key=lambda item: item[1].area)
        p_box = pockets[0].bbox
        walls = [
            p_box["x"] - main_poly.bounds[0],
            main_poly.bounds[2] - (p_box["x"] + p_box["w"]),
            p_box["y"] - main_poly.bounds[1],
            main_poly.bounds[3] - (p_box["y"] + p_box["h"]),
        ]
        valid_walls = [w for w in walls if w > 5.0 * scale_factor]
        if len(valid_walls) >= 2:
            wall_ratio = round(max(valid_walls) / min(valid_walls), 2)

    return ExtractedGeometry(
        page_number=page_number,
        mm_per_px=mm_per_px,
        scale_source=scale_source,
        part_count=len(outer_parts),
        holes=holes,
        pockets=pockets,
        bend_line_count=len(bend_lines),
        wall_thickness_ratio=wall_ratio,
        summary={
            "mm_per_px": mm_per_px,
            "scale_source": scale_source,
            "part_contours": len(outer_parts),
            "holes_detected": len(holes),
            "pockets_detected": len(pockets),
            "bend_lines_detected": len(bend_lines),
            "wall_thickness_ratio": wall_ratio,
        },
    )
