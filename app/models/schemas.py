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
    status: DrawingStatus = "ocr_completed"
    raw_ocr_text: str = ""
    ocr_block_count: int = 0
    ocr_engine: str = "easyocr"
    processing_ms: int | None = None
    error_message: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)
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


class HealthResponse(BaseModel):
    status: str
    ocr_engine: str
    supabase_configured: bool
    supabase_connected: bool
    supabase_tables_ready: bool
    supabase_message: str
