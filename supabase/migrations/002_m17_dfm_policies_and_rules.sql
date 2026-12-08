-- M17 Phase 2: DFM Rules, Findings RLS Policies, Process Override Reason, and Expanded Baseline Rules

alter table public.m17_drawings
    add column if not exists process_override_reason text,
    add column if not exists last_dfm_run_at timestamptz,
    add column if not exists dfm_summary jsonb not null default '{}'::jsonb;

-- Allow backend publishable/anon key to persist and update DFM findings and custom rules
drop policy if exists "m17_dfm_findings_insert" on public.m17_dfm_findings;
create policy "m17_dfm_findings_insert"
    on public.m17_dfm_findings for insert
    to anon, authenticated
    with check (page_number > 0 and length(rule_code) > 0);

drop policy if exists "m17_dfm_findings_update" on public.m17_dfm_findings;
create policy "m17_dfm_findings_update"
    on public.m17_dfm_findings for update
    to anon, authenticated
    using (page_number > 0)
    with check (page_number > 0);

drop policy if exists "m17_dfm_findings_delete" on public.m17_dfm_findings;
create policy "m17_dfm_findings_delete"
    on public.m17_dfm_findings for delete
    to anon, authenticated
    using (page_number > 0);

drop policy if exists "m17_dfm_rules_insert" on public.m17_dfm_rules;
create policy "m17_dfm_rules_insert"
    on public.m17_dfm_rules for insert
    to anon, authenticated
    with check (length(tenant_id) > 0 and length(rule_code) > 0);

drop policy if exists "m17_dfm_rules_update" on public.m17_dfm_rules;
create policy "m17_dfm_rules_update"
    on public.m17_dfm_rules for update
    to anon, authenticated
    using (length(tenant_id) > 0)
    with check (length(tenant_id) > 0);

-- Additional baseline M17 rules matching Slide 4 & Slide 9
insert into public.m17_dfm_rules (tenant_id, process_type, rule_code, title, severity, formula_description, thresholds)
values
    ('default', 'cnc_machining', 'CNC-03', 'Deep Narrow Pocket Tool Reach', 'warning', 'Pocket depth / min width <= 4.0 (or radius >= 1/3 depth)', '{"max_aspect_ratio": 4.0, "depth_ratio": 0.333}'::jsonb),
    ('default', 'sheet_metal', 'SM-03', 'Corner Bend Relief Notches', 'review', 'Relief width >= sheet thickness & depth >= bend radius + thickness', '{"min_relief_thickness_multiplier": 1.0}'::jsonb),
    ('default', 'casting_forging', 'CF-02', 'Wall-Thickness Uniformity & Junctions', 'warning', 'Max wall ratio <= 2.0x nominal wall thickness', '{"max_wall_ratio": 2.0}'::jsonb)
on conflict (tenant_id, rule_code) do nothing;
