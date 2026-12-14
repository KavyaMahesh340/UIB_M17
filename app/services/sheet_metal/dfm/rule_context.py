from __future__ import annotations

from typing import Any
from pydantic import BaseModel, Field


class UnifiedEvidence(BaseModel):
    drawing_id: str
    page_number: int = 1
    feature_id: str
    feature_type: str
    bbox: dict[str, Any] = Field(default_factory=dict)
    pixel_coordinates: dict[str, float] = Field(default_factory=dict)
    cad_coordinates: dict[str, float] | None = None
    ocr_evidence: list[str] = Field(default_factory=list)
    detected_dimensions: dict[str, float] = Field(default_factory=dict)
    measured_dimensions: dict[str, float] = Field(default_factory=dict)
    measurement_units: str = "mm"
    calibration_status: str = "uncalibrated"
    confidence: float = 0.0
    uncertainty_flags: list[str] = Field(default_factory=list)
    source_agent: str = "Sheet Metal Master Agent"
    source_reference: str = ""


class MachineConstraints(BaseModel):
    machine_name: str = "default_sheet_metal_cell"
    configured: bool = False
    laser_min_feature_mm: float | None = None
    laser_max_sheet_x_mm: float | None = None
    laser_max_sheet_y_mm: float | None = None
    punch_min_hole_mm: float | None = None
    press_brake_min_flange_mm: float | None = None
    press_brake_max_bend_length_mm: float | None = None
    press_brake_min_v_die_mm: float | None = None
    forming_min_clearance_mm: float | None = None


class SheetMetalRuleContext(BaseModel):
    drawing_id: str
    tenant_id: str = "default"
    thickness_mm: float | None = None
    thickness_unit: str = "mm"
    thickness_calibrated: bool = False
    thickness_conflict: bool = False
    material: str | None = None
    material_category: str | None = None  # aluminum, mild_steel, stainless_steel, etc.
    material_conflict: bool = False
    bend_radius_mm: float | None = None
    bend_radius_conflict: bool = False
    scale_source: str = "unavailable"
    mm_per_px: float | None = None
    mcp_connected: bool = False
    mcp_document: str | None = None
    machine: MachineConstraints = Field(default_factory=MachineConstraints)
    features: list[UnifiedEvidence] = Field(default_factory=list)
    conflicts: list[str] = Field(default_factory=list)
    ocr_texts: list[str] = Field(default_factory=list)
    part_bounds_mm: list[dict[str, float]] = Field(default_factory=list)
    # Raw Shapely-backed spatial records (serializable dicts for clean context passing)
    holes: list[dict[str, Any]] = Field(default_factory=list)
    bends: list[dict[str, Any]] = Field(default_factory=list)
    cutouts: list[dict[str, Any]] = Field(default_factory=list)
    slots: list[dict[str, Any]] = Field(default_factory=list)
    reliefs: list[dict[str, Any]] = Field(default_factory=list)
    flanges: list[dict[str, Any]] = Field(default_factory=list)
