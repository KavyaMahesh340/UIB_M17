from __future__ import annotations

import json
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from supabase import Client, create_client

from app.config import get_settings
from app.models.schemas import (
    DfmFindingOut,
    DfmRuleOut,
    DrawingPageOut,
    DrawingRecordOut,
    OcrBlockCreate,
    OcrBlockOut,
    ProcessPrediction,
    ProcessType,
)


_LOCAL_STORE_LOCK = threading.Lock()


class SupabaseService:
    """Handles persistence of M17 drawings, pages, and OCR blocks in Supabase."""

    def __init__(self) -> None:
        self.settings = get_settings()
        self._client: Client | None = None

    @property
    def client(self) -> Client | None:
        if not self.settings.is_supabase_configured:
            return None
        if self._client is None:
            self._client = create_client(
                self.settings.supabase_url,
                self.settings.supabase_key,
            )
        return self._client

    def _local_store_path(self) -> Path:
        return self.settings.upload_path / "local_fallback_store.json"

    def _read_local_store(self) -> dict[str, Any]:
        path = self._local_store_path()
        if not path.exists():
            return {"drawings": []}
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            return {"drawings": []}

    def _write_local_store(self, data: dict[str, Any]) -> None:
        path = self._local_store_path()
        path.write_text(json.dumps(data, indent=2, default=str), encoding="utf-8")

    def check_health(self) -> dict[str, Any]:
        if not self.settings.is_supabase_configured:
            return {
                "supabase_configured": False,
                "supabase_connected": False,
                "supabase_tables_ready": False,
                "supabase_message": "SUPABASE_URL / SUPABASE_KEY not configured in .env yet.",
            }

        try:
            assert self.client is not None
            self.client.table("m17_drawings").select("id").limit(1).execute()
            return {
                "supabase_configured": True,
                "supabase_connected": True,
                "supabase_tables_ready": True,
                "supabase_message": "Connected to Supabase and m17_drawings table is ready.",
            }
        except Exception as exc:
            msg = str(exc)
            tables_missing = "m17_drawings" in msg or "42P01" in msg or "PGRST205" in msg
            return {
                "supabase_configured": True,
                "supabase_connected": not tables_missing or "200" in msg,
                "supabase_tables_ready": False,
                "supabase_message": f"Supabase check failed: {msg}",
            }

    def _upload_file_to_storage(
        self, local_path: Path, remote_path: str, content_type: str
    ) -> str | None:
        if not self.settings.upload_to_supabase_storage or self.client is None:
            return None
        try:
            data = local_path.read_bytes()
            self.client.storage.from_(self.settings.supabase_storage_bucket).upload(
                path=remote_path,
                file=data,
                file_options={"content-type": content_type, "upsert": "true"},
            )
            return remote_path
        except Exception:
            return None

    def save_scan_result(
        self,
        *,
        drawing_id: str,
        tenant_id: str,
        filename: str,
        file_type: str,
        file_size_bytes: int,
        raw_file_path: Path,
        pages: list[DrawingPageOut],
        blocks: list[OcrBlockCreate],
        raw_ocr_text: str,
        prediction: ProcessPrediction,
        processing_ms: int,
        metadata: dict[str, Any] | None = None,
    ) -> tuple[bool, str, DrawingRecordOut, list[DrawingPageOut], list[OcrBlockOut]]:
        now_iso = datetime.now(timezone.utc).isoformat()
        storage_path = None

        drawing_payload = {
            "id": drawing_id,
            "tenant_id": tenant_id,
            "filename": filename,
            "file_type": file_type,
            "file_size_bytes": file_size_bytes,
            "storage_path": storage_path,
            "page_count": len(pages),
            "predicted_process": prediction.predicted_process,
            "process_confidence": prediction.confidence,
            "process_signals": prediction.signals,
            "confirmed_process": None,
            "status": "ocr_completed",
            "raw_ocr_text": raw_ocr_text,
            "ocr_block_count": len(blocks),
            "ocr_engine": self.settings.ocr_engine,
            "processing_ms": processing_ms,
            "metadata": metadata or {},
        }

        if self.client is not None:
            try:
                content_type = "application/pdf" if file_type == "pdf" else f"image/{file_type}"
                uploaded_remote = self._upload_file_to_storage(
                    raw_file_path, f"{tenant_id}/{drawing_id}/{filename}", content_type
                )
                if uploaded_remote:
                    drawing_payload["storage_path"] = uploaded_remote

                drawing_res = (
                    self.client.table("m17_drawings")
                    .insert(drawing_payload)
                    .execute()
                )
                saved_drawing_row = drawing_res.data[0]

                page_rows_payload = []
                for p in pages:
                    if p.preprocessed_image_path and self.settings.upload_to_supabase_storage:
                        self._upload_file_to_storage(
                            Path(p.preprocessed_image_path),
                            f"{tenant_id}/{drawing_id}/page_{p.page_number}.png",
                            "image/png",
                        )
                    page_rows_payload.append(
                        {
                            "drawing_id": drawing_id,
                            "page_number": p.page_number,
                            "dpi": p.dpi,
                            "width_px": p.width_px,
                            "height_px": p.height_px,
                            "skew_angle_deg": p.skew_angle_deg,
                            "is_vector_pdf": p.is_vector_pdf,
                            "preprocessed_image_path": p.preprocessed_image_path,
                            "page_raw_text": p.page_raw_text,
                        }
                    )

                pages_res = (
                    self.client.table("m17_drawing_pages")
                    .insert(page_rows_payload)
                    .execute()
                )
                saved_pages = [
                    DrawingPageOut(
                        **row,
                        preprocessed_image_url=f"/uploads/{drawing_id}/page_{row['page_number']}.png",
                    )
                    for row in pages_res.data
                ]
                page_id_by_num = {p.page_number: p.id for p in saved_pages}

                saved_blocks: list[OcrBlockOut] = []
                if blocks:
                    block_payloads = [
                        {
                            "drawing_id": drawing_id,
                            "page_id": page_id_by_num.get(b.page_number),
                            "page_number": b.page_number,
                            "text": b.text,
                            "normalized_text": b.normalized_text,
                            "confidence": b.confidence,
                            "bbox_x": b.bbox_x,
                            "bbox_y": b.bbox_y,
                            "bbox_w": b.bbox_w,
                            "bbox_h": b.bbox_h,
                            "polygon": b.polygon,
                            "source_type": b.source_type,
                            "category": b.category,
                            "parsed_metadata": b.parsed_metadata,
                        }
                        for b in blocks
                    ]
                    # Insert in batches of 200 rows
                    for idx in range(0, len(block_payloads), 200):
                        chunk = block_payloads[idx : idx + 200]
                        blk_res = self.client.table("m17_ocr_blocks").insert(chunk).execute()
                        saved_blocks.extend(OcrBlockOut(**row) for row in blk_res.data)

                return (
                    True,
                    "Saved drawing, pages, and OCR blocks to Supabase.",
                    DrawingRecordOut(**saved_drawing_row),
                    saved_pages,
                    saved_blocks,
                )
            except Exception as exc:
                note = (
                    f"Supabase insert failed ({exc}). "
                    "Saved to local fallback store instead; run supabase/migrations/001_m17_ocr_schema.sql and verify .env."
                )
        else:
            note = (
                "Supabase credentials not configured in .env. "
                "Saved to local fallback store; add SUPABASE_URL and SUPABASE_KEY to persist in Supabase."
            )

        # Local fallback persistence when Supabase isn't configured/reachable yet
        drawing_out = DrawingRecordOut(
            **drawing_payload,
            created_at=datetime.fromisoformat(now_iso),
            updated_at=datetime.fromisoformat(now_iso),
        )
        pages_out = [
            DrawingPageOut(
                **p.model_dump(exclude={"id", "drawing_id", "created_at"}),
                id=f"{drawing_id}-p{p.page_number}",
                drawing_id=drawing_id,
                created_at=datetime.fromisoformat(now_iso),
            )
            for p in pages
        ]
        blocks_out = [
            OcrBlockOut(
                **b.model_dump(),
                id=f"{drawing_id}-b{i + 1}",
                drawing_id=drawing_id,
                page_id=f"{drawing_id}-p{b.page_number}",
                created_at=datetime.fromisoformat(now_iso),
            )
            for i, b in enumerate(blocks)
        ]

        with _LOCAL_STORE_LOCK:
            store = self._read_local_store()
            store["drawings"].insert(
                0,
                {
                    "drawing": drawing_out.model_dump(mode="json"),
                    "pages": [p.model_dump(mode="json") for p in pages_out],
                    "blocks": [b.model_dump(mode="json") for b in blocks_out],
                },
            )
            store["drawings"] = store["drawings"][:50]
            self._write_local_store(store)

        return False, note, drawing_out, pages_out, blocks_out

    def list_drawings(self, tenant_id: str | None = None, limit: int = 25) -> tuple[bool, list[DrawingRecordOut]]:
        if self.client is not None:
            try:
                query = self.client.table("m17_drawings").select("*").order("created_at", desc=True).limit(limit)
                if tenant_id:
                    query = query.eq("tenant_id", tenant_id)
                res = query.execute()
                return True, [DrawingRecordOut(**row) for row in res.data]
            except Exception:
                pass

        store = self._read_local_store()
        rows = [DrawingRecordOut(**item["drawing"]) for item in store.get("drawings", [])]
        if tenant_id:
            rows = [r for r in rows if r.tenant_id == tenant_id]
        return False, rows[:limit]

    def get_drawing(
        self, drawing_id: str
    ) -> tuple[bool, DrawingRecordOut, list[DrawingPageOut], list[OcrBlockOut]] | None:
        if self.client is not None:
            try:
                d_res = self.client.table("m17_drawings").select("*").eq("id", drawing_id).limit(1).execute()
                if d_res.data:
                    p_res = (
                        self.client.table("m17_drawing_pages")
                        .select("*")
                        .eq("drawing_id", drawing_id)
                        .order("page_number")
                        .execute()
                    )
                    b_res = (
                        self.client.table("m17_ocr_blocks")
                        .select("*")
                        .eq("drawing_id", drawing_id)
                        .order("page_number")
                        .execute()
                    )
                    pages = [
                        DrawingPageOut(
                            **row,
                            preprocessed_image_url=f"/uploads/{drawing_id}/page_{row['page_number']}.png",
                        )
                        for row in p_res.data
                    ]
                    return (
                        True,
                        DrawingRecordOut(**d_res.data[0]),
                        pages,
                        [OcrBlockOut(**row) for row in b_res.data],
                    )
            except Exception:
                pass

        store = self._read_local_store()
        for item in store.get("drawings", []):
            if item["drawing"]["id"] == drawing_id:
                return (
                    False,
                    DrawingRecordOut(**item["drawing"]),
                    [DrawingPageOut(**p) for p in item.get("pages", [])],
                    [OcrBlockOut(**b) for b in item.get("blocks", [])],
                )
        return None

    def confirm_process(
        self,
        drawing_id: str,
        confirmed_process: ProcessType,
        override_reason: str | None = None,
    ) -> tuple[bool, DrawingRecordOut] | None:
        update_payload: dict[str, Any] = {"confirmed_process": confirmed_process}
        if override_reason is not None:
            update_payload["process_override_reason"] = override_reason

        if self.client is not None:
            try:
                res = (
                    self.client.table("m17_drawings")
                    .update(update_payload)
                    .eq("id", drawing_id)
                    .execute()
                )
                if res.data:
                    return True, DrawingRecordOut(**res.data[0])
            except Exception:
                pass

        with _LOCAL_STORE_LOCK:
            store = self._read_local_store()
            for item in store.get("drawings", []):
                if item["drawing"]["id"] == drawing_id:
                    item["drawing"]["confirmed_process"] = confirmed_process
                    if override_reason is not None:
                        item["drawing"]["process_override_reason"] = override_reason
                    item["drawing"]["updated_at"] = datetime.now(timezone.utc).isoformat()
                    self._write_local_store(store)
                    return False, DrawingRecordOut(**item["drawing"])
        return None

    def verify_drawing_in_supabase(self, drawing_id: str) -> dict[str, Any]:
        """Re-query Supabase tables directly to verify persisted row counts and timestamps."""
        if self.client is None:
            return {
                "verified": False,
                "supabase_url": "",
                "drawing_id": drawing_id,
                "table_counts": {},
                "drawing_status": None,
                "created_at": None,
                "message": "Supabase client is not configured in .env.",
            }
        try:
            d_res = (
                self.client.table("m17_drawings")
                .select("id, status, created_at")
                .eq("id", drawing_id)
                .limit(1)
                .execute()
            )
            if not d_res.data:
                return {
                    "verified": False,
                    "supabase_url": self.settings.supabase_url,
                    "drawing_id": drawing_id,
                    "table_counts": {"m17_drawings": 0, "m17_drawing_pages": 0, "m17_ocr_blocks": 0},
                    "drawing_status": None,
                    "created_at": None,
                    "message": f"Drawing {drawing_id} was not found in Supabase.",
                }
            p_res = (
                self.client.table("m17_drawing_pages")
                .select("id", count="exact")
                .eq("drawing_id", drawing_id)
                .execute()
            )
            b_res = (
                self.client.table("m17_ocr_blocks")
                .select("id", count="exact")
                .eq("drawing_id", drawing_id)
                .execute()
            )
            f_res = (
                self.client.table("m17_dfm_findings")
                .select("id", count="exact")
                .eq("drawing_id", drawing_id)
                .execute()
            )
            page_count = p_res.count if p_res.count is not None else len(p_res.data)
            block_count = b_res.count if b_res.count is not None else len(b_res.data)
            finding_count = f_res.count if f_res.count is not None else len(f_res.data)
            row = d_res.data[0]
            return {
                "verified": True,
                "supabase_url": self.settings.supabase_url,
                "drawing_id": drawing_id,
                "table_counts": {
                    "m17_drawings": len(d_res.data),
                    "m17_drawing_pages": page_count,
                    "m17_ocr_blocks": block_count,
                    "m17_dfm_findings": finding_count,
                },
                "drawing_status": row.get("status"),
                "created_at": row.get("created_at"),
                "message": (
                    f"Live query confirmed 1 drawing, {page_count} page(s), "
                    f"{block_count} OCR block(s), and {finding_count} DFM finding(s) in Supabase."
                ),
            }
        except Exception as exc:
            return {
                "verified": False,
                "supabase_url": self.settings.supabase_url,
                "drawing_id": drawing_id,
                "table_counts": {},
                "drawing_status": None,
                "created_at": None,
                "message": f"Verification query failed: {exc}",
            }

    def list_dfm_rules(self, tenant_id: str = "default") -> tuple[bool, list[DfmRuleOut]]:
        if self.client is not None:
            try:
                res = (
                    self.client.table("m17_dfm_rules")
                    .select("*")
                    .in_("tenant_id", ["default", tenant_id])
                    .execute()
                )
                # Ensure tenant overrides come after 'default' so tenant active/inactive overrides win
                rows = sorted(res.data, key=lambda r: 0 if r.get("tenant_id") == "default" else 1)
                merged: dict[str, DfmRuleOut] = {}
                for row in rows:
                    r = DfmRuleOut(**row)
                    merged[r.rule_code] = r
                return True, list(merged.values())
            except Exception:
                pass

        # Local fallback: return tenant+default rules from store
        with _LOCAL_STORE_LOCK:
            store = self._read_local_store()
            rows = store.get("dfm_rules", [])
        merged: dict[str, DfmRuleOut] = {}
        for row in sorted(rows, key=lambda r: 0 if r.get("tenant_id") == "default" else 1):
            if row.get("tenant_id") in ("default", tenant_id):
                merged[row["rule_code"]] = DfmRuleOut(**row)
        return False, list(merged.values())

    def create_dfm_rule(self, payload: dict[str, Any]) -> tuple[bool, str, DfmRuleOut]:
        """Create or upsert a client DFM rule in Supabase (m17_dfm_rules)."""
        now_iso = datetime.now(timezone.utc).isoformat()
        rule_code = str(payload["rule_code"]).strip().upper()
        tenant_id = str(payload.get("tenant_id") or "default").strip() or "default"
        record: dict[str, Any] = {
            "tenant_id": tenant_id,
            "process_type": payload["process_type"],
            "rule_code": rule_code,
            "title": str(payload["title"]).strip(),
            "severity": payload.get("severity", "warning"),
            "formula_description": str(payload.get("formula_description") or "").strip(),
            "thresholds": payload.get("thresholds") or {},
            "is_active": bool(payload.get("is_active", True)),
        }

        if self.client is not None:
            try:
                res = (
                    self.client.table("m17_dfm_rules")
                    .upsert(record, on_conflict="tenant_id,rule_code")
                    .execute()
                )
                if res.data:
                    return True, "Rule saved to Supabase (m17_dfm_rules).", DfmRuleOut(**res.data[0])
            except Exception as exc:
                # Fall through to local store
                local_note = f"Supabase rule save failed ({exc}); saved locally."
        else:
            local_note = "Supabase not configured; rule saved locally."

        with _LOCAL_STORE_LOCK:
            store = self._read_local_store()
            rules = store.setdefault("dfm_rules", [])
            existing = next((r for r in rules if r.get("tenant_id") == tenant_id and r.get("rule_code") == rule_code), None)
            if existing:
                existing.update(record)
                existing["updated_at"] = now_iso
                out = DfmRuleOut(**existing)
            else:
                record_out = {**record, "id": f"local-rule-{rule_code}-{tenant_id}", "created_at": now_iso}
                rules.append(record_out)
                out = DfmRuleOut(**record_out)
            self._write_local_store(store)
        return False, local_note, out

    def update_dfm_rule(self, rule_id: str, patch: dict[str, Any]) -> tuple[bool, str, DfmRuleOut] | None:
        """Update an existing DFM rule by id (Supabase) or local fallback."""
        if not patch:
            return None

        if self.client is not None:
            try:
                res = (
                    self.client.table("m17_dfm_rules")
                    .update(patch)
                    .eq("id", rule_id)
                    .execute()
                )
                if res.data:
                    return True, "Rule updated in Supabase.", DfmRuleOut(**res.data[0])
            except Exception:
                pass

        with _LOCAL_STORE_LOCK:
            store = self._read_local_store()
            for r in store.get("dfm_rules", []):
                if r.get("id") == rule_id:
                    r.update(patch)
                    r["updated_at"] = datetime.now(timezone.utc).isoformat()
                    self._write_local_store(store)
                    return False, "Rule updated in local fallback store.", DfmRuleOut(**r)
        return None

    def delete_dfm_rule(self, rule_id: str) -> tuple[bool, str]:
        """Delete a DFM rule by id."""
        if self.client is not None:
            try:
                res = self.client.table("m17_dfm_rules").delete().eq("id", rule_id).execute()
                if res.data:
                    return True, "Rule deleted from Supabase."
                # If not found in supabase, try local below
            except Exception:
                pass

        with _LOCAL_STORE_LOCK:
            store = self._read_local_store()
            rules = store.get("dfm_rules", [])
            new_rules = [r for r in rules if r.get("id") != rule_id]
            if len(new_rules) != len(rules):
                store["dfm_rules"] = new_rules
                self._write_local_store(store)
                return False, "Rule deleted from local fallback store."
        return False, "Rule not found."

    def save_dfm_findings(
        self,
        *,
        drawing_id: str,
        active_process: ProcessType,
        findings: list[DfmFindingOut],
        dfm_summary: dict[str, Any],
        override_reason: str | None = None,
    ) -> tuple[bool, str, list[DfmFindingOut]]:
        now_iso = datetime.now(timezone.utc).isoformat()
        if self.client is not None:
            try:
                # Replace prior findings for a clean re-run on this drawing
                self.client.table("m17_dfm_findings").delete().eq("drawing_id", drawing_id).execute()

                saved_findings: list[DfmFindingOut] = []
                if findings:
                    payload = [
                        {
                            "drawing_id": drawing_id,
                            "rule_id": f.rule_id,
                            "page_number": f.page_number,
                            "rule_code": f.rule_code,
                            "severity": f.severity,
                            "measured_value": f.measured_value,
                            "threshold_limit": f.threshold_limit,
                            "bbox": f.bbox,
                            "ai_advice": f.ai_advice,
                            "status": f.status,
                        }
                        for f in findings
                    ]
                    res = self.client.table("m17_dfm_findings").insert(payload).execute()
                    title_by_code = {f.rule_code: f.title for f in findings if f.title}
                    unit_by_code = {f.rule_code: f.unit for f in findings if f.unit}
                    for row in res.data:
                        saved_findings.append(
                            DfmFindingOut(
                                **row,
                                title=title_by_code.get(row["rule_code"]),
                                unit=unit_by_code.get(row["rule_code"]),
                            )
                        )

                update_data: dict[str, Any] = {
                    "confirmed_process": active_process,
                    "last_dfm_run_at": now_iso,
                    "dfm_summary": dfm_summary,
                }
                if override_reason is not None:
                    update_data["process_override_reason"] = override_reason
                self.client.table("m17_drawings").update(update_data).eq("id", drawing_id).execute()

                return (
                    True,
                    f"Saved {len(saved_findings)} M17 DFM finding(s) to Supabase (m17_dfm_findings).",
                    saved_findings,
                )
            except Exception as exc:
                note = f"Supabase DFM save failed ({exc}); stored in local fallback."
        else:
            note = "Supabase not configured; DFM findings saved in local fallback."

        with _LOCAL_STORE_LOCK:
            store = self._read_local_store()
            fallback_findings = [
                DfmFindingOut(
                    **f.model_dump(exclude={"id", "created_at"}),
                    id=f"{drawing_id}-f{i + 1}",
                    created_at=datetime.fromisoformat(now_iso),
                )
                for i, f in enumerate(findings)
            ]
            for item in store.get("drawings", []):
                if item["drawing"]["id"] == drawing_id:
                    item["drawing"]["confirmed_process"] = active_process
                    item["drawing"]["last_dfm_run_at"] = now_iso
                    item["drawing"]["dfm_summary"] = dfm_summary
                    item["findings"] = [f.model_dump(mode="json") for f in fallback_findings]
                    self._write_local_store(store)
                    break
            return False, note, fallback_findings

    def get_dfm_findings(self, drawing_id: str) -> tuple[bool, list[DfmFindingOut]]:
        if self.client is not None:
            try:
                res = (
                    self.client.table("m17_dfm_findings")
                    .select("*")
                    .eq("drawing_id", drawing_id)
                    .order("created_at")
                    .execute()
                )
                return True, [DfmFindingOut(**row) for row in res.data]
            except Exception:
                pass

        store = self._read_local_store()
        for item in store.get("drawings", []):
            if item["drawing"]["id"] == drawing_id:
                return False, [DfmFindingOut(**f) for f in item.get("findings", [])]
        return False, []

    def update_finding_status(
        self, finding_id: str, status: str
    ) -> tuple[bool, DfmFindingOut] | None:
        if self.client is not None:
            try:
                res = (
                    self.client.table("m17_dfm_findings")
                    .update({"status": status})
                    .eq("id", finding_id)
                    .execute()
                )
                if res.data:
                    return True, DfmFindingOut(**res.data[0])
            except Exception:
                pass

        with _LOCAL_STORE_LOCK:
            store = self._read_local_store()
            for item in store.get("drawings", []):
                for f in item.get("findings", []):
                    if f.get("id") == finding_id:
                        f["status"] = status
                        self._write_local_store(store)
                        return False, DfmFindingOut(**f)
        return None

    def save_mapped_blocks(
        self, drawing_id: str, mapped_blocks: dict[str, list[dict[str, Any]]]
    ) -> dict[str, int]:
        """Persist validated block rows into the dedicated `ocr_blocks` schema tables."""
        written: dict[str, int] = {}
        if self.client is not None:
            for table_name, rows in mapped_blocks.items():
                key = f"ocr_blocks.{table_name}"
                if not rows:
                    written[key] = 0
                    continue
                try:
                    res = self.client.schema("ocr_blocks").table(table_name).insert(rows).execute()
                    written[key] = len(res.data)
                except Exception:
                    written[key] = 0

        with _LOCAL_STORE_LOCK:
            store = self._read_local_store()
            for item in store.get("drawings", []):
                if item["drawing"]["id"] == drawing_id:
                    item["mapped_blocks"] = mapped_blocks
                    self._write_local_store(store)
                    break
        return written

    def get_mapped_blocks(self, drawing_id: str) -> dict[str, list[dict[str, Any]]]:
        """Fetch mapped & validated rows from the 5 tables in `ocr_blocks` schema."""
        tables = (
            "title_block",
            "notes_block",
            "dimension_block",
            "gdt_block",
            "material_finish_block",
        )
        result: dict[str, list[dict[str, Any]]] = {t: [] for t in tables}
        if self.client is not None:
            loaded_any = False
            for t in tables:
                try:
                    res = self.client.schema("ocr_blocks").table(t).select("*").eq("drawing_id", drawing_id).execute()
                    result[t] = res.data or []
                    loaded_any = True
                except Exception:
                    pass
            if loaded_any:
                return result

        store = self._read_local_store()
        for item in store.get("drawings", []):
            if item["drawing"]["id"] == drawing_id:
                return item.get("mapped_blocks", result)
        return result
