-- M17 Phase 3: Dedicated Mapped & Validated Block Tables in Supabase

-- 1. Title Block Table
create table if not exists public.m17_title_blocks (
    id uuid primary key default gen_random_uuid(),
    drawing_id uuid not null references public.m17_drawings(id) on delete cascade,
    page_number integer not null default 1,
    part_number text,
    drawing_number text,
    revision text,
    scale text,
    units text,
    material text,
    title text,
    drawn_by text,
    checked_by text,
    approved_by text,
    raw_text text not null default '',
    bbox jsonb not null default '{}'::jsonb,
    is_valid boolean not null default false,
    missing_fields jsonb not null default '[]'::jsonb,
    validation_notes jsonb not null default '[]'::jsonb,
    created_at timestamptz not null default now()
);

create index if not exists idx_m17_title_blocks_drawing
    on public.m17_title_blocks (drawing_id, page_number);

-- 2. Notes Block Table
create table if not exists public.m17_notes_blocks (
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

create index if not exists idx_m17_notes_blocks_drawing
    on public.m17_notes_blocks (drawing_id, page_number);

-- 3. Dimension & Tolerance Block Table
create table if not exists public.m17_dimension_blocks (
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

create index if not exists idx_m17_dimension_blocks_drawing
    on public.m17_dimension_blocks (drawing_id, page_number);

-- 4. GD&T Block Table
create table if not exists public.m17_gdt_blocks (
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

create index if not exists idx_m17_gdt_blocks_drawing
    on public.m17_gdt_blocks (drawing_id, page_number);

-- 5. Material & Surface Finish Block Table
create table if not exists public.m17_material_finish_blocks (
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

create index if not exists idx_m17_material_finish_blocks_drawing
    on public.m17_material_finish_blocks (drawing_id, page_number);

-- Enable RLS & Policies for all 5 mapped tables
alter table public.m17_title_blocks enable row level security;
alter table public.m17_notes_blocks enable row level security;
alter table public.m17_dimension_blocks enable row level security;
alter table public.m17_gdt_blocks enable row level security;
alter table public.m17_material_finish_blocks enable row level security;

create policy "m17_title_blocks_read" on public.m17_title_blocks for select to anon, authenticated using (page_number > 0);
create policy "m17_title_blocks_insert" on public.m17_title_blocks for insert to anon, authenticated with check (page_number > 0);

create policy "m17_notes_blocks_read" on public.m17_notes_blocks for select to anon, authenticated using (page_number > 0);
create policy "m17_notes_blocks_insert" on public.m17_notes_blocks for insert to anon, authenticated with check (page_number > 0);

create policy "m17_dimension_blocks_read" on public.m17_dimension_blocks for select to anon, authenticated using (page_number > 0);
create policy "m17_dimension_blocks_insert" on public.m17_dimension_blocks for insert to anon, authenticated with check (page_number > 0);

create policy "m17_gdt_blocks_read" on public.m17_gdt_blocks for select to anon, authenticated using (page_number > 0);
create policy "m17_gdt_blocks_insert" on public.m17_gdt_blocks for insert to anon, authenticated with check (page_number > 0);

create policy "m17_material_finish_blocks_read" on public.m17_material_finish_blocks for select to anon, authenticated using (page_number > 0);
create policy "m17_material_finish_blocks_insert" on public.m17_material_finish_blocks for insert to anon, authenticated with check (page_number > 0);
