# M17 — Manufacturing Domain Agents & AI Drawing Checker

An end-to-end **Design for Manufacturability (DFM)** and **2D CAD Blueprint Inspection** system for the **M17 module**. It ingests 2D mechanical engineering drawings (`PDF`, `PNG`, `JPG`, `BMP`, `TIFF`), extracts text and 2D geometry, routes blueprints through an interactive **Process Router Confirmation Gate** (`CNC Machining`, `Sheet Metal`, or `Casting & Forging`), runs deterministic geometry & domain-specific DFM checks, pins redline warnings onto exact drawing coordinates, exports annotated PDF/CSV reports, and persists everything in **Supabase (PostgreSQL)**.

---

## End-to-End Workflow (5 Stages)

1. **01. Blueprint Upload & Multi-Format Ingestion**
   - Drag-and-drop web upload for vector PDFs, scanned PDFs, and raster images (`PNG`, `JPG`, `BMP`, `TIFF`), plus built-in sample blueprint generators (`CNC Machining`, `Sheet Metal`, `Casting & Forging`).
2. **02. Vision Prep & Engineering OCR**
   - **PyMuPDF** renders PDFs at **300 DPI** and extracts embedded vector text spans with bounding boxes.
   - **OpenCV** upscales low-resolution raster drawings (up to `2400 px`), estimates and corrects scan skew, and applies unsharp masking + CLAHE contrast enhancement.
   - **PaddleOCR (`rapidocr-onnxruntime`)** (primary) and **EasyOCR** (configurable fallback) extract text blocks, normalize CAD/ISO OCR quirks (e.g., `miled` → `milled`, `Ra32` → `Ra 3.2`, `1SO 2768` → `ISO 2768`, `4XM6X10.12DEEP` → `4X M6 x 1.0 - 12 DEEP`), and classify blocks (`dimension`, `tolerance`, `thread`, `material`, `surface_finish`, `gdt`, `note`, `title_block`, `general`).
3. **03. Hybrid Process Router & Confirmation Gate**
   - Combines a trained **scikit-learn TF-IDF + LogisticRegression** classifier (`app/ml/process_classifier.joblib`) with deterministic engineering keyword rules.
   - Produces a 3-way percentage breakdown (`CNC Machining %`, `Sheet Metal %`, `Casting & Forging %`) with matched rule evidence and prompts the engineer to confirm or override the route before executing domain checks.
4. **04. Context-Aware M17 Domain Agents & 2D Geometry Math**
   - **OpenCV + Shapely** extract solid CAD part contours, internal pockets, sharp ~90° pocket corners, circular holes, and interior bend lines—filtering out sheet border grids, corner fiducials, title blocks, GD&T frames, and thin dimension extension loops.
   - Routes the confirmed drawing via `AGENT_ROUTER` to the dedicated specialist agent loaded with configurable rules from Supabase `m17_dfm_rules`.
5. **05. Interactive Redlines, Supabase Persistence & Report Export**
   - Pins severity-coded redline boxes (`critical`, `warning`, `review`) with plain-English fix advice onto exact drawing coordinates.
   - Saves all records in Supabase (`m17_drawings`, `m17_drawing_pages`, `m17_ocr_blocks`, `m17_dfm_findings`) with live DB verification and exports **annotated PDF Redline Reports** and Excel-ready **CSV Inspection Sheets**.

---

## Technology Stack & Libraries Used

| Layer | Technologies & Libraries | Purpose |
|---|---|---|
| **Web API & Server** | Python 3.14, `FastAPI`, `Uvicorn`, `Pydantic`, `pydantic-settings`, `python-dotenv`, `python-multipart` | Async REST APIs, request validation, static UI serving, `.env` config |
| **Document & Vision Prep** | `PyMuPDF` (`pymupdf`), `OpenCV` (`opencv-python`), `Pillow`, `NumPy` | 300-DPI PDF rendering, vector text extraction, upscaling, deskewing, thick-line solid contour filtering |
| **OCR Engines** | `rapidocr-onnxruntime` (PaddleOCR ONNX, primary), `EasyOCR` + `PyTorch` (optional fallback) | High-accuracy text & bounding-box extraction on dense CAD blueprints |
| **2D Geometry Math** | `Shapely`, `NumPy`, `OpenCV` (`findContours`, `HoughLinesP`, `minEnclosingCircle`, `approxPolyDP`), Python `re` | Hole-to-edge & hole-to-bend clearances, sharp corner angle math, pocket/wall ratios, `mm_per_px` scale calibration |
| **Machine Learning & Routing** | `scikit-learn` (`FeatureUnion`, word + char n-gram `TfidfVectorizer`, `LogisticRegression`), `joblib` | Hybrid ML + rule-based manufacturing process classification (`98.95%` 5-fold CV accuracy on 95 samples) + live feedback retraining |
| **Database & Storage** | `Supabase` (`supabase-py`, PostgreSQL, Row-Level Security, Storage bucket `m17-drawings`) | Multi-tenant persistence for drawings, pages, OCR blocks, configurable DFM rules, and findings (with local JSON fallback if unconfigured) |
| **Report Generation** | `PyMuPDF`, `OpenCV`, Python `csv` | Annotated PDF redline report generation and UTF-8 CSV export |
| **Frontend UI** | `HTML5`, `CSS3`, `Vanilla JavaScript`, inline `SVG` overlay | Interactive blueprint canvas (zoom/fit), color-coded OCR & redline layers, Process Router confirmation cards, Supabase Output Inspector |
| **Testing** | `pytest`, `httpx` | Unit & integration tests for OCR normalization, border exclusion, all 3 domain agents, and PDF/CSV export |

---

## Domain Agents & DFM Rule Matrix

| Agent | Rule Code | DFM Check | Baseline Formula / Threshold |
|---|---|---|---|
| **CNC Machining Agent** | `CNC-01` | Internal Pocket Corner Radius | `Radius >= 1.5 mm` (`>= 1/3 pocket depth`) & sharp ~90° pocket corner detection |
| **CNC Machining Agent** | `CNC-02` | Blind Tap-Drill Clearance | `Drill depth >= thread depth + 1.5 * pitch` (supports both `DEPTH` and `DEEP` blind callouts) |
| **CNC Machining Agent** | `CNC-03` | Deep Narrow Pocket Tool Reach | `Pocket depth / min width <= 4.0` |
| **Sheet Metal Agent** | `SM-01` | Hole-to-Part Edge Spacing | `Clearance >= 2.0 * sheet thickness` |
| **Sheet Metal Agent** | `SM-02` | Hole-to-Bend Line Distance | `Clearance >= 2.5 * thickness + bend radius` |
| **Sheet Metal Agent** | `SM-03` | Corner Bend Relief Notches | Verifies bend relief notch note (`>= 1.0 * sheet thickness`) when bends are present |
| **Casting & Forging Agent** | `CF-01` | Wall Draft Angle & Uniformity | `>= 1.0° external / >= 2.0° internal` draft angle |
| **Casting & Forging Agent** | `CF-02` | Wall-Thickness Uniformity & Junctions | `Max wall / min wall ratio <= 2.0x` |

---

## Project Structure

```text
m17model/
├── app/
│   ├── __init__.py
│   ├── config.py                     # Settings loader (.env)
│   ├── main.py                       # FastAPI app entrypoint & static mounts
│   ├── ml/
│   │   ├── training_corpus.py        # 90-sample curated CNC / Sheet Metal / Casting CAD corpus
│   │   ├── process_classifier.joblib # Trained TF-IDF + LogisticRegression router model
│   │   └── training_metrics.json     # Cross-validation accuracy & sample counts
│   ├── models/
│   │   └── schemas.py                # Pydantic request/response schemas
│   ├── routers/
│   │   ├── m17.py                    # Upload, OCR scan, sample blueprints, Supabase verify, process confirm
│   │   └── m17_dfm.py                # Run DFM agent, rules, findings status, PDF/CSV report, model retrain
│   └── services/
│       ├── ingestion.py              # PyMuPDF 300-DPI PDF rendering, vector extraction, OpenCV upscaling/deskew
│       ├── ocr_service.py            # RapidOCR (PaddleOCR ONNX) & EasyOCR scanning + vector/OCR merging
│       ├── ocr_classifier.py         # CAD text normalization, block categorization, hybrid ML + rule router
│       ├── block_mapper.py           # Maps OCR blocks into validated title/notes/dimension/GD&T/material-finish rows
│       ├── geometry_extractor.py     # Thick-line CAD contour, hole, pocket, bend line & Shapely clearance math
│       ├── dfm_agents.py             # AGENT_ROUTER + CNC, Sheet Metal, and Casting/Forging domain agents
│       ├── report_export.py          # Annotated Redline PDF & CSV report builders
│       └── supabase_client.py        # Supabase CRUD, verification queries & local fallback store
├── scripts/
│   └── train_process_classifier.py   # Script to train/evaluate the scikit-learn process classifier
├── static/
│   ├── index.html                    # M17 Studio UI (5-stage stepper, Process Router gate, Supabase Inspector)
│   ├── styles.css                    # Responsive engineering dashboard & SVG overlay styling
│   └── app.js                        # Canvas zoom/overlays, router confirmation, DFM findings & DB verification
├── supabase/migrations/
│   ├── 001_m17_ocr_schema.sql        # Core tables, indexes, triggers, RLS, baseline rules & storage bucket
│   ├── 002_m17_dfm_policies_and_rules.sql # Findings/rules RLS write policies & expanded rule seeds
│   ├── 003_m17_mapped_block_tables.sql    # (superseded by 004) public.*_blocks variant of the mapped tables
│   └── 004_ocr_blocks_schema.sql          # Active `ocr_blocks` schema: title/notes/dimension/GD&T/material-finish blocks
├── tests/
│   ├── test_m17_ocr.py               # OCR classifier, PDF vector & Supabase persistence tests
│   └── test_m17_dfm.py               # Geometry extractor, CNC/Sheet/Casting agents, border exclusion & export tests
├── .env.example
├── .gitignore
└── requirements.txt
```

---

## Supabase Database Schema

- **`public.m17_drawings`** — Master drawing metadata, `raw_ocr_text`, `ocr_block_count`, `predicted_process`, `process_confidence`, `process_signals`, `confirmed_process`, `process_override_reason`, `dfm_summary`, `last_dfm_run_at`, and `metadata` (`process_scores`, `rule_evidence`).
- **`public.m17_drawing_pages`** — Per-page vision prep metrics (`dpi`, `width_px`, `height_px`, `skew_angle_deg`, `is_vector_pdf`, `preprocessed_image_path`).
- **`public.m17_ocr_blocks`** — Every scanned text block with `confidence`, `bbox_x/y/w/h`, `polygon`, `source_type` (`ocr` | `pdf_vector`), `category`, and `parsed_metadata`.
- **`ocr_blocks.title_block`**, **`ocr_blocks.notes_block`**, **`ocr_blocks.dimension_block`**, **`ocr_blocks.gdt_block`**, **`ocr_blocks.material_finish_block`** — Normalized, validated rows produced by `app/services/block_mapper.py` from the raw OCR blocks (migration `004`).
- **`public.m17_dfm_rules`** — Multi-tenant configurable JSONB thresholds per process (`CNC-01..03`, `SM-01..03`, `CF-01..02`).
- **`public.m17_dfm_findings`** — Persisted DFM violations with `rule_code`, `severity`, `measured_value`, `threshold_limit`, `bbox`, `ai_advice`, and `status` (`open` | `resolved` | `ignored`).
- **Storage Bucket:** `m17-drawings` (optional raw/preprocessed file upload via `UPLOAD_TO_SUPABASE_STORAGE=true`).

---

## Key API Endpoints

| Method | Endpoint | Description |
|---|---|---|
| `GET` | `/api/health` | Check OCR engine readiness and live Supabase table connectivity |
| `POST` | `/api/m17/drawings/scan` | Upload a drawing (`PDF`/`PNG`/`JPG`), run Vision Prep + OCR, classify process, and save to Supabase |
| `POST` | `/api/m17/drawings/scan-sample?process=...` | Generate & scan a sample `cnc_machining`, `sheet_metal`, or `casting_forging` blueprint |
| `GET` | `/api/m17/drawings` | List scanned drawings from Supabase |
| `GET` | `/api/m17/drawings/{drawing_id}` | Fetch drawing, pages, OCR blocks, and Supabase persistence receipt |
| `GET` | `/api/m17/drawings/{drawing_id}/verify` | Re-query Supabase directly for live row counts across all 4 drawing tables |
| `PATCH` | `/api/m17/drawings/{drawing_id}/process` | Confirm or override the predicted manufacturing process |
| `POST` | `/api/m17/drawings/{drawing_id}/run-dfm` | Route confirmed drawing to CNC / Sheet Metal / Casting agent and save findings to Supabase |
| `GET` | `/api/m17/drawings/{drawing_id}/findings` | Fetch persisted DFM findings from Supabase |
| `PATCH` | `/api/m17/findings/{finding_id}` | Update finding status (`open`, `resolved`, `ignored`) |
| `GET` | `/api/m17/rules` | Fetch active DFM rules from `m17_dfm_rules` |
| `GET` | `/api/m17/drawings/{drawing_id}/report?format=pdf\|csv` | Download annotated PDF Redline Report or Excel-compatible CSV |
| `POST` | `/api/m17/model/retrain` | Retrain the ML process classifier combining the built-in corpus and confirmed Supabase drawings |

---

## Setup & Running Locally

### 1. Apply Supabase Migrations
Run these files in order in your **Supabase SQL Editor** (or via Supabase CLI/MCP):
1. `supabase/migrations/001_m17_ocr_schema.sql`
2. `supabase/migrations/002_m17_dfm_policies_and_rules.sql`
3. `supabase/migrations/004_ocr_blocks_schema.sql`

> `003_m17_mapped_block_tables.sql` is superseded by `004` (the app writes to the `ocr_blocks` schema, not `public.*_blocks`) and can be skipped.
>
> After applying `004`, add `ocr_blocks` to **Dashboard → Project Settings → Data API → Exposed schemas**, otherwise PostgREST returns `PGRST106` and mapped blocks silently fall back to the local store.

### 2. Configure Environment (`.env`)
Copy `.env.example` to `.env` and fill in your Supabase project credentials:
```env
SUPABASE_URL=https://your-project-ref.supabase.co
SUPABASE_KEY=your-supabase-publishable-or-service-role-key
OCR_ENGINE=paddleocr
RENDER_DPI=300
```

### 3. Install Dependencies & Train/Verify Model
```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe scripts\train_process_classifier.py
```

### 4. Start the Server
```powershell
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```
Open **http://127.0.0.1:8000** in your browser.

### 5. Run Tests
```powershell
.\.venv\Scripts\python.exe -m pytest tests\test_m17_dfm.py -v
```
