-- M17 Phase 4: Dedicated PostgreSQL Schema `ocr_blocks` with Mapped & Validated Tables
-- After running this in Supabase SQL Editor, also add `ocr_blocks` to:
-- Supabase Dashboard -> Project Settings -> Data API -> Exposed schemas

create schema if not exists ocr_blocks;

grant usage on schema ocr_blocks to anon, authenticated, service_role;

-- 1. Title Block Table (ocr_blocks.title_block)
create table if not exists ocr_blocks.title_block (
    id uuid primary key default gen_random_uuid(),
    drawing_id uuid not null references public.m17_drawings(id) on delete cascade,
    page_number integer not null default 1,
    project_name text,
    drawing_title text,
    part_number text,
    drawing_number text,
    revision_details text,
    scale text,
    date text,
    units text,
    material text,
    drawn_by text,
    checked_by text,
    approved_by text,
    company_consultant text,
    raw_text text not null default '',
    bbox jsonb not null default '{}'::jsonb,
    is_valid boolean not null default false,
    missing_fields jsonb not null default '[]'::jsonb,
    validation_notes jsonb not null default '[]'::jsonb,
    created_at timestamptz not null default now()
);

create index if not exists idx_ocr_blocks_title_drawing
    on ocr_blocks.title_block (drawing_id, page_number);

-- 2. Notes Block Table (ocr_blocks.notes_block)
create table if not exists ocr_blocks.notes_block (
    id uuid primary key default gen_random_uuid(),
    drawing_id uuid not null references public.m17_drawings(id) on delete cascade,
    page_number integer not null default 1,
    note_index integer not null default 1,
    note_text text not null,
    note_type text not null default 'general',
    standard_refs jsonb not null default '[]'::jsonb,
    bbox jsonb not null default '{}'::jsonb,
    is_valid boolean not null default true,
    validation_issues jsonb not null default '[]'::jsonb,
    created_at timestamptz not null default now()
);

create index if not exists idx_ocr_blocks_notes_drawing
    on ocr_blocks.notes_block (drawing_id, page_number);

-- 3. Dimension & Tolerance Block Table (ocr_blocks.dimension_block)
create table if not exists ocr_blocks.dimension_block (
    id uuid primary key default gen_random_uuid(),
    drawing_id uuid not null references public.m17_drawings(id) on delete cascade,
    page_number integer not null default 1,
    raw_text text not null,
    dimension_type text not null default 'linear',
    nominal_value double precision,
    unit text,
    upper_tol double precision,
    lower_tol double precision,
    thread_spec text,
    bbox jsonb not null default '{}'::jsonb,
    is_valid boolean not null default true,
    validation_issues jsonb not null default '[]'::jsonb,
    created_at timestamptz not null default now()
);

create index if not exists idx_ocr_blocks_dim_drawing
    on ocr_blocks.dimension_block (drawing_id, page_number);

-- 4. GD&T Block Table (ocr_blocks.gdt_block)
create table if not exists ocr_blocks.gdt_block (
    id uuid primary key default gen_random_uuid(),
    drawing_id uuid not null references public.m17_drawings(id) on delete cascade,
    page_number integer not null default 1,
    raw_text text not null,
    characteristic text not null default 'other',
    tolerance_value double precision,
    datum_refs jsonb not null default '[]'::jsonb,
    modifier text,
    bbox jsonb not null default '{}'::jsonb,
    is_valid boolean not null default true,
    validation_issues jsonb not null default '[]'::jsonb,
    created_at timestamptz not null default now()
);

create index if not exists idx_ocr_blocks_gdt_drawing
    on ocr_blocks.gdt_block (drawing_id, page_number);

-- 5. Material & Surface Finish Block Table (ocr_blocks.material_finish_block)
create table if not exists ocr_blocks.material_finish_block (
    id uuid primary key default gen_random_uuid(),
    drawing_id uuid not null references public.m17_drawings(id) on delete cascade,
    page_number integer not null default 1,
    raw_text text not null,
    material_spec text,
    surface_finish_ra double precision,
    coating_or_treatment text,
    bbox jsonb not null default '{}'::jsonb,
    is_valid boolean not null default true,
    validation_issues jsonb not null default '[]'::jsonb,
    created_at timestamptz not null default now()
);

create index if not exists idx_ocr_blocks_mat_drawing
    on ocr_blocks.material_finish_block (drawing_id, page_number);

-- Grants & RLS
grant select, insert, update on all tables in schema ocr_blocks to anon, authenticated, service_role;

alter table ocr_blocks.title_block enable row level security;
alter table ocr_blocks.notes_block enable row level security;
alter table ocr_blocks.dimension_block enable row level security;
alter table ocr_blocks.gdt_block enable row level security;
alter table ocr_blocks.material_finish_block enable row level security;

drop policy if exists "title_block_read" on ocr_blocks.title_block;
create policy "title_block_read" on ocr_blocks.title_block for select to anon, authenticated using (page_number > 0);
drop policy if exists "title_block_insert" on ocr_blocks.title_block;
create policy "title_block_insert" on ocr_blocks.title_block for insert to anon, authenticated with check (page_number > 0);

drop policy if exists "notes_block_read" on ocr_blocks.notes_block;
create policy "notes_block_read" on ocr_blocks.notes_block for select to anon, authenticated using (page_number > 0);
drop policy if exists "notes_block_insert" on ocr_blocks.notes_block;
create policy "notes_block_insert" on ocr_blocks.notes_block for insert to anon, authenticated with check (page_number > 0);

drop policy if exists "dimension_block_read" on ocr_blocks.dimension_block;
create policy "dimension_block_read" on ocr_blocks.dimension_block for select to anon, authenticated using (page_number > 0);
drop policy if exists "dimension_block_insert" on ocr_blocks.dimension_block;
create policy "dimension_block_insert" on ocr_blocks.dimension_block for insert to anon, authenticated with check (page_number > 0);

drop policy if exists "gdt_block_read" on ocr_blocks.gdt_block;
create policy "gdt_block_read" on ocr_blocks.gdt_block for select to anon, authenticated using (page_number > 0);
drop policy if exists "gdt_block_insert" on ocr_blocks.gdt_block;
create policy "gdt_block_insert" on ocr_blocks.gdt_block for insert to anon, authenticated with check (page_number > 0);

drop policy if exists "material_finish_block_read" on ocr_blocks.material_finish_block;
create policy "material_finish_block_read" on ocr_blocks.material_finish_block for select to anon, authenticated using (page_number > 0);
drop policy if exists "material_finish_block_insert" on ocr_blocks.material_finish_block;
create policy "material_finish_block_insert" on ocr_blocks.material_finish_block for insert to anon, authenticated with check (page_number > 0);
