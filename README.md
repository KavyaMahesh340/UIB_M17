# M17 Manufacturing Domain Agents & AI Drawing Checker

Full-stack **M17 module** backed by **FastAPI**, **PyMuPDF**, **OpenCV**, **EasyOCR**, **Shapely**, and **Supabase (PostgreSQL)**:

1. **Web Upload & Multi-Format Ingestion**: Upload `.pdf` (vector or scanned), `.png`, `.jpg`, `.bmp`, or `.tiff` 2D engineering drawings — or run built-in CNC, Sheet Metal, and Casting sample blueprints.
2. **Vision Prep (`PyMuPDF` + `OpenCV`)**: Converts PDFs at **300 DPI**, extracts embedded vector text spans, auto-deskews tilted scans, and applies CLAHE contrast enhancement.
3. **OCR Text Scanning (`EasyOCR` + Engineering Classifier)**: Scans text blocks with bounding boxes, categorizes callouts (`dimension`, `tolerance`, `thread`, `material`, `surface_finish`, `gdt`, `note`, `title_block`), and predicts the manufacturing process.
4. **Process Router & Three M17 Domain Agents (`Shapely` + Configurable Supabase Rules)**:
   - **CNC Machining Agent**: Internal pocket corner radius (`CNC-01`), blind tap-drill clearance (`CNC-02`), deep narrow pocket tool reach (`CNC-03`).
   - **Sheet Metal Agent**: Hole-to-part edge spacing (`SM-01`), hole-to-bend line distance (`SM-02`), corner bend relief notches (`SM-03`).
   - **Casting & Forging Agent**: Wall draft angle & uniformity (`CF-01`), wall-thickness transitions & shrinkage junctions (`CF-02`).
5. **Interactive Redlines, Supabase Persistence & Report Export**:
   - Persists `m17_drawings`, `m17_drawing_pages`, `m17_ocr_blocks`, `m17_dfm_rules`, and `m17_dfm_findings` in Supabase.
   - Pins severity-coded redline boxes onto exact drawing coordinates with plain-English fix advice.
   - Exports annotated **PDF Redline Reports** and Excel-ready **CSV Inspection Sheets**.

## Setup

### 1. Apply Supabase SQL Migrations
Run in order in your Supabase SQL Editor (or via Supabase CLI/MCP):
1. `supabase/migrations/001_m17_ocr_schema.sql`
2. `supabase/migrations/002_m17_dfm_policies_and_rules.sql`

### 2. Configure `.env`
Copy `.env.example` to `.env` and set your Supabase credentials:
```env
SUPABASE_URL=https://your-project-ref.supabase.co
SUPABASE_KEY=your-supabase-publishable-or-service-role-key
```

### 3. Run the Application
```powershell
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```
Open `http://127.0.0.1:8000`.

### 4. Run Tests
```powershell
.\.venv\Scripts\python.exe -m pytest -v
```
