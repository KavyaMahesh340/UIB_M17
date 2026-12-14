from __future__ import annotations

import math


_LENGTH_TO_MM: dict[str, float] = {
    "mm": 1.0,
    "millimeter": 1.0,
    "millimeters": 1.0,
    "cm": 10.0,
    "m": 1000.0,
    "in": 25.4,
    "inch": 25.4,
    "inches": 25.4,
}

_ANGLE_TO_DEG: dict[str, float] = {
    "deg": 1.0,
    "degree": 1.0,
    "degrees": 1.0,
    "°": 1.0,
    "rad": 180.0 / math.pi,
    "radian": 180.0 / math.pi,
    "radians": 180.0 / math.pi,
}


def normalize_unit(unit: str | None) -> str:
    if not unit:
        return ""
    u = unit.strip().lower()
    if u in _LENGTH_TO_MM:
        return "in" if u in ("in", "inch", "inches") else ("cm" if u == "cm" else ("m" if u == "m" else "mm"))
    if u in _ANGLE_TO_DEG:
        return "rad" if u.startswith("rad") else "deg"
    return u


def convert_length(value: float, from_unit: str, to_unit: str = "mm") -> float:
    """Convert a length measurement between mm, cm, m, and inches."""
    src = from_unit.strip().lower()
    dst = to_unit.strip().lower()
    if src not in _LENGTH_TO_MM:
        raise ValueError(f"Unsupported length unit '{from_unit}'.")
    if dst not in _LENGTH_TO_MM:
        raise ValueError(f"Unsupported target length unit '{to_unit}'.")
    mm_val = float(value) * _LENGTH_TO_MM[src]
    return round(mm_val / _LENGTH_TO_MM[dst], 4)


def convert_angle(value: float, from_unit: str, to_unit: str = "deg") -> float:
    """Convert an angle measurement between degrees and radians."""
    src = from_unit.strip().lower()
    dst = to_unit.strip().lower()
    if src not in _ANGLE_TO_DEG:
        raise ValueError(f"Unsupported angle unit '{from_unit}'.")
    if dst not in _ANGLE_TO_DEG:
        raise ValueError(f"Unsupported target angle unit '{to_unit}'.")
    deg_val = float(value) * _ANGLE_TO_DEG[src]
    return round(deg_val / _ANGLE_TO_DEG[dst], 4)
