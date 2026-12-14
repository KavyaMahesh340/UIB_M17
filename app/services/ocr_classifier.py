from __future__ import annotations

from pathlib import Path
import re
import threading
from typing import Any

import joblib

from app.models.schemas import BlockCategory, ProcessPrediction, ProcessType


_MODEL_LOCK = threading.Lock()
_MODEL_PIPELINE: Any = None
_MODEL_PATH = Path(__file__).resolve().parent.parent / "ml" / "process_classifier.joblib"

_THREAD_RE = re.compile(
    r"\b(M\d+(?:\.\d+)?(?:\s*[xX×]\s*\d+(?:\.\d+)?)?|UNC|UNF|BSP|NPT|TAP|THRU|DEPTH\s*\d+|DEEP)\b",
    re.IGNORECASE,
)
_TOLERANCE_RE = re.compile(
    r"(?:±\s*\d+(?:[.,]\d+)?|\+\s*/\s*-\s*\d+(?:[.,]\d+)?|\+\d+(?:[.,]\d+)?\s*/\s*-\d+(?:[.,]\d+)?|\bTOLERANCES?\s*:|\bISO\s*2768(?:-[A-Za-z]+)?\b|\b1SO\s*2768\b|\bH[5-9]\b|\bg[5-8]\b)",
    re.IGNORECASE,
)
_GDT_RE = re.compile(
    r"\b(DATUM\s*[A-Z]|MMC|LMC|RFS|PERPENDICULARITY|CONCENTRICITY|FLATNESS|RUNOUT|PROFILE|TRUE\s+POSITION)\b",
    re.IGNORECASE,
)
_SURFACE_FINISH_RE = re.compile(
    r"\b(Ra\s*\d+(?:[.,]\d+)?|Rz\s*\d+(?:[.,]\d+)?|MILLED|TURNED|GROUND|HONED|ANODIZE[D]?|PASSIVAT(?:E|ION)|ZINC\s*PLAT(?:E|ED|ING)|POWDER\s*COAT|GALVANIZ(?:E|ED)|CHROMATE|BLACK\s*OXIDE)\b",
    re.IGNORECASE,
)
_MATERIAL_RE = re.compile(
    r"\b(ALUMINIUM|ALUMINUM|AL\s*6061|AL\s*7075|6061-T6|7075-T6|SS\s*304|SS\s*316|AISI\s*\d+|ASTM\s*[A-Z]?\d+|IS\s*\d+|MS\s*PLATE|CRCA|GI\s*SHEET|A356|ADC12|LM6|EN8|EN19|EN24|DELRIN|BRASS|COPPER|MATERIAL\s*:?)\b",
    re.IGNORECASE,
)
_TITLE_BLOCK_RE = re.compile(
    r"\b(DWG\s*NO|DRAWING\s*NO|PART\s*NO|PART\s*\d+|REV(?:ISION)?|SCALE|UNITS|PROCESS\s*:|THIRD\s*ANGLE|FIRST\s*ANGLE|SHEET\s*\d+\s*OF\s*\d+|DRAWN\s*BY|CHECKED\s*BY|APPROVED\s*BY|GENERAL\s*TOLERANCE)\b",
    re.IGNORECASE,
)
_DIMENSION_RE = re.compile(
    r"(?:[ØR]\s*\d+(?:[.,]\d+)?|\bDIA\s*\d+(?:[.,]\d+)?|\b\d+(?:[.,]\d+)?\s*(?:MM|CM|IN)\b|\b\d+(?:[.,]\d+)?\s*[°DEG]|\b\d+\s*[xX×]\s*(?:R\d+|45))",
    re.IGNORECASE,
)
_NOTE_RE = re.compile(
    r"(?:^\s*\d+\.\s+[A-Z]|\b(?:NOTE[S]?|ALL\s+DIMENSIONS|UNLESS\s+OTHERWISE\s+SPECIFIED|U\.O\.S\.|BREAK\s+ALL\s+SHARP\s+EDGES|DEBURR|CHAMFER)\b)",
    re.IGNORECASE,
)

_PROCESS_KEYWORDS: dict[ProcessType, list[tuple[re.Pattern[str], str, float]]] = {
    "cnc_machining": [
        (re.compile(r"\b(POCKET|SLOT|COUNTERBORE|COUNTERSINK|CHAMFER|BLIND\s*HOLE|TAP|DEEP|THRU|M\d+(?:\.\d+)?\s*[xX×])\b", re.I), "Machined hole / tap / pocket feature", 0.25),
        (re.compile(r"\b(MILLED|MILED|MILLING|TURNED|TURNING|BORED|REAMED|CNC|LATHE|AL\s*6061|6061-T6|7075|ALUMINIUM|ALUMINUM|EN8|EN19|EN24|DELRIN|POM)\b", re.I), "CNC machining / billet material callout", 0.30),
        (re.compile(r"\bRa\s*(?:0[.,]\d+|1[.,][0-6]|3[.,]2|32)\b|\bISO\s*2768\b", re.I), "Machined surface finish Ra / ISO 2768", 0.22),
    ],
    "sheet_metal": [
        (re.compile(r"\b(BEND|FLANGE|K-FACTOR|BEND\s*RADIUS|BEND\s*ALLOWANCE|FLAT\s*PATTERN|RELIEF|HEM)\b", re.I), "Sheet-metal bend / flat-pattern callout", 0.35),
        (re.compile(r"\b(GAUGE|SWG|CRCA|GI\s*SHEET|SHEET\s*THICKNESS|SHEET\s*THK|LASER\s*CUT|PUNCH|PRESS\s*BRAKE)\b", re.I), "Sheet-metal stock or fabrication callout", 0.30),
        (re.compile(r"\b(?:SHEET\s*)?THK\s*[:=]?\s*\d+(?:[.,]\d+)?\s*(?:MM)?\b", re.I), "Sheet thickness specification", 0.20),
    ],
    "casting_forging": [
        (re.compile(r"\b(DRAFT\s*ANGLE|DRAFT\s*\d|PARTING\s*LINE|CASTING|FORGING|DIE\s*CAST|SAND\s*CAST|INVESTMENT\s*CAST|FILLET\s*R)\b", re.I), "Casting/forging draft or parting note", 0.35),
        (re.compile(r"\b(A356|ADC12|LM6|SG\s*IRON|DUCTILE\s*IRON|GREY\s*IRON|ALSi\d+)\b", re.I), "Cast alloy specification", 0.30),
        (re.compile(r"\b(SHRINKAGE|MACHINING\s*ALLOWANCE|CORE|BOSS\s*WALL)\b", re.I), "Mold/die allowance callout", 0.20),
    ],
}


def _get_trained_pipeline() -> Any:
    global _MODEL_PIPELINE
    if _MODEL_PIPELINE is None and _MODEL_PATH.exists():
        with _MODEL_LOCK:
            if _MODEL_PIPELINE is None and _MODEL_PATH.exists():
                _MODEL_PIPELINE = joblib.load(_MODEL_PATH)
    return _MODEL_PIPELINE


def reload_trained_pipeline() -> None:
    global _MODEL_PIPELINE
    with _MODEL_LOCK:
        _MODEL_PIPELINE = joblib.load(_MODEL_PATH) if _MODEL_PATH.exists() else None


def normalize_engineering_text(text: str) -> str:
    """Clean OCR whitespace and common CAD OCR glyph merges."""
    cleaned = " ".join(text.strip().split())
    # Common PaddleOCR/EasyOCR fixes on engineering CAD fonts
    cleaned = re.sub(r"\bmiled\b", "milled", cleaned, flags=re.I)
    cleaned = re.sub(r"\b1SO\s*0?2768", "ISO 2768", cleaned, flags=re.I)
    cleaned = re.sub(r"\bGeneraltolorance\s*:", "General tolerance:", cleaned, flags=re.I)
    cleaned = re.sub(r"\bALLDIMENSIONSINMM\b", "ALL DIMENSIONS IN MM", cleaned, flags=re.I)
    cleaned = re.sub(r"\bRa\.?3[.,]?2-?\b", "Ra 3.2", cleaned, flags=re.I)
    cleaned = re.sub(r"\bRa32\b", "Ra 3.2", cleaned, flags=re.I)
    cleaned = re.sub(r"\b0(\d{2})THRU\b", r"Ø\1 THRU", cleaned, flags=re.I)
    cleaned = re.sub(r"4XM6X10\.12DEEP", "4X M6 x 1.0 - 12 DEEP", cleaned, flags=re.I)
    cleaned = re.sub(r"2X05-8DEEP", "2X Ø5 - 8 DEEP", cleaned, flags=re.I)
    cleaned = re.sub(r"Material:Aluminium", "Material: Aluminium", cleaned, flags=re.I)
    return cleaned


def classify_ocr_block(text: str) -> tuple[BlockCategory, dict[str, Any]]:
    """Classify an OCR text block into an engineering drawing category."""
    norm = normalize_engineering_text(text)
    meta: dict[str, Any] = {}

    if not norm:
        return "general", meta

    if _TITLE_BLOCK_RE.search(norm):
        return "title_block", meta
    # Drawing/part codes like MB-512-R1 or M17-BRKT-004 should not be classified as radius dimensions
    if re.fullmatch(r"[A-Z]{1,6}(?:-[A-Z0-9]{1,8}){1,4}", norm, re.I):
        return "title_block", meta
    if _GDT_RE.search(norm):
        return "gdt", meta
    if _THREAD_RE.search(norm):
        match = _THREAD_RE.search(norm)
        if match:
            meta["thread_match"] = match.group(0)
        return "thread", meta
    if _TOLERANCE_RE.search(norm):
        match = _TOLERANCE_RE.search(norm)
        if match:
            meta["tolerance_match"] = match.group(0)
        return "tolerance", meta
    if _SURFACE_FINISH_RE.search(norm):
        return "surface_finish", meta
    if _MATERIAL_RE.search(norm):
        return "material", meta
    if _NOTE_RE.search(norm):
        return "note", meta
    if _DIMENSION_RE.search(norm):
        numbers = re.findall(r"\d+(?:[.,]\d+)?", norm)
        if numbers:
            meta["numeric_values"] = [float(n.replace(",", ".")) for n in numbers[:6]]
        return "dimension", meta

    if re.fullmatch(r"[+-]?\d+(?:[.,]\d+)?", norm):
        meta["numeric_values"] = [float(norm.replace(",", "."))]
        return "dimension", meta

    return "general", meta


def predict_manufacturing_process(full_text: str) -> ProcessPrediction:
    """
    Hybrid ML + Engineering Rules process predictor:
    Combines trained TF-IDF LogisticRegression probabilities with deterministic keyword signals.
    """
    normalized_full = normalize_engineering_text(full_text)
    if not normalized_full:
        return ProcessPrediction(predicted_process="unknown", confidence=0.0, signals=[])

    # 1. Deterministic engineering keyword signals
    kw_scores: dict[ProcessType, float] = {
        "cnc_machining": 0.0,
        "sheet_metal": 0.0,
        "casting_forging": 0.0,
    }
    signals: dict[ProcessType, list[str]] = {
        "cnc_machining": [],
        "sheet_metal": [],
        "casting_forging": [],
    }

    for process, rules in _PROCESS_KEYWORDS.items():
        for pattern, label, weight in rules:
            matches = pattern.findall(normalized_full)
            if matches:
                kw_scores[process] += weight
                sample = matches[0] if isinstance(matches[0], str) else str(matches[0])
                signals[process].append(f"{label}: '{sample}'")

    # 2. Trained scikit-learn ML classifier probabilities
    ml_probs: dict[ProcessType, float] = {}
    pipeline = _get_trained_pipeline()
    if pipeline is not None:
        probs = pipeline.predict_proba([normalized_full])[0]
        for cls_name, prob in zip(pipeline.classes_, probs):
            if cls_name in kw_scores:
                ml_probs[cls_name] = float(prob)

    # Blend ML probability (55%) + normalized keyword score (45%) per process
    raw_scores: dict[ProcessType, float] = {}
    for proc in ("cnc_machining", "sheet_metal", "casting_forging"):
        kw_norm = min(1.0, kw_scores[proc] / 0.75)
        ml_p = ml_probs.get(proc, 0.0)
        raw_scores[proc] = 0.55 * ml_p + 0.45 * kw_norm if ml_probs else kw_norm
        if ml_probs:
            signals[proc].append(f"ML classifier: {round(ml_p * 100)}%")

    best_process = max(raw_scores, key=lambda p: raw_scores[p])
    best_raw = raw_scores[best_process]

    if best_raw < 0.25 and kw_scores[best_process] <= 0.0:
        return ProcessPrediction(
            predicted_process="unknown",
            confidence=0.0,
            signals=["No CNC/Sheet-Metal/Casting signals detected in OCR text."],
            process_scores={"cnc_machining": 0.0, "sheet_metal": 0.0, "casting_forging": 0.0},
            rule_evidence=signals,
            confirmation_prompt="Process could not be auto-identified. Please select CNC Machining, Sheet Metal, or Casting & Forging.",
        )

    # Normalize 3-way distribution to sum cleanly to 100% for transparent router UI display
    total_raw = sum(raw_scores.values()) or 1.0
    process_pcts = {
        proc: round((val / total_raw) * 100.0, 1) for proc, val in raw_scores.items()
    }
    confidence = round(min(0.98, max(0.45, raw_scores[best_process])), 2)
    pct_display = int(round(confidence * 100))
    label_map = {
        "cnc_machining": "CNC Machining",
        "sheet_metal": "Sheet Metal",
        "casting_forging": "Casting & Forging",
    }

    return ProcessPrediction(
        predicted_process=best_process,
        confidence=confidence,
        signals=list(signals[best_process]),
        process_scores=process_pcts,
        rule_evidence=signals,
        confirmation_prompt=(
            f"Detected {label_map[best_process]} ({pct_display}%). "
            f"Confirm to route to {label_map[best_process]} Agent, or select another process."
        ),
    )
