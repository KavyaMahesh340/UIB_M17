import re
from typing import Any
from app.models.schemas import BlockCategory, ProcessPrediction, ProcessType


_THREAD_RE = re.compile(
    r"\b(M\d+(?:\.\d+)?(?:\s*[xX×]\s*\d+(?:\.\d+)?)?|UNC|UNF|BSP|NPT|TAP|THRU|DEPTH\s*\d+)\b",
    re.IGNORECASE,
)
_TOLERANCE_RE = re.compile(
    r"(?:±\s*\d+(?:\.\d+)?|\+\s*/\s*-\s*\d+(?:\.\d+)?|\+\d+(?:\.\d+)?\s*/\s*-\d+(?:\.\d+)?|\bISO\s*2768\b|\bH[5-9]\b|\bg[5-8]\b)",
    re.IGNORECASE,
)
_GDT_RE = re.compile(
    r"\b(DATUM\s*[A-Z]|MMC|LMC|RFS|PERPENDICULARITY|CONCENTRICITY|FLATNESS|RUNOUT|PROFILE|TRUE\s+POSITION)\b",
    re.IGNORECASE,
)
_SURFACE_FINISH_RE = re.compile(
    r"\b(Ra\s*\d+(?:\.\d+)?|Rz\s*\d+(?:\.\d+)?|ANODIZE[D]?|PASSIVAT(?:E|ION)|ZINC\s*PLAT(?:E|ED|ING)|POWDER\s*COAT|GALVANIZ(?:E|ED)|CHROMATE|BLACK\s*OXIDE)\b",
    re.IGNORECASE,
)
_MATERIAL_RE = re.compile(
    r"\b(AL\s*6061|AL\s*7075|6061-T6|7075-T6|SS\s*304|SS\s*316|AISI\s*\d+|ASTM\s*[A-Z]?\d+|IS\s*\d+|MS\s*PLATE|CRCA|GI\s*SHEET|A356|ADC12|EN8|EN19|EN24|BRASS|COPPER|MATERIAL\s*:?)\b",
    re.IGNORECASE,
)
_TITLE_BLOCK_RE = re.compile(
    r"\b(DWG\s*NO|DRAWING\s*NO|PART\s*NO|REV(?:ISION)?|SCALE|UNITS|PROCESS\s*:|THIRD\s*ANGLE|FIRST\s*ANGLE|SHEET\s*\d+\s*OF\s*\d+|DRAWN\s*BY|CHECKED\s*BY|APPROVED\s*BY)\b",
    re.IGNORECASE,
)
_DIMENSION_RE = re.compile(
    r"(?:[ØR]\s*\d+(?:\.\d+)?|\bDIA\s*\d+(?:\.\d+)?|\b\d+(?:\.\d+)?\s*(?:MM|CM|IN)\b|\b\d+(?:\.\d+)?\s*[°DEG])",
    re.IGNORECASE,
)
_NOTE_RE = re.compile(
    r"\b(NOTE[S]?|ALL\s+DIMENSIONS|UNLESS\s+OTHERWISE\s+SPECIFIED|U\.O\.S\.|BREAK\s+ALL\s+SHARP\s+EDGES|DEBURR|CHAMFER)\b",
    re.IGNORECASE,
)

_PROCESS_KEYWORDS: dict[ProcessType, list[tuple[re.Pattern[str], str, float]]] = {
    "cnc_machining": [
        (re.compile(r"\b(POCKET|SLOT|COUNTERBORE|COUNTERSINK|CHAMFER|BLIND\s*HOLE|TAP|M\d+(?:\.\d+)?[xX×]?)\b", re.I), "Machined feature / tap callout", 0.25),
        (re.compile(r"\b(AL\s*6061|6061-T6|7075|EN8|EN19|EN24|DELRIN|POM|CNC|MILL|LATHE|TURNED)\b", re.I), "CNC billet/bar material or process note", 0.30),
        (re.compile(r"\bRa\s*(?:0\.\d+|1\.[0-6]|3\.2)\b", re.I), "Fine machined surface finish Ra", 0.20),
    ],
    "sheet_metal": [
        (re.compile(r"\b(BEND|FLANGE|K-FACTOR|BEND\s*RADIUS|BEND\s*ALLOWANCE|FLAT\s*PATTERN|RELIEF|HEM)\b", re.I), "Sheet-metal bend / flat-pattern callout", 0.35),
        (re.compile(r"\b(GAUGE|SWG|CRCA|GI\s*SHEET|SHEET\s*THICKNESS|LASER\s*CUT|PUNCH|PRESS\s*BRAKE)\b", re.I), "Sheet-metal stock or fabrication callout", 0.30),
        (re.compile(r"\bTHK\s*[:=]?\s*\d+(?:\.\d+)?\s*(?:MM)?\b", re.I), "Sheet thickness specification", 0.20),
    ],
    "casting_forging": [
        (re.compile(r"\b(DRAFT\s*ANGLE|PARTING\s*LINE|CASTING|FORGING|DIE\s*CAST|SAND\s*CAST|INVESTMENT\s*CAST|FILLET\s*R)\b", re.I), "Casting/forging draft or parting note", 0.35),
        (re.compile(r"\b(A356|ADC12|LM6|SG\s*IRON|DUCTILE\s*IRON|GREY\s*IRON|ALSi\d+)\b", re.I), "Cast alloy specification", 0.30),
        (re.compile(r"\b(SHRINKAGE|MACHINING\s*ALLOWANCE|CORE|BOSS)\b", re.I), "Mold/die allowance callout", 0.20),
    ],
}


def normalize_engineering_text(text: str) -> str:
    """Clean OCR whitespace and common glyph variants while preserving symbols."""
    cleaned = " ".join(text.strip().split())
    return cleaned


def classify_ocr_block(text: str) -> tuple[BlockCategory, dict[str, Any]]:
    """Classify an OCR text block into an engineering drawing category."""
    norm = normalize_engineering_text(text)
    meta: dict[str, Any] = {}

    if not norm:
        return "general", meta

    if _TITLE_BLOCK_RE.search(norm):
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
        numbers = re.findall(r"\d+(?:\.\d+)?", norm)
        if numbers:
            meta["numeric_values"] = [float(n) for n in numbers[:6]]
        return "dimension", meta

    # Purely numeric callouts (e.g. "45.0", "120") are commonly linear dimensions
    if re.fullmatch(r"[+-]?\d+(?:\.\d+)?", norm):
        meta["numeric_values"] = [float(norm)]
        return "dimension", meta

    return "general", meta


def predict_manufacturing_process(full_text: str) -> ProcessPrediction:
    """Infer likely manufacturing process from extracted OCR text signals."""
    if not full_text.strip():
        return ProcessPrediction(predicted_process="unknown", confidence=0.0, signals=[])

    scores: dict[ProcessType, float] = {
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
            matches = pattern.findall(full_text)
            if matches:
                scores[process] += weight
                sample = matches[0] if isinstance(matches[0], str) else str(matches[0])
                signals[process].append(f"{label}: '{sample}'")

    best_process = max(scores, key=lambda p: scores[p])
    best_score = scores[best_process]
    if best_score <= 0.0:
        return ProcessPrediction(
            predicted_process="unknown",
            confidence=0.0,
            signals=["No explicit CNC/Sheet-Metal/Casting keywords detected in OCR text."],
        )

    confidence = round(min(0.96, 0.45 + best_score * 0.55), 2)
    return ProcessPrediction(
        predicted_process=best_process,
        confidence=confidence,
        signals=signals[best_process],
    )
