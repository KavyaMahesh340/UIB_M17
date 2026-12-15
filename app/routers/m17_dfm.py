from __future__ import annotations

from collections import Counter
from typing import Literal
from urllib.parse import quote

from fastapi import APIRouter, HTTPException, Query
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import Response

from app.models.schemas import (
    CreateDfmRuleRequest,
    DfmFindingOut,
    DfmRuleOut,
    RunDfmRequest,
    RunDfmResponse,
    UpdateDfmRuleRequest,
    UpdateFindingStatusRequest,
)
from app.services.dfm_agents import execute_dfm_domain_agent
from app.services.report_export import generate_dfm_csv, generate_dfm_pdf
from app.services.supabase_client import SupabaseService


router = APIRouter(prefix="/api/m17", tags=["M17 Manufacturing Domain Agents"])


@router.get("/rules", response_model=dict)
async def list_dfm_rules(tenant_id: str = Query(default="default")) -> dict:
    """List active M17 DFM rules from Supabase (m17_dfm_rules)."""
    service = SupabaseService()
    from_supabase, rules = await run_in_threadpool(service.list_dfm_rules, tenant_id)
    return {
        "from_supabase": from_supabase,
        "count": len(rules),
        "rules": [r.model_dump(mode="json") for r in rules],
    }


@router.post("/rules", response_model=dict)
async def create_dfm_rule(body: CreateDfmRuleRequest) -> dict:
    """
    Create (or upsert) a client DFM rule in Supabase (m17_dfm_rules).
    The rule is picked up automatically on the next 'Run DFM Agent' because
    the agent loads rules from Supabase per drawing/tenant.
    """
    service = SupabaseService()
    from_supabase, note, rule = await run_in_threadpool(service.create_dfm_rule, body.model_dump(mode="json"))
    return {
        "saved_to_supabase": from_supabase,
        "message": note,
        "rule": rule.model_dump(mode="json"),
    }


@router.patch("/rules/{rule_id}", response_model=dict)
async def patch_dfm_rule(rule_id: str, body: UpdateDfmRuleRequest) -> dict:
    """Update an existing DFM rule (title/severity/thresholds/is_active)."""
    patch = {k: v for k, v in body.model_dump(mode="json").items() if v is not None}
    if not patch:
        raise HTTPException(status_code=400, detail="No fields to update.")
    service = SupabaseService()
    res = await run_in_threadpool(service.update_dfm_rule, rule_id, patch)
    if res is None:
        raise HTTPException(status_code=404, detail=f"Rule '{rule_id}' not found.")
    from_supabase, note, rule = res
    return {"saved_to_supabase": from_supabase, "message": note, "rule": rule.model_dump(mode="json")}


@router.delete("/rules/{rule_id}", response_model=dict)
async def delete_dfm_rule(rule_id: str) -> dict:
    """Delete a DFM rule by id."""
    service = SupabaseService()
    from_supabase, note = await run_in_threadpool(service.delete_dfm_rule, rule_id)
    if note == "Rule not found.":
        raise HTTPException(status_code=404, detail=note)
    return {"deleted": True, "from_supabase": from_supabase, "message": note}


@router.post("/drawings/{drawing_id}/run-dfm", response_model=RunDfmResponse)
async def run_dfm_agent(
    drawing_id: str,
    body: RunDfmRequest | None = None,
) -> RunDfmResponse:
    """
    Execute the M17 Manufacturing Domain Agent (CNC, Sheet Metal, or Casting/Forging),
    compute deterministic 2D Shapely geometry & rule checks, and save findings in Supabase.
    """
    service = SupabaseService()
    loaded = await run_in_threadpool(service.get_drawing, drawing_id)
    if loaded is None:
        raise HTTPException(status_code=404, detail=f"Drawing '{drawing_id}' not found.")

    _, drawing, pages, blocks = loaded
    active_process = (
        (body.process_type if body else None)
        or drawing.confirmed_process
        or drawing.predicted_process
    )
    if active_process == "unknown":
        raise HTTPException(
            status_code=400,
            detail="Manufacturing process is 'unknown'. Please select CNC Machining, Sheet Metal, or Casting / Forging.",
        )

    _, db_rules = await run_in_threadpool(service.list_dfm_rules, drawing.tenant_id)

    agent_name, geo_summaries, evaluations, findings = await run_in_threadpool(
        execute_dfm_domain_agent,
        drawing_id=drawing_id,
        process_type=active_process,
        pages=pages,
        ocr_blocks=blocks,
        db_rules=db_rules,
    )

    severity_counts = dict(Counter(f.severity for f in findings))
    sm_inspection = (
        geo_summaries[0].pop("sheet_metal_inspection", None)
        if active_process == "sheet_metal" and geo_summaries
        else None
    )
    dfm_summary = {
        "agent_name": agent_name,
        "active_process": active_process,
        "severity_counts": severity_counts,
        "evaluations": [e.model_dump() for e in evaluations],
        "geometry_summary": geo_summaries,
        "sheet_metal_inspection": sm_inspection,
    }

    saved_to_supabase, note, saved_findings = await run_in_threadpool(
        service.save_dfm_findings,
        drawing_id=drawing_id,
        active_process=active_process,
        findings=findings,
        dfm_summary=dfm_summary,
        override_reason=body.override_reason if body else None,
    )

    return RunDfmResponse(
        saved_to_supabase=saved_to_supabase,
        persistence_note=note,
        drawing_id=drawing_id,
        active_process=active_process,
        agent_name=agent_name,
        geometry_summary=geo_summaries,
        evaluations=evaluations,
        findings=saved_findings,
        severity_counts=severity_counts,
        sheet_metal_inspection=sm_inspection,
    )


@router.get("/drawings/{drawing_id}/findings", response_model=dict)
async def get_drawing_findings(drawing_id: str) -> dict:
    """Fetch persisted M17 DFM findings for a drawing from Supabase."""
    service = SupabaseService()
    from_supabase, findings = await run_in_threadpool(service.get_dfm_findings, drawing_id)
    return {
        "from_supabase": from_supabase,
        "drawing_id": drawing_id,
        "count": len(findings),
        "severity_counts": dict(Counter(f.severity for f in findings)),
        "findings": [f.model_dump(mode="json") for f in findings],
    }


@router.patch("/findings/{finding_id}", response_model=DfmFindingOut)
async def update_finding_status(
    finding_id: str,
    body: UpdateFindingStatusRequest,
) -> DfmFindingOut:
    """Mark a DFM finding as open, resolved, or ignored in Supabase."""
    service = SupabaseService()
    res = await run_in_threadpool(service.update_finding_status, finding_id, body.status)
    if res is None:
        raise HTTPException(status_code=404, detail=f"Finding '{finding_id}' not found.")
    _, updated = res
    return updated


@router.get("/drawings/{drawing_id}/report")
async def download_dfm_report(
    drawing_id: str,
    format: Literal["pdf", "csv"] = Query(default="pdf"),
) -> Response:
    """Download an annotated M17 DFM Redline PDF or Excel-compatible CSV report."""
    service = SupabaseService()
    loaded = await run_in_threadpool(service.get_drawing, drawing_id)
    if loaded is None:
        raise HTTPException(status_code=404, detail=f"Drawing '{drawing_id}' not found.")
    _, drawing, pages, _ = loaded
    _, findings = await run_in_threadpool(service.get_dfm_findings, drawing_id)

    stem = drawing.filename.rsplit(".", 1)[0]
    ascii_stem = "".join(ch if 32 <= ord(ch) < 127 and ch not in '"\\/' else "_" for ch in stem).strip("_") or "drawing"
    if format == "csv":
        content = await run_in_threadpool(generate_dfm_csv, drawing, findings)
        utf8_name = quote(f"{stem}_m17_dfm_report.csv")
        return Response(
            content=content,
            media_type="text/csv",
            headers={
                "Content-Disposition": f'attachment; filename="{ascii_stem}_m17_dfm_report.csv"; filename*=UTF-8\'\'{utf8_name}'
            },
        )

    pdf_bytes = await run_in_threadpool(generate_dfm_pdf, drawing, pages, findings)
    utf8_name = quote(f"{stem}_m17_dfm_report.pdf")
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="{ascii_stem}_m17_dfm_report.pdf"; filename*=UTF-8\'\'{utf8_name}'
        },
    )


@router.post("/model/retrain", response_model=dict)
async def retrain_process_classifier() -> dict:
    """
    Retrain the M17 process classification model using the built-in corpus
    plus any reviewer-confirmed drawings stored in Supabase.
    """
    from scripts.train_process_classifier import train_and_save
    from app.services.ocr_classifier import reload_trained_pipeline

    service = SupabaseService()
    _, drawings = await run_in_threadpool(service.list_drawings, None, 100)
    extra = [
        (d.raw_ocr_text, d.confirmed_process)
        for d in drawings
        if d.confirmed_process in ("cnc_machining", "sheet_metal", "casting_forging")
        and d.raw_ocr_text.strip()
    ]
    metrics = await run_in_threadpool(train_and_save, extra)
    await run_in_threadpool(reload_trained_pipeline)
    return {"retrained": True, "supabase_feedback_samples": len(extra), **metrics}
