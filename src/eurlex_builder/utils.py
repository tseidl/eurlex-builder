"""Shared utilities: CELEX validation, string normalization, rate limiting."""

from __future__ import annotations

import re
import threading
import time
import unicodedata


class RateLimiter:
    """Enforce a minimum interval between calls, shared across all threads."""

    def __init__(self, interval: float):
        self._interval = interval
        self._lock = threading.Lock()
        self._last = 0.0

    def wait(self) -> None:
        with self._lock:
            remaining = self._interval - (time.monotonic() - self._last)
            if remaining > 0:
                time.sleep(remaining)
            self._last = time.monotonic()


# Sector + four-digit year + document type + sector-specific identifier.
CELEX_PATTERN = re.compile(
    r"^[0-9][0-9]{4}[A-Z]{1,3}[0-9A-Z/()_.-]{2,}$",
    re.IGNORECASE,
)


def is_valid_celex(celex_id: str) -> bool:
    """Check if a string looks like a valid CELEX ID."""
    return bool(CELEX_PATTERN.fullmatch(celex_id))


def is_consolidated_celex(celex_id: str) -> bool:
    """Consolidated texts start with sector 0."""
    return celex_id.startswith("0")


def convert_consolidated_to_original(celex_id: str) -> str:
    """Convert a consolidated CELEX ID to the original act's CELEX ID.

    Example: 02016R0679-20210101 -> 32016R0679
    """
    if not is_consolidated_celex(celex_id):
        return celex_id
    base = celex_id.split("-")[0]
    return "3" + base[1:]


def normalize_string(text: str) -> str:
    """Normalize whitespace and unicode in a string."""
    text = unicodedata.normalize("NFKC", text)
    # Remove soft hyphens (appear at line breaks in PDF-extracted text).
    text = text.replace("\u00ad", "")
    text = re.sub(r"\s+", " ", text)
    return text.strip()


def normalize_html_encoding_declaration(raw_content: bytes) -> bytes:
    """Map EUR-Lex's legacy UTF-8 alias to the name understood by libxml2."""
    return re.sub(
        br"(?i)(charset\s*=\s*[\"']?)UNICODE-1-1-UTF-8",
        br"\1UTF-8",
        raw_content,
    )


def extract_type_code(celex_id: str) -> str:
    """Extract the document type code from a CELEX ID (e.g. 'R', 'L', 'D', 'DC')."""
    try:
        return celex_id[5:7].rstrip("0123456789")
    except IndexError:
        return ""


# Maps CELEX type codes to human-readable document type names
DOC_TYPE_MAP: dict[str, str] = {
    "L": "directive",
    "R": "regulation",
    "D": "decision",
    "PC": "proposal",
    "DC": "communication",
    "SC": "staff working document",
    "IP": "institutional proposal",
}

# Reverse map: human-readable name → (type_code, sector)
# Sector 3 = adopted legislation, sector 5 = preparatory documents
_REVERSE_DOC_TYPE_MAP: dict[str, tuple[str, str]] = {
    "directive": ("L", "3"),
    "regulation": ("R", "3"),
    "decision": ("D", "3"),
    "proposal": ("PC", "5"),
    "communication": ("DC", "5"),
    "staff working document": ("SC", "5"),
    "institutional proposal": ("IP", "5"),
}


def resolve_doc_type(name: str) -> tuple[str, str] | None:
    """Map a human-readable document type to (celex_type_code, sector) or None."""
    return _REVERSE_DOC_TYPE_MAP.get(name.lower())


def get_document_type(celex_id: str) -> str:
    """Derive the document type name from a CELEX ID."""
    code = extract_type_code(celex_id)
    return DOC_TYPE_MAP.get(code, "unknown")


# Document types that have legislative structure (recitals, articles, annexes).
STRUCTURAL_DOC_TYPES = frozenset({"regulation", "directive", "decision"})

# Document types with COM-style prose structure (section headings + paragraphs).
# Proposals and staff working documents share the COM HTML templates.
COM_STYLE_DOC_TYPES = frozenset({"communication", "proposal", "staff working document"})


# ---------------------------------------------------------------------------
# Boilerplate removal
# ---------------------------------------------------------------------------

# Matches the "This Regulation/Directive/Decision shall be binding..." closing formula.
# Covers both "in all Member States." and "in the Member States in accordance with...".
_BINDING_RE = re.compile(
    r"\s*This (?:Regulation|Decision|Directive) shall be binding in its entirety"
    r" and directly applicable in (?:all )?(?:the )?Member States\b.*",
    re.DOTALL | re.IGNORECASE,
)

# Matches "Done at <City>..." signature blocks and everything after.
# Tolerant of OCR artifacts between city and date (e.g. "Done at Brussels^ 11 December").
_DONE_AT_RE = re.compile(
    r"\s*(?:Done at \w+\W?\s+|DONE AT \w+[\s,]+\d).*$", re.DOTALL,
)

# Matches "For the Commission/Council/European Parliament..." signature lines.
_SIGNATURE_RE = re.compile(
    r"\s*For the (?:Commission|Council|European Parliament)\b.*$", re.DOTALL
)

# A page break can put an OJ note in the middle of a sentence. Match the
# citation itself, never everything from its marker to the end of the unit.
OJ_CITATION = (
    r"OJ\s+(?:No\s+)?[LC]?\s*\d+\s*,\s*\d{1,2}\s*\.\s*\d(?:[ \t]*\d)?\s*\.\s*"
    r"\d{2,4}\s*,\s*p\s*\.\s*\d+(?:/ *\d+)?\s*\."
)
_OJ_NOTE = re.compile(r"(?<!\S)\(\s*\d+\s*\)\s*" + OJ_CITATION + r"(?=\s|$)")
_OJ_REFS_RE = re.compile(
    r"(?:\s*(?:\(\s*\d+\s*\)|\[\s*\d+\s*\])\s*" + OJ_CITATION + r")+$",
)


def strip_oj_notes(text: str) -> str:
    """Remove only complete, numbered Official Journal notes from prose."""
    if "OJ " not in text or not _OJ_NOTE.search(text):
        return text.rstrip()
    return re.sub(r"[ \t]+", " ", _OJ_NOTE.sub("", text)).strip()


# Trailing separator lines.
_SEPARATOR_RE = re.compile(r"\s*-{3,}\s*$")


def strip_boilerplate(text: str) -> str:
    """Remove signature blocks, closing formulas, and OJ refs from text."""
    if not text:
        return text
    text = _BINDING_RE.sub("", text)
    text = _DONE_AT_RE.sub("", text)
    text = _SIGNATURE_RE.sub("", text)
    text = _OJ_REFS_RE.sub("", text)
    text = _SEPARATOR_RE.sub("", text)
    return text.rstrip()
