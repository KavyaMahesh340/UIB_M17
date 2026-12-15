from datetime import datetime
from typing import Any, Literal
from pydantic import BaseModel, Field


DrawingStatus = Literal["uploaded", "preprocessed", "ocr_completed", "failed"]
ProcessType = Literal["cnc_machining", "sheet_metal", "casting_forging", "unknown"]
SourceType = Literal["ocr", "pdf_vector"]
BlockCategory = Literal[
    "dimension",
    "tolerance",
    "thread",
    "material",
    "surface_finish",
    "gdt",
    "note",
    "title_block",
    "general",
]


class BoundingBox(BaseModel):
    x: float
    y: float
    w: float
    h: float


class OcrBlockCreate(BaseModel):
    page_number: int = 1
    text: str
    normalized_text: str = ""
    confidence: float = Field(ge=0.0, le=1.0, default=1.0)
    bbox_x: float
    bbox_y: float
    bbox_w: float
    bbox_h: float
    polygon: list[list[float]] = Field(default_factory=list)
    source_type: SourceType = "ocr"
    category: BlockCategory = "general"
    parsed_metadata: dict[str, Any] = Field(default_factory=dict)


class OcrBlockOut(OcrBlockCreate):
    id: str | None = None
    drawing_id: str | None = None
    page_id: str | None = None
    created_at: datetime | None = None


class DrawingPageOut(BaseModel):
    id: str | None = None
    drawing_id: str | None = None
    page_number: int
    dpi: int = 300
    width_px: int
    height_px: int
    skew_angle_deg: float = 0.0
    is_vector_pdf: bool = False
    preprocessed_image_path: str | None = None
    preprocessed_image_url: str | None = None
    page_raw_text: str = ""
    created_at: datetime | None = None


class ProcessPrediction(BaseModel):
    predicted_process: ProcessType = "unknown"
    confidence: float = 0.0
    signals: list[str] = Field(default_factory=list)
    process_scores: dict[str, float] = Field(default_factory=dict)
    rule_evidence: dict[str, list[str]] = Field(default_factory=dict)
    confirmation_prompt: str = ""


class DrawingRecordOut(BaseModel):
    id: str
    tenant_id: str = "default"
    filename: str
    file_type: str
    file_size_bytes: int
    storage_path: str | None = None
    page_count: int
    predicted_process: ProcessType = "unknown"
    process_confidence: float = 0.0
    process_signals: list[str] = Field(default_factory=list)
    confirmed_process: ProcessType | None = None
    process_override_reason: str | None = None
    status: DrawingStatus = "ocr_completed"
    raw_ocr_text: str = ""
    ocr_block_count: int = 0
    ocr_engine: str = "easyocr"
    processing_ms: int | None = None
    error_message: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)
    dfm_summary: dict[str, Any] = Field(default_factory=dict)
    last_dfm_run_at: datetime | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None


class SupabaseReceipt(BaseModel):
    target_url: str = ""
    tables_written: dict[str, int] = Field(default_factory=dict)
    drawing_id: str
    page_ids: list[str] = Field(default_factory=list)
    sample_block_ids: list[str] = Field(default_factory=list)
    storage_path: str | None = None


class ScanDrawingResponse(BaseModel):
    saved_to_supabase: bool
    persistence_note: str = ""
    supabase_receipt: SupabaseReceipt | None = None
    drawing: DrawingRecordOut
    pages: list[DrawingPageOut] = Field(default_factory=list)
    blocks: list[OcrBlockOut] = Field(default_factory=list)
    category_counts: dict[str, int] = Field(default_factory=dict)
    mapped_blocks: dict[str, list[dict[str, Any]]] = Field(default_factory=dict)


class SupabaseVerifyResponse(BaseModel):
    verified: bool
    supabase_url: str = ""
    drawing_id: str
    table_counts: dict[str, int] = Field(default_factory=dict)
    drawing_status: str | None = None
    created_at: datetime | None = None
    message: str


class ConfirmProcessRequest(BaseModel):
    confirmed_process: ProcessType
    override_reason: str | None = None


class DfmRuleOut(BaseModel):
    id: str | None = None
    tenant_id: str = "default"
    process_type: str
    rule_code: str
    title: str
    severity: Literal["critical", "warning", "review"] = "warning"
    formula_description: str = ""
    thresholds: dict[str, Any] = Field(default_factory=dict)
    is_active: bool = True


class CreateDfmRuleRequest(BaseModel):
    tenant_id: str = "default"
    process_type: ProcessType
    rule_code: str = Field(min_length=2, max_length=40)
    title: str = Field(min_length=2, max_length=200)
    severity: Literal["critical", "warning", "review"] = "warning"
    formula_description: str = ""
    thresholds: dict[str, Any] = Field(default_factory=dict)
    is_active: bool = True


class UpdateDfmRuleRequest(BaseModel):
    title: str | None = Field(default=None, min_length=2, max_length=200)
    severity: Literal["critical", "warning", "review"] | None = None
    formula_description: str | None = None
    thresholds: dict[str, Any] | None = None
    is_active: bool | None = None


class DfmFindingOut(BaseModel):
    id: str | None = None
    drawing_id: str
    rule_id: str | None = None
    page_number: int = 1
    rule_code: str
    title: str | None = None
    severity: Literal["critical", "warning", "review"] = "warning"
    measured_value: float | None = None
    threshold_limit: float | None = None
    unit: str | None = None
    bbox: dict[str, Any] = Field(default_factory=dict)
    ai_advice: str = ""
    status: Literal["open", "resolved", "ignored"] = "open"
    created_at: datetime | None = None


class DfmCheckEvaluation(BaseModel):
    rule_code: str
    title: str
    formula: str
    status: Literal["passed", "flagged"]
    details: str


class RunDfmRequest(BaseModel):
    process_type: ProcessType | None = None
    override_reason: str | None = None


class RunDfmResponse(BaseModel):
    saved_to_supabase: bool
    persistence_note: str = ""
    drawing_id: str
    active_process: ProcessType
    agent_name: str
    geometry_summary: list[dict[str, Any]] = Field(default_factory=list)
    evaluations: list[DfmCheckEvaluation] = Field(default_factory=list)
    findings: list[DfmFindingOut] = Field(default_factory=list)
    severity_counts: dict[str, int] = Field(default_factory=dict)
    sheet_metal_inspection: dict[str, Any] | None = None


class UpdateFindingStatusRequest(BaseModel):
    status: Literal["open", "resolved", "ignored"]


class HealthResponse(BaseModel):
    status: str
    ocr_engine: str
    supabase_configured: bool
    supabase_connected: bool
    supabase_tables_ready: bool
    supabase_message: str
