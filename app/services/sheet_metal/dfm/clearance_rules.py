from __future__ import annotations

import math
from typing import Any

from shapely.geometry import Polygon, box as shapely_box


def feature_to_shapely(feat: dict[str, Any]) -> Polygon | None:
    """Convert a feature dict (with bbox_mm or center/radius_mm) into a 2D Shapely geometry."""
    bbox = feat.get("bbox_mm")
    if isinstance(bbox, dict) and {"x", "y", "w", "h"}.issubset(bbox.keys()):
        x, y, w, h = float(bbox["x"]), float(bbox["y"]), float(bbox["w"]), float(bbox["h"])
        if w > 0 and h > 0:
            return shapely_box(x, y, x + w, y + h)
    return None


def pairwise_edge_ligament_mm(a: dict[str, Any], b: dict[str, Any]) -> float | None:
    """Compute minimum 2D edge-to-edge distance (mm) between two circular or polygonal features."""
    if "cx_mm" in a and "cy_mm" in a and "diameter_mm" in a and "cx_mm" in b and "cy_mm" in b and "diameter_mm" in b:
        dist_centers = math.hypot(float(a["cx_mm"]) - float(b["cx_mm"]), float(a["cy_mm"]) - float(b["cy_mm"]))
        return round(max(0.0, dist_centers - 0.5 * (float(a["diameter_mm"]) + float(b["diameter_mm"]))), 3)

    poly_a = feature_to_shapely(a)
    poly_b = feature_to_shapely(b)
    if poly_a is not None and poly_b is not None:
        return round(float(poly_a.distance(poly_b)), 3)
    return None


def pairwise_overlap_area_mm2(a: dict[str, Any], b: dict[str, Any]) -> float:
    """Compute 2D Shapely intersection area (mm^2) between two features."""
    poly_a = feature_to_shapely(a)
    poly_b = feature_to_shapely(b)
    if poly_a is not None and poly_b is not None and poly_a.intersects(poly_b):
        return round(float(poly_a.intersection(poly_b).area), 4)
    return 0.0
