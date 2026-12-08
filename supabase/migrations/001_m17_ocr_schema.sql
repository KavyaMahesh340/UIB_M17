-- M17 Manufacturing Domain Agents - OCR & Ingestion Schema for Supabase (PostgreSQL)

create extension if not exists pgcrypto;

-- 1. Drawings master record (upload + OCR scan summary + process classification)
create table if not exists public.m17_drawings (
    id uuid primary key default gen_random_uuid(),
    tenant_id text not null default 'default',
    filename text not null,
    file_type text not null,
    file_size_bytes bigint not null default 0,
    storage_path text,
    page_count integer not null default 1,
    predicted_process text not null default 'unknown',
    process_confidence double precision not null default 0.0,
    process_signals jsonb not null default '[]'::jsonb,
    confirmed_process text,
    status text not null default 'uploaded'
        check (status in ('uploaded', 'preprocessed', 'ocr_completed', 'failed')),
    raw_ocr_text text not null default '',
    ocr_block_count integer not null default 0,
    ocr_engine text not null default 'easyocr',
    processing_ms integer,
    error_message text,
    metadata jsonb not null default '{}'::jsonb,
    created_at timestamptz not null default now(),
    updated_at timestamptz not null default now()
);

create index if not exists idx_m17_drawings_tenant_created
    on public.m17_drawings (tenant_id, created_at desc);

create index if not exists idx_m17_drawings_status
    on public.m17_drawings (status);

-- 2. Per-page vision prep metrics (300 DPI conversion, deskew angle, dimensions)
create table if not exists public.m17_drawing_pages (
    id uuid primary key default gen_random_uuid(),
    drawing_id uuid not null references public.m17_drawings(id) on delete cascade,
    page_number integer not null,
    dpi integer not null default 300,
    width_px integer not null,
    height_px integer not null,
    skew_angle_deg double precision not null default 0.0,
    is_vector_pdf boolean not null default false,
    preprocessed_image_path text,
    page_raw_text text not null default '',
    created_at timestamptz not null default now(),
    unique (drawing_id, page_number)
);

create index if not exists idx_m17_drawing_pages_drawing
    on public.m17_drawing_pages (drawing_id, page_number);

-- 3. Scanned OCR text blocks with exact drawing bounding boxes and classification
create table if not exists public.m17_ocr_blocks (
    id uuid primary key default gen_random_uuid(),
    drawing_id uuid not null references public.m17_drawings(id) on delete cascade,
    page_id uuid references public.m17_drawing_pages(id) on delete cascade,
    page_number integer not null default 1,
    text text not null,
    normalized_text text not null default '',
    confidence double precision not null default 0.0,
    bbox_x double precision not null,
    bbox_y double precision not null,
    bbox_w double precision not null,
    bbox_h double precision not null,
    polygon jsonb not null default '[]'::jsonb,
    source_type text not null default 'ocr'
        check (source_type in ('ocr', 'pdf_vector')),
    category text not null default 'general',
    parsed_metadata jsonb not null default '{}'::jsonb,
    created_at timestamptz not null default now()
);

create index if not exists idx_m17_ocr_blocks_drawing_page
    on public.m17_ocr_blocks (drawing_id, page_number);

create index if not exists idx_m17_ocr_blocks_page_id
    on public.m17_ocr_blocks (page_id);

create index if not exists idx_m17_ocr_blocks_category
    on public.m17_ocr_blocks (category);

-- 4. Core M17 DFM tables (ready for downstream Geometry Math & AI Redlining phase)
create table if not exists public.m17_dfm_rules (
    id uuid primary key default gen_random_uuid(),
    tenant_id text not null default 'default',
    process_type text not null,
    rule_code text not null,
    title text not null,
    severity text not null default 'warning'
        check (severity in ('critical', 'warning', 'review')),
    formula_description text not null default '',
    thresholds jsonb not null default '{}'::jsonb,
    is_active boolean not null default true,
    created_at timestamptz not null default now(),
    unique (tenant_id, rule_code)
);

create table if not exists public.m17_dfm_findings (
    id uuid primary key default gen_random_uuid(),
    drawing_id uuid not null references public.m17_drawings(id) on delete cascade,
    rule_id uuid references public.m17_dfm_rules(id) on delete set null,
    page_number integer not null default 1,
    rule_code text not null,
    severity text not null default 'warning'
        check (severity in ('critical', 'warning', 'review')),
    measured_value double precision,
    threshold_limit double precision,
    bbox jsonb not null default '{}'::jsonb,
    ai_advice text not null default '',
    status text not null default 'open',
    created_at timestamptz not null default now()
);

create index if not exists idx_m17_dfm_findings_drawing
    on public.m17_dfm_findings (drawing_id);

create index if not exists idx_m17_dfm_findings_rule
    on public.m17_dfm_findings (rule_id);

-- Automatic updated_at timestamp trigger (fixed search_path for security)
create or replace function public.set_m17_updated_at()
returns trigger
language plpgsql
security invoker
set search_path = ''
as $$
begin
    new.updated_at = now();
    return new;
end;
$$;

drop trigger if exists trg_m17_drawings_updated_at on public.m17_drawings;
create trigger trg_m17_drawings_updated_at
    before update on public.m17_drawings
    for each row
    execute function public.set_m17_updated_at();

-- Enable RLS on all exposed public tables
alter table public.m17_drawings enable row level security;
alter table public.m17_drawing_pages enable row level security;
alter table public.m17_ocr_blocks enable row level security;
alter table public.m17_dfm_rules enable row level security;
alter table public.m17_dfm_findings enable row level security;

-- Development / initial M17 access policies (tighten to auth.uid()/tenant claims when Auth is added,
-- or remove public write policies if using SUPABASE_SERVICE_ROLE_KEY exclusively on the backend)
create policy "m17_drawings_read"
    on public.m17_drawings for select
    to anon, authenticated
    using (length(tenant_id) > 0);

create policy "m17_drawings_insert"
    on public.m17_drawings for insert
    to anon, authenticated
    with check (length(tenant_id) > 0 and length(filename) > 0);

create policy "m17_drawings_update"
    on public.m17_drawings for update
    to anon, authenticated
    using (length(tenant_id) > 0)
    with check (length(tenant_id) > 0);

create policy "m17_drawing_pages_read"
    on public.m17_drawing_pages for select
    to anon, authenticated
    using (page_number > 0);

create policy "m17_drawing_pages_insert"
    on public.m17_drawing_pages for insert
    to anon, authenticated
    with check (page_number > 0);

create policy "m17_ocr_blocks_read"
    on public.m17_ocr_blocks for select
    to anon, authenticated
    using (page_number > 0);

create policy "m17_ocr_blocks_insert"
    on public.m17_ocr_blocks for insert
    to anon, authenticated
    with check (page_number > 0);

create policy "m17_dfm_rules_read"
    on public.m17_dfm_rules for select
    to anon, authenticated
    using (length(tenant_id) > 0);

create policy "m17_dfm_findings_read"
    on public.m17_dfm_findings for select
    to anon, authenticated
    using (page_number > 0);

-- Seed baseline M17 DFM rules from architecture spec
insert into public.m17_dfm_rules (tenant_id, process_type, rule_code, title, severity, formula_description, thresholds)
values
    ('default', 'cnc_machining', 'CNC-01', 'Internal Pocket Corner Radius', 'critical', 'Radius >= 1.5 mm (>= 1/3 depth)', '{"min_radius_mm": 1.5, "depth_ratio": 0.333}'::jsonb),
    ('default', 'cnc_machining', 'CNC-02', 'Blind Tap-Drill Clearance', 'critical', 'Drill depth >= thread + 1.5 * pitch', '{"pitch_multiplier": 1.5}'::jsonb),
    ('default', 'sheet_metal', 'SM-01', 'Hole-to-Part Edge Spacing', 'warning', 'Clearance >= 2.0 * sheet thickness', '{"thickness_multiplier": 2.0}'::jsonb),
    ('default', 'sheet_metal', 'SM-02', 'Hole-to-Bend Line Distance', 'critical', 'Clearance >= 2.5 * thickness + radius', '{"thickness_multiplier": 2.5, "include_bend_radius": true}'::jsonb),
    ('default', 'casting_forging', 'CF-01', 'Wall Draft Angle & Uniformity', 'warning', '>= 1 deg external / 2 deg internal draft', '{"min_external_deg": 1.0, "min_internal_deg": 2.0}'::jsonb)
on conflict (tenant_id, rule_code) do nothing;

-- Storage bucket for raw blueprints and preprocessed PNGs
insert into storage.buckets (id, name, public)
values ('m17-drawings', 'm17-drawings', false)
on conflict (id) do nothing;
