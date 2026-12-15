"""Corroborated preamble and reading-order repairs on the PDF text layer."""

from __future__ import annotations

import logging
import re
from collections import Counter
from itertools import groupby

from eurlex_builder.extractors.pdf_columns import (
    definition_column_order,
    numbered_recital_order,
    operative_column_order,
)
from eurlex_builder.extractors.pdf_languages import LEGISLATIVE_MARKERS
from eurlex_builder.extractors.splitter import _find_quoted_regions

logger = logging.getLogger("eurlex_builder")
_NUMBERED = re.compile(r"^\(\s*\d+\s*\)\s*")
_JOURNAL = re.compile(
    r"\b(?:OJ|JO|ABl\.|GU|PB|DO)\s+(?:[LC]\s+)?\d|"
    r"\bSee page \d+ of this Official Journal\b|\bEuropean Court Reports \d{4}\b",
)
_ENACTING = re.compile(r"^(?:HAS|HAVE)\s+(?:ADOPTED|DECIDED|AGREED)\b")
_ARTICLE = re.compile(r"^(?:Article\s+1|Sole\s+Article)\s*[.:]?\s*$", re.I)
# Older journals cite "OJ No L 94"; used only to recognise bottom notes that
# remain at the end of a recovered page, never to remove text.
_OLD_JOURNAL = re.compile(r"\bOJ\s+No\s+[LC]\s*\d")
_PRINTED_ARTICLE = re.compile(r"(?m)^[ \t]*Article\.?[ \t\d]*[.:]?[ \t]*$")
_END_OF_ACT = re.compile(r"(?m)^[ \t]*(?:Done at\b|ANNEX(?:ES)?\b)")


def _footnote_lines(
    lines: list[dict], body_size: float, height: float,
    recital: re.Pattern[str] | None = None,
) -> set[int]:
    """Identify small numbered citation groups at the bottom of a preamble page."""
    small_blocks: list[list[int]] = []
    for block in {line["block"] for line in lines}:
        indexes = [i for i, line in enumerate(lines) if line["block"] == block]
        if (
            min(lines[i]["bbox"][1] for i in indexes) > height * 0.5
            and max(lines[i]["size"] for i in indexes) < min(body_size * 0.94, body_size - 0.5)
        ):
            small_blocks.append(indexes)
    groups: list[list[int]] = []
    for indexes in sorted(small_blocks, key=lambda ix: lines[ix[0]]["bbox"][1]):
        for group in groups:
            previous, current = lines[group[-1]]["bbox"], lines[indexes[0]]["bbox"]
            # Glyph boxes can overlap slightly across PyMuPDF versions.
            if abs(previous[0] - current[0]) < 15 and -2 <= current[1] - previous[3] < 16:
                group.extend(indexes)
                break
        else:
            groups.append(indexes.copy())

    notes: set[int] = set()
    for group in groups:
        text = " ".join(lines[i]["text"] for i in group)
        start = lines[group[0]]["bbox"]
        size = max(lines[i]["size"] for i in group)
        preceding = [
            line for line in lines
            if line["bbox"][3] <= start[1]
            and min(line["bbox"][2], start[2]) > max(line["bbox"][0], start[0])
            and sum(c.isalpha() for c in line["text"]) >= 15
            and not line["text"].isupper()
        ]
        previous_size = (
            max(preceding, key=lambda line: line["bbox"][3])["size"] if preceding else 0
        )
        # The adjacent body must also be larger: a large title must not make a
        # normal-sized recital at the bottom of the page look like a footnote.
        if (
            _NUMBERED.match(lines[group[0]]["text"])
            and _JOURNAL.search(text)
            and max(lines[i]["bbox"][3] for i in group) > height * 0.85
            and size < min(previous_size * 0.94, previous_size - 0.5)
        ):
            notes.update(group)
    labels = {
        re.sub(r"\D", "", match.group())
        for i in notes if (match := _NUMBERED.match(lines[i]["text"]))
    }
    # Some PDFs emit a superscript anchor as a separate line far from its
    # sentence. Remove it only when a matching footnote was identified here.
    for i, line in enumerate(lines):
        if (
            _NUMBERED.fullmatch(line["text"])
            and re.sub(r"\D", "", line["text"]) in labels
            and 0 < line.get("number_size", line["size"]) < body_size * 0.75
            and not (recital and i + 1 < len(lines) and recital.match(lines[i + 1]["text"]))
            and any(
                body["size"] >= body_size * 0.94
                and sum(c.isalpha() for c in body["text"]) >= 3
                and body["bbox"][0] < line["bbox"][0] <= body["bbox"][2] + body_size
                and body["bbox"][1] < line["bbox"][3]
                and body["bbox"][3] > line["bbox"][1]
                for body in lines
            )
        ):
            notes.add(i)
    return notes


def _gutter(lines: list[dict], indexes: list[int], width: float) -> float | None:
    """Return the x position of the single central gutter between the lines."""
    spans = sorted((lines[i]["bbox"][0], lines[i]["bbox"][2]) for i in indexes)
    merged: list[list[float]] = []
    for x0, x1 in spans:
        if merged and x0 <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], x1)
        else:
            merged.append([x0, x1])
    gaps = [
        (a[1], b[0]) for a, b in zip(merged, merged[1:])
        if b[0] - a[1] >= 15 and 0.4 * width < (a[1] + b[0]) / 2 < 0.6 * width
    ]
    return sum(gaps[0]) / 2 if len(gaps) == 1 else None


def _flows(lines: list[dict], run: list[int]) -> bool:
    """Whether stream order already reads one column row by row.

    Fragments of a row may sit on slightly jittering baselines, so rows are
    recognised by vertical overlap; the stream order itself is never sorted.
    """
    for a, b in zip(run, run[1:]):
        ax0, ay0, _, ay1 = lines[a]["bbox"]
        bx0, by0, _, by1 = lines[b]["bbox"]
        same_row = min(ay1, by1) - max(ay0, by0) > 0.5 * min(ay1 - ay0, by1 - by0)
        if not (bx0 > ax0 if same_row else by0 > ay0):
            return False
    return True


def _column_order(
    lines: list[dict], kept: list[int], width: float,
    formula: int, recital: re.Pattern[str],
) -> list[int]:
    """Reorder only a left preamble paired with a right operative column."""
    top = lines[formula]["bbox"][1] - 1
    cut = _gutter(lines, [i for i in kept if lines[i]["bbox"][1] >= top], width)
    if cut is None:
        return kept
    # Include the whole body below the last centred/full-width title. A right
    # column that starts with recital continuation is left to
    # _continued_column_order.
    body_top = max((
        lines[i]["bbox"][3] for i in kept
        if lines[i]["bbox"][0] < cut < lines[i]["bbox"][2]
        and lines[i]["bbox"][3] <= top
    ), default=0)
    band = [i for i in kept if lines[i]["bbox"][1] >= body_top]
    left = [i for i in band if lines[i]["bbox"][2] < cut]
    right = [i for i in band if lines[i]["bbox"][0] > cut]
    if (
        len(left) < 8 or len(right) < 8 or formula not in right
        or any(lines[i]["bbox"][1] < top for i in right)
        or not any(recital.match(lines[i]["text"]) for i in left)
        or max(left) < formula
    ):
        return kept
    reordered = sorted(left, key=lambda i: lines[i]["bbox"][1]) + sorted(
        right, key=lambda i: lines[i]["bbox"][1],
    )
    if sorted(reordered) != sorted(band):
        return kept
    return [i for i in kept if i not in band] + reordered


def _council_order(
    lines: list[dict], kept: list[int], width: float, height: float, formula: int | None,
) -> list[int]:
    """Recognise an older Council opening interrupted by the right column."""
    council = next((i for i in kept if re.fullmatch(
        r"THE COUNCIL OF THE EUROPEAN(?: COMMUNITIES *,)?", lines[i]["text"],
    )), None)
    if council is None:
        return kept
    top = lines[council]["bbox"][1] - 3
    body = [i for i in kept if lines[i]["bbox"][1] >= top]
    cut = _gutter(lines, body, width)
    head = kept[:len(kept) - len(body)]
    if (
        cut is None or head + body != kept
        or not any(lines[i]["bbox"][0] < cut < lines[i]["bbox"][2] for i in head)
    ):
        return kept
    left = [i for i in body if lines[i]["bbox"][2] <= cut]
    right = [i for i in body if lines[i]["bbox"][0] >= cut]
    if (
        min(len(left), len(right)) < 8 or left[0] != council
        or len(left) + len(right) != len(body) or left + right == body
        or abs(lines[right[0]]["bbox"][1] - lines[council]["bbox"][1]) > 4
        or not _flows(lines, left) or not _flows(lines, right)
    ):
        return kept
    # Keep bottom citations out of a sentence that crosses the gutter.
    start = next((j for j, i in enumerate(left) if (
        lines[i]["bbox"][1] > height * 0.8 and _OLD_JOURNAL.search(lines[i]["text"])
    )), len(left))
    left, notes = left[:start], left[start:]
    if (
        not re.match(r"THE COUNCIL OF THE EUROPEAN COMMUNITIES *,", " ".join(
            lines[i]["text"] for i in left[:2]
        ))
        or not any(lines[i]["text"].startswith("Having regard to ") for i in left)
        or sum(lines[i]["text"].startswith("Whereas ") for i in left) < 2
        or any(re.match(r"^(?:Whereas|Article|ANNEX)\b", lines[i]["text"]) for i in notes)
    ):
        return kept
    last, first = lines[left[-1]]["text"], lines[right[0]]["text"]
    if formula is not None and formula not in right:
        return kept
    if not (
        last.endswith(";") and first.startswith("Whereas")
        or formula is not None and not last.endswith((".", ";", ":")) and first[:1].islower()
    ):
        return kept
    return head + left + right + notes


def _continued_column_order(
    lines: list[dict], kept: list[int], width: float, height: float,
    formula: int | None, recital: re.Pattern[str],
) -> list[int]:
    """Read a left preamble whose last recital continues at the top right.

    Either the right preamble precedes the left one and the enacting
    formula, or the right column interrupts a page of unnumbered recitals.
    Keep the internal order of each column and leave footnotes at the end.
    """
    anchor = formula if formula is not None else next((
        i for i in kept if lines[i]["text"].startswith("Having regard to ")
    ), None)
    if anchor is None:
        return kept
    top = lines[anchor]["bbox"][1] - 1
    cut = _gutter(lines, [i for i in kept if lines[i]["bbox"][1] >= top], width)
    if cut is None:
        return kept
    crossing = {i for i in kept if lines[i]["bbox"][0] < cut < lines[i]["bbox"][2]}
    body_top = max((lines[i]["bbox"][3] for i in crossing), default=0)
    head = [i for i in kept if i in crossing or lines[i]["bbox"][1] < body_top]
    # The title must precede the body, and apart from it only a running header
    # may sit above the body: text spanning the gutter mid-body is refused.
    if not crossing or head != kept[:len(head)]:
        return kept
    runs = [
        list(run) for _, run in groupby(kept[len(head):], key=lambda i: lines[i]["bbox"][2] <= cut)
    ]
    if formula is None:
        if (
            len(runs) != 3 or anchor not in runs[0] or lines[anchor]["bbox"][2] > cut
            or not any(recital.match(lines[i]["text"]) for i in runs[0])
            or not any(recital.match(lines[i]["text"]) for i in runs[2])
            or any(_OLD_JOURNAL.search(lines[i]["text"]) for i in kept)
        ):
            return kept
        left, right = runs[0] + runs[2], runs[1]
        operative, notes = [], []
    else:
        if (
            len(runs) not in (3, 4) or lines[runs[0][0]]["bbox"][2] <= cut
            or len(runs[2]) < 8 or runs[2][0] != formula
            or any(i not in crossing and lines[i]["bbox"][3] > height * 0.1 for i in head)
        ):
            return kept
        right, left, operative = runs[:3]
        notes = runs[3] if len(runs) == 4 else []

    def edge(run: list[int], k: int) -> list[float]:
        return [lines[i]["bbox"][k] for i in run]

    first, last = lines[right[0]], lines[left[-1]]
    notes_text = " ".join(lines[i]["text"] for i in notes)
    if (
        min(len(left), len(right)) < 8
        or not any(recital.match(lines[i]["text"]) for i in left)
        or not any(recital.match(lines[i]["text"]) for i in right)
        # The left column breaks off mid-sentence and the right one resumes it.
        or last["text"].endswith((".", ";", ":"))
        or not first["text"][:1].islower()
        or abs(min(edge(left, 1)) - min(edge(right, 1))) > first["bbox"][3] - first["bbox"][1]
        or (operative and max(edge(right, 3)) > min(edge(operative, 1)))
        or not all(_flows(lines, run) for run in (left, right, operative, notes))
        or notes and (
            min(edge(notes, 1)) < max(edge(left, 3))
            or not (_JOURNAL.search(notes_text) or _OLD_JOURNAL.search(notes_text))
        )
    ):
        return kept
    return head + left + right + operative + notes


_ENTRY_INTO_FORCE = re.compile(
    r"(?m)^Article (\d{1,3})\nThis Regulation shall enter into force\b",
)


def _final_amendment(raw: str, ordered: str) -> bool:
    """An OCR layer can lose the closing quote after the last amended point.

    The commencement article must have been outside the quote in the original
    stream. Require an inverted pair, a complete list across the gutter, the
    binding formula and signature. Never add punctuation to the source.
    """
    headings = re.findall(r"(?m)^Article (\d{1,3})$", raw)
    regions = _find_quoted_regions(raw)
    if (
        len(headings) != 2 or int(headings[0]) != int(headings[1]) + 1
        or len(regions) != 1 or regions[0][1] != len(raw)
        or not _ENTRY_INTO_FORCE.search(raw[:regions[0][0]])
        or re.findall(r"(?m)^Article (\d{1,3})$", ordered) != headings[::-1]
    ):
        return False
    entry = _ENTRY_INTO_FORCE.search(ordered)
    if not entry or entry[1] != headings[0]:
        return False
    before, after = ordered[:entry.start()], ordered[entry.end():]
    return (
        re.findall(r"(?m)^'?[ ]*\(([a-z])\)$", before) == ["a", "b", "c"]
        and "as follows:\n'(a)\n" in before and before.endswith(".\n")
        and "This Regulation shall be binding in its entirety" in after
        and "\nDone at " in after
    )


def prepare_pymupdf_structure(
    raw_content: bytes, source_text: str, language: str,
    *, column_pages: dict[int, str] | None = None,
) -> tuple[str, dict[str, list[int]]]:
    """Prepare a structural view; retain the unmodified text on any mismatch."""
    profile = LEGISLATIVE_MARKERS.get(language)
    enacting = profile.compile(profile.enacting) if profile else _ENACTING
    recital = (
        profile.compile(f"{profile.recital_marker}|{profile.recital_start}")
        if profile else re.compile(r"^Whereas\b", re.I)
    )
    article = profile.compile(profile.article + r"\s*$") if profile else _ARTICLE
    signature = profile.compile(profile.signature) if profile else re.compile(r"^Done at\b")
    annex = profile.compile(profile.annex_word + r"\b") if profile else re.compile(r"^ANNEX\b")
    changes: dict[str, list[int]] = {}
    raw_parts: list[str] = []
    parts: list[str] = []
    reordered_pages: dict[int, str] = {}
    quoted_regions = _find_quoted_regions(source_text)
    operative = False
    ended = False
    offset = 0
    in_preamble = False
    try:
        import pymupdf

        with pymupdf.open(stream=raw_content, filetype="pdf") as doc:
            for page_no, page in enumerate(doc):
                raw = page.get_text().strip()
                if not raw:
                    continue
                raw_parts.append(raw)
                page_start = offset
                offset += len(raw) + 2
                was_operative = operative
                english_body = language == "eng" and not ended
                definitions = (
                    english_body and was_operative and raw.count("' means") >= 6
                    and not _PRINTED_ARTICLE.search(raw) and not _END_OF_ACT.search(raw)
                )
                candidate = english_body and (definitions or bool(_PRINTED_ARTICLE.search(raw)))
                # The last operative page can itself contain a signature and annex.
                ended = ended or bool(_END_OF_ACT.search(raw))
                if was_operative and not candidate:
                    parts.append(raw)
                    continue
                lines: list[dict] = []
                fonts: Counter[float] = Counter()
                for block_no, block in enumerate(page.get_text(
                    "dict", flags=pymupdf.TEXTFLAGS_TEXT,
                )["blocks"]):
                    if block["type"] != 0:
                        continue
                    for line in block["lines"]:
                        text = "".join(span["text"] for span in line["spans"]).strip()
                        if not text:
                            continue
                        sizes: list[float] = []
                        for span in line["spans"]:
                            letters = sum(c.isalpha() for c in span["text"])
                            if letters:
                                sizes.append(span["size"])
                                if line["bbox"][1] < page.rect.height * 0.6:
                                    fonts[round(span["size"], 1)] += letters
                        lines.append({"text": text, "bbox": line["bbox"],
                                      "size": max(sizes, default=max(
                                          (span["size"] for span in line["spans"]), default=0,
                                      )), "block": block_no,
                                      "number_size": max((
                                          span["size"] for span in line["spans"]
                                          if any(c.isdigit() for c in span["text"])
                                      ), default=0)})
                formula = next((
                    i for i, line in enumerate(lines)
                    if enacting.match(line["text"]) and line["text"].isupper()
                ), None)
                operative = was_operative or formula is not None or any(
                    article.match(line["text"]) or signature.match(line["text"])
                    or annex.match(line["text"]) for line in lines
                )
                in_preamble = in_preamble or any(recital.match(line["text"]) for line in lines)
                preamble = in_preamble and not was_operative
                candidate = candidate and (was_operative or formula is not None)
                if not (preamble or candidate) or not fonts or [s.strip() for s in raw.splitlines() if s.strip()] != [
                    line["text"] for line in lines
                ]:
                    parts.append(raw)
                    continue
                notes = _footnote_lines(
                    lines, fonts.most_common(1)[0][0], page.rect.height, recital,
                ) if preamble else set()
                kept = [i for i in range(len(lines)) if i not in notes]
                quoted_page = any(
                    start < page_start + len(raw) and end > page_start
                    for start, end in quoted_regions
                )
                order = kept
                if preamble and formula is not None and formula in kept and not quoted_page:
                    order = _column_order(lines, kept, page.rect.width, formula, recital)
                if (
                    preamble and order == kept and language == "eng" and not quoted_page
                    and (formula in kept if formula is not None else not operative)
                ):
                    order = _continued_column_order(
                        lines, kept, page.rect.width, page.rect.height, formula, recital,
                    )
                    if order == kept and page_no == 0:
                        order = _council_order(
                            lines, kept, page.rect.width, page.rect.height, formula,
                        )
                    if (
                        order == kept and any(_NUMBERED.fullmatch(lines[i]["text"]) for i in kept)
                    ):
                        order = numbered_recital_order(lines, kept, page.rect.width)
                if notes:
                    changes.setdefault("recital_footnotes", []).append(page_no + 1)
                if order != kept:
                    changes.setdefault("preamble_columns", []).append(page_no + 1)
                last_page = page_no + 1 == len(doc)
                check_final = (
                    quoted_page and last_page and was_operative and _ENTRY_INTO_FORCE.search(raw)
                    and all(start >= page_start for start, end in quoted_regions if end > page_start)
                )
                if candidate and (not quoted_page or check_final):
                    reorder = definition_column_order if definitions else operative_column_order
                    operative_order = reorder(lines, order, page.rect.width)
                    if quoted_page and operative_order != order:
                        if _final_amendment(raw, "\n".join(lines[i]["text"] for i in operative_order)):
                            changes.setdefault("final_amendment", []).append(page_no + 1)
                        else:
                            operative_order = order
                    if operative_order != order:
                        changes.setdefault("operative_columns", []).append(page_no + 1)
                        order = operative_order
                parts.append("\n".join(lines[i]["text"] for i in order) if (
                    notes or order != kept
                ) else raw)
                if order != kept:
                    reordered_pages[page_no + 1] = parts[-1]
    except Exception as exc:
        logger.debug("Retaining unmodified PDF text layer: %s", exc)
        return source_text, {}
    if "\n\n".join(raw_parts) != source_text:
        return source_text, {}
    if column_pages is not None:
        column_pages.update(reordered_pages)
    return "\n\n".join(parts), changes
