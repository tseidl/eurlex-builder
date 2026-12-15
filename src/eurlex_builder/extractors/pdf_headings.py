"""Same-PDF checks for delayed Docling headings and misplaced passages."""

from __future__ import annotations

import re

from eurlex_builder.extractors.pdf_languages import LEGISLATIVE_MARKERS
from eurlex_builder.extractors.splitter import (
    _find_quoted_regions,
    _is_in_quoted_region,
)

_JOURNALS = {
    "eng": ("EN", "Official Journal of the European Union"),
    "fra": ("FR", "Journal officiel de l'Union européenne"),
    "deu": ("DE", "Amtsblatt der Europäischen Union"),
    "ita": ("IT", "Gazzetta ufficiale dell'Unione europea"),
    "nld": ("NL", "Publicatieblad van de Europese Unie"),
    "spa": ("ES", "Diario Oficial de la Unión Europea"),
}


def _headings(text: str, language: str) -> list[tuple[int, int, int]]:
    """Locate standalone operative headings, excluding quotations and annexes."""
    native = LEGISLATIVE_MARKERS.get(language)
    article = native.compile(native.article + r"\s*$") if native else re.compile(
        r"^(?:#{1,3}\s+)?Article\s+(?P<number>\d+)\s*$",
    )
    formula = native.compile(native.enacting) if native else re.compile(
        r"^(?:#{1,3}\s+)?(?:HAS|HAVE)\s+(?:ADOPTED|DECIDED|AGREED)\b",
    )
    boundary = native.compile(native.signature + "|" + native.annex_word + r"\b") if native else re.compile(
        r"^(?:#{1,3}\s+)?(?:Done at\b|ANNEX\b)",
    )
    quotes = _find_quoted_regions(text)
    active = False
    offset = 0
    found: list[tuple[int, int, int]] = []
    for line in text.splitlines(keepends=True):
        value = line.strip()
        if not _is_in_quoted_region(offset, quotes):
            if formula.match(value) and value.lstrip("# ").isupper():
                active = True
            if active and boundary.match(value):
                break
            match = article.fullmatch(value)
            if active and match and value.lstrip("# ")[0].isupper():
                number = match.groupdict().get("number") or (
                    "1" if match.groupdict().get("first") else ""
                )
                if not number.isdigit():
                    return []
                found.append((int(number), offset, offset + len(line)))
        offset += len(line)
    return found


def _normalize(text: str) -> str:
    """Ignore formatting only when comparing a candidate with its reference."""
    text = re.sub(r"<!--\s*image\s*-->", "", text)
    text = re.sub(r"(?m)^[ \t]*(?:#{1,3}[ \t]+|-[ \t]+)", "", text)
    return re.sub(r"\s+", "", text.replace("\xad", ""))


def _same_body(candidate: str, reference: str, language: str) -> bool:
    """Require full body agreement, allowing a corroborated OJ page header."""
    code, journal = _JOURNALS[language]
    header = re.compile(
        r"(?m)^[ \t]*\d{1,2}\.[ \t]*\d{1,2}\.[ \t]*\d{4}[ \t]*\n"
        r"[ \t]*L[ \t]*\d+/\d+[ \t]*\n[ \t]*"
        + re.escape(journal) + r"[ \t]*\n[ \t]*" + code + r"[ \t]*(?=\n|$)",
    )
    reference, headers = header.subn("", reference)
    # Docling sometimes retains just the language label of the same header.
    # Without a full reference header, that label remains ordinary body text.
    if headers:
        candidate = header.sub("", candidate)
        candidate, labels = re.subn(r"(?m)^[ \t]*" + code + r"[ \t]*$", "", candidate)
        if labels > headers:
            return False
    return _normalize(candidate) == _normalize(reference)


def repair_docling_heading(
    markdown: str, text_layer: str, language: str,
) -> tuple[str, dict]:
    """Move one delayed heading only when every touched article matches the PDF."""
    if language not in _JOURNALS:
        return markdown, {}
    source = _headings(text_layer, language)
    converted = _headings(markdown, language)
    expected = list(range(1, len(source) + 1))
    numbers = [number for number, _, _ in converted]
    if all(a <= b for a, b in zip(numbers, numbers[1:])):
        return markdown, {}

    def decline(reason: str) -> tuple[str, dict]:
        return markdown, {"status": "declined", "reason": reason}

    if [number for number, _, _ in source] != expected or sorted(numbers) != expected:
        return decline("incomplete_or_conflicting_reference")
    delayed = [
        i for i, number in enumerate(numbers)
        if number > 1 and i > number - 1 and i < len(numbers) - 1
        and numbers[:i] + numbers[i + 1:] == [n for n in expected if n != number]
    ]
    if len(delayed) != 1:
        return decline("not_one_delayed_heading")
    index = delayed[0]
    number, start, end = converted[index]
    if not markdown[start:end].lstrip().startswith("#"):
        return decline("unmarked_heading")
    title = re.match(r"[ \t\n]*(#{1,3}[ \t]+[^\n]+)\n[ \t\n]*", markdown[end:])
    ref_title = re.match(r"[ \t\n]*([^\n]+)\n", text_layer[source[number - 1][2]:])
    if not title or not ref_title or _normalize(title[1]) != _normalize(ref_title[1]):
        return decline("title_mismatch")
    body = text_layer[source[number - 1][2] + ref_title.end():source[number][1]]
    anchor = _normalize(body)[:100]
    if sum(c.isalpha() for c in anchor) < 40:
        return decline("short_body_anchor")
    targets = [
        match.start() for match in re.finditer(r"(?m)^.+$", markdown)
        if _normalize(match.group()) and _normalize(markdown[match.start():match.start() + 500]).startswith(anchor)
    ]
    if len(targets) != 1:
        return decline("ambiguous_body_anchor")
    target = targets[0]
    previous = next(h for h in converted if h[0] == number - 1)
    following = next(h for h in converted if h[0] == number + 1)
    move_end = end + title.end()
    if not previous[2] < target < following[1] < start:
        return decline("body_anchor_outside_neighbours")
    if any(a < move_end and b > target for a, b in _find_quoted_regions(markdown)):
        return decline("quoted_region")
    candidate = markdown[:target] + markdown[start:move_end] + markdown[target:start] + markdown[move_end:]
    repaired = _headings(candidate, language)
    if [n for n, _, _ in repaired] != expected:
        return decline("sequence_not_restored")
    for n in range(number - 1, numbers[index - 1] + 1):
        if not _same_body(
            candidate[repaired[n - 1][2]:repaired[n][1]],
            text_layer[source[n - 1][2]:source[n][1]], language,
        ):
            return decline("article_body_mismatch")
    return candidate, {"status": "repaired", "number": str(number)}


_NUMBERED_HEADING = re.compile(r"(?m)^#{1,3} +Article +(\d{1,3}) *$")


def has_reversed_headings(markdown: str) -> bool:
    numbers = [int(n) for n in _NUMBERED_HEADING.findall(markdown)]
    return any(b < a for a, b in zip(numbers, numbers[1:]))


def repair_docling_pages(markdown: str, pages: dict[int, str]) -> tuple[str, list[int]]:
    """Move intact lines only when they account for an entire printed page.

    Anchor on two or more consecutive article headings. A single missing
    word, ambiguous line or quotation rules out the page.
    """
    lines = markdown.split("\n")
    slots = [i for i, line in enumerate(lines) if line.strip()]
    offsets = [0]
    for line in lines:
        offsets.append(offsets[-1] + len(line) + 1)
    regions = _find_quoted_regions(markdown)
    stop = next((i for i, slot in enumerate(slots) if re.match(
        r"^(?:#{1,3} +)?(?:ANNEX(?:ES)?\b|Done at\b)", lines[slot].strip(),
    )), len(slots))
    slots = slots[:stop]
    # Docling can add an ordered-list prefix to lettered points. Ignore it
    # only in the comparison. Preserve the actual Markdown lines.
    keys = [_normalize(re.sub(
        r"^\d+\.\s+(?=\( *[a-z] *\))", "", lines[i],
    )).replace("—", "") for i in slots]
    headings = [(i, int(m[1])) for i, slot in enumerate(slots)
                if (m := _NUMBERED_HEADING.fullmatch(lines[slot].strip()))]
    repaired: list[int] = []
    previous_end = 0
    for page, source in pages.items():
        numbers = [int(n) for n in re.findall(r"(?m)^Article (\d{1,3})$", source)]
        if len(numbers) < 2 or any(b != a + 1 for a, b in zip(numbers, numbers[1:])):
            continue
        anchors = [i for i, number in headings if number in numbers]
        if len(anchors) != len(numbers):
            continue
        ref = _normalize(source).replace("—", "")
        first, end = anchors[0], anchors[-1] + 1
        while first and keys[first-1] and keys[first-1] in ref:
            first -= 1
        while end < len(keys) and keys[end] and keys[end] in ref:
            end += 1
        if (
            first < previous_end or sum(map(len, keys[first:end])) != len(ref)
            or "".join(keys[first:end]) == ref
            or any("|" in lines[i] for i in slots[first:end])
            or any(x < offsets[slots[end-1]+1] and y > offsets[slots[first]] for x, y in regions)
        ):
            continue
        remaining = set(range(first, end))
        order = []
        while remaining:
            matches = [i for i in remaining if ref.startswith(keys[i])]
            if len(matches) != 1:
                break
            i = matches[0]
            order.append(i)
            remaining.remove(i)
            ref = ref[len(keys[i]):]
        if remaining or ref:
            continue
        moved = [lines[slots[i]] for i in order]
        if [int(m[1]) for line in moved if (m := _NUMBERED_HEADING.fullmatch(line.strip()))] != numbers:
            continue
        for i, line in zip(slots[first:end], moved):
            lines[i] = line
        previous_end = end
        repaired.append(page)
    return "\n".join(lines), repaired


def repair_docling_columns(markdown: str, pages: dict[int, str]) -> tuple[str, list[int]]:
    """Move a single Docling line across a boundary only on a verified column page.

    Require a unique, contiguous match for the *entire* reordered passage,
    including an unchanged line at each end. Keep Docling's text and formatting.
    """
    if not pages or _find_quoted_regions(markdown):
        return markdown, []
    lines = markdown.split("\n")
    slots = [i for i, line in enumerate(lines) if line.strip()]
    stop = next((i for i, slot in enumerate(slots) if re.match(
        r"^(?:#{1,3}\s+)?(?:ANNEX(?:ES)?\b|Done at\b)", lines[slot].strip(),
    )), len(slots))
    slots = slots[:stop]
    keys = [_normalize(lines[i]).replace("—", "") for i in slots]
    marker = re.compile(r"^(?:Article\d+$|\(\d+\)Whereas)")
    repaired: list[int] = []
    for page, source in pages.items():
        ref = _normalize(source).replace("—", "")
        for i in range(1, len(keys) - 1):
            # Removing the misplaced line must also close a gap in its old location.
            if (
                len(keys[i]) < 80 or ref.count(keys[i]) != 1
                or keys[i-1] + keys[i+1] not in ref
            ):
                continue
            targets = []
            for j in range(max(1, i - 12), min(len(keys) - 1, i + 13)):
                start, end = sorted((i, j))
                if i == j or not any(marker.match(k) for k in keys[start:end+1]):
                    continue
                if any("|" in lines[s] for s in slots[start-1:end+2]):
                    continue
                order = list(range(start, end + 1))
                order.insert(j - start, order.pop(i - start))
                candidate = keys[start-1] + "".join(keys[k] for k in order) + keys[end+1]
                if (
                    min(len(keys[start-1]), len(keys[end+1])) >= 12
                    and ref.count(candidate) == 1
                    and "".join(keys[start-1:end+2]) not in ref
                ):
                    targets.append((start, end, order))
            if len(targets) == 1:
                start, end, order = targets[0]
                keys[start:end+1] = [keys[k] for k in order]
                reordered = [lines[slots[k]] for k in order]
                for slot, text in zip(slots[start:end+1], reordered):
                    lines[slot] = text
                if page not in repaired:
                    repaired.append(page)
    return "\n".join(lines), repaired
