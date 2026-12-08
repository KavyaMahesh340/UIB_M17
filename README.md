# M17 Manufacturing Domain Agents — OCR Ingestion & Supabase Persistence

This project implements the **M17 module** up through **2D blueprint ingestion, vision preprocessing, OCR text scanning, and Supabase PostgreSQL persistence**:

1. **Web Upload & API (`FastAPI`)**: Upload `.pdf`, `.png`, `.jpg`/`.jpeg`, `.bmp`, or `.tiff` engineering drawings (or generate a sample CNC bracket blueprint).
2. **Vision Prep (`PyMuPDF` + `OpenCV`)**: Converts PDFs at **300 DPI**, extracts embedded PDF vector text spans when present, estimates & corrects scan skew, and applies CLAHE contrast enhancement.
3. **OCR Scanning (`EasyOCR` + Engineering Classifier)**: Scans text blocks with exact `(x, y, w, h)` bounding boxes and polygons, merges vector & OCR detections without duplicates, categorizes engineering callouts (`dimension`, `tolerance`, `thread`, `material`, `surface_finish`, `gdt`, `note`, `title_block`, `general`), and predicts the manufacturing process (`cnc_machining`, `sheet_metal`, `casting_forging`).
4. **Supabase Database Persistence**: Saves drawing metadata, per-page metrics, and every scanned OCR block into `m17_drawings`, `m17_drawing_pages`, and `m17_ocr_blocks` (plus includes `m17_dfm_rules` and `m17_dfm_findings` tables for the next DFM math phase).

## Setup

### 1. Apply the Supabase SQL Migration
Open your **Supabase Dashboard -> SQL Editor** and run:
- `supabase/migrations/001_m17_ocr_schema.sql`

### 2. Configure `.env`
Copy `.env.example` to `.env` and fill in your Supabase credentials:
```env
SUPABASE_URL=https://your-project-ref.supabase.co
SUPABASE_KEY=your-supabase-service-role-or-anon-key
```

### 3. Run the Application
```powershell
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --port 8000
```
Open `http://127.0.0.1:8000` in your browser.

### 4. Run Tests
```powershell
.\.venv\Scripts\python.exe -m pytest -v
```
