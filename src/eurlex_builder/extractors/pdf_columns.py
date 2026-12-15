"""Reading order for numbered recitals and articles in English OJ PDFs.

Move lines only within one band between full-width passages, preserving
stream order in each column. Require two columns of prose with a clear
gutter and consecutive structural markers across the column break.
"""

from __future__ import annotations

import re
from collections import Counter
from statistics import median

Box = tuple[float, ...]

_HEADING = re.compile(r"Article\.?\s+(\d{1,3}|\d{1,2}\s+\d)\s*[.:]?")
# Require neighbouring headings in sequence before treating an OCR lookalike
# as a heading. A final capital S can stand for 5 only between numeric anchors.
_DAMAGED_LABEL = re.compile(r"(?:Articl[ct]|Articl [i'?]|Artiae|ArtieIt) +(\d{1,3})")
_DAMAGED_FIVE = re.compile(r"Article +(\d{1,2}) *S")


def damaged_article_number(text: str) -> int | None:
    if match := _DAMAGED_LABEL.fullmatch(text):
        return int(match[1])
    if match := _DAMAGED_FIVE.fullmatch(text):
        return int(match[1] + "5")
    return None


_ARTICLE_ONLY = re.compile(r"Article\.?[\s\d]*[.:]?")
_SIGNATURE = re.compile(r"Done at\b|For the [A-Z][\w'-]*(?: (?:of|the|and|[A-Z][\w'-]*))*\s*$")
_ANNEX = re.compile(r"ANNEX(?:ES)?\b")
_MIN_ROWS = 3  # printed rows required in each column
_MIN_LETTERS = 20  # ordinary text required after every heading
_MARK = re.compile(r"\(\s*(\d{1,3})\s*\)")  # fullmatch: a separately printed marker
_WHEREAS = re.compile(r"Whereas\b")
_ENACTING = re.compile(r"\b(?:HAS|HAVE)\s+ADOPTED\b")


def operative_column_order(lines: list[dict], kept: list[int], width: float) -> list[int]:
    return _column_order(lines, kept, width, recitals=False)


def numbered_recital_order(lines: list[dict], kept: list[int], width: float) -> list[int]:
    return _column_order(lines, kept, width, recitals=True)


def definition_column_order(lines: list[dict], kept: list[int], width: float) -> list[int]:
    """Continuation page of one article with numbered, quoted definitions."""
    boxes = {i: lines[i]["bbox"] for i in kept}
    text = {i: lines[i]["text"] for i in kept}
    cut = _gutter(_hung(text, boxes, kept, width), width)
    if cut is None or not 0.4 * width < cut < 0.6 * width:
        return kept
    bands = _bands(kept, boxes, cut)
    if len(bands) != 1 or 0 in bands:
        return kept
    body = next(iter(bands.values()))
    left = [i for i in body if boxes[i][2] <= cut]
    right = [i for i in body if boxes[i][0] >= cut]
    if (
        kept[-len(body):] != body or left + right == body or min(len(left), len(right)) < 8
        or min(boxes[i][0] for i in right) - max(boxes[i][2] for i in left) < 15
    ):
        return kept
    numbers: list[int] = []
    for column in (left, right):
        rows = _rows(boxes, column)
        if rows is None:
            return kept
        prose = " ".join(text[i] for i in column)
        markers = re.findall(r"\( *(\d{1,2}) *\) +'[^']{1,80}' +means\b", prose)
        if len(markers) < 3 or len(markers) != sum(bool(re.match(
            r"^\( *\d+ *\)", text[row[0]],
        )) for row in rows):
            return kept
        numbers.extend(map(int, markers))
    if any(b != a + 1 for a, b in zip(numbers, numbers[1:])):
        return kept
    return kept[:-len(body)] + left + right


def _column_order(
    lines: list[dict], kept: list[int], width: float, *, recitals: bool,
) -> list[int]:
    if width <= 0 or len(kept) < 2 * _MIN_ROWS or len(set(kept)) != len(kept):
        return kept
    boxes: dict[int, Box] = {i: tuple(float(v) for v in lines[i]["bbox"][:4]) for i in kept}
    text = {i: str(lines[i]["text"]).strip() for i in kept}
    original = kept
    # A full-width annex can hide the gutter above it.
    if not recitals:
        annex = next((i for i in kept if _ANNEX.match(text[i])), None)
        if annex is not None and abs(boxes[annex][0] + boxes[annex][2] - width) < 0.14 * width:
            prefix = kept[:kept.index(annex)]
            if any(_SIGNATURE.match(text[i]) for i in prefix) and all(
                boxes[i][3] < boxes[annex][1] for i in prefix
            ):
                kept = prefix
    cut = _gutter(_hung(text, boxes, kept, width) if recitals else {i: boxes[i] for i in kept}, width)
    if cut is None:
        return original
    found = [
        (key, band) for key, band in _bands(kept, boxes, cut).items()
        if (
            any(_MARK.fullmatch(text[i]) for i in band)
            and any(_WHEREAS.match(text[i]) for i in band)
            if recitals else any(
                _ARTICLE_ONLY.fullmatch(text[i]) or damaged_article_number(text[i]) is not None
                for i in band
            )
        )
    ]
    if not found or found[0][0] == 0:
        return original
    if len(found) > 1:
        # A printed title can restart the columns halfway down the page.
        if recitals or len(found) != 2:
            return original
        first, second = found[0][1], found[1][1]
        between = kept[kept.index(first[-1]) + 1:kept.index(second[0])]
        if not any(
            boxes[i][0] < cut < boxes[i][2] and re.fullmatch(r"TITLE [IVXLCDM]+", text[i])
            for i in between
        ):
            return original
    result = original.copy()
    for _, band in found:
        if recitals and _ENACTING.match(text[band[-1]]) and boxes[band[-1]][0] >= cut:
            formula = band[-1]
            band = band[:-1]
            if any(boxes[i][0] >= cut and boxes[i][3] > boxes[formula][1] for i in band):
                continue
        start = kept.index(band[0])
        if any(_ANNEX.match(text[i]) or _SIGNATURE.match(text[i]) for i in kept[:start]):
            continue
        split = _note_split(text, boxes, band, cut) if recitals else len(band)
        if kept[start:start + len(band)] != band or split is None:
            continue
        left = [i for i in band[:split] if boxes[i][2] <= cut]
        right = [i for i in band[:split] if boxes[i][0] >= cut]
        if len(left) + len(right) != split or left + right == band[:split]:
            continue
        if _corroborated(lines, boxes, left, right, width, recitals=recitals):
            result[start:start+split] = left + right
    return result


def _same_row(a: Box, b: Box) -> bool:
    return min(a[3], b[3]) - max(a[1], b[1]) >= 0.5 * min(a[3] - a[1], b[3] - b[1])


def _hung(
    text: dict[int, str], boxes: dict[int, Box], kept: list[int], width: float,
) -> dict[int, Box]:
    """Boxes for the gutter search with each marker stretched over the text it
    heads, so a right column's hanging indent is not taken for a gutter."""
    out = dict(boxes)
    for a, b in zip(kept, kept[1:]):
        if (
            _MARK.fullmatch(text[a])
            and 0 <= boxes[b][0] - boxes[a][2] <= 0.03 * width
            and _same_row(boxes[a], boxes[b])
        ):
            out[a] = (boxes[a][0], boxes[a][1], boxes[b][2], boxes[a][3])
    return out


def _bands(kept: list[int], boxes: dict[int, Box], cut: float) -> dict[int, list[int]]:
    """Stream-ordered lines between gutter-crossing lines, keyed by the number
    of crossing lines above; crossing lines and their rows are left out."""
    crossing = [i for i in kept if boxes[i][0] < cut < boxes[i][2]]
    centres = [boxes[c][1] + boxes[c][3] for c in crossing]
    bands: dict[int, list[int]] = {}
    for i in kept:
        x0, y0, x1, y1 = boxes[i]
        if x0 < cut < x1 or any(min(y1, boxes[c][3]) > max(y0, boxes[c][1]) for c in crossing):
            continue
        bands.setdefault(sum(c < y0 + y1 for c in centres), []).append(i)
    return bands


def _note_split(
    text: dict[int, str], boxes: dict[int, Box], band: list[int], cut: float,
) -> int | None:
    """Stream position where trailing notes start (``len(band)`` if none).

    A row opened by a marker without "Whereas" starts notes; from there on the
    stream must stay in one column, below that column's prose, with no recital.
    """
    starts: list[int] = []
    for column in (
        [i for i in band if boxes[i][2] <= cut], [i for i in band if boxes[i][0] >= cut],
    ):
        rows = _rows(boxes, column)
        if rows is None:
            return None
        starts += [
            row[0] for row in rows
            if _MARK.fullmatch(text[row[0]])
            and not (len(row) > 1 and _WHEREAS.match(text[row[1]]))
        ]
    if not starts:
        return len(band)
    split = min(band.index(i) for i in starts)
    notes = band[split:]
    sides = {boxes[i][2] <= cut for i in notes}
    if len(sides) != 1:
        return None
    side = sides.pop()
    floor = max((boxes[i][3] for i in band[:split] if (boxes[i][2] <= cut) == side), default=None)
    if floor is None or any(boxes[i][1] < floor or "Whereas" in text[i] for i in notes):
        return None
    return split


def _gutter(boxes: dict[int, Box], width: float) -> float | None:
    """Centre of the unique middle x-interval crossed by the fewest lines."""
    lo, hi = 0.3 * width, 0.7 * width
    # Count overlaps once per edge, even on densely fragmented OCR pages.
    edges: Counter[float] = Counter({lo: 0, hi: 0})
    for x0, _, x1, _ in boxes.values():
        if x1 > lo and x0 < hi:
            edges[max(x0, lo)] += 1
            edges[min(x1, hi)] -= 1
    xs = sorted(edges)
    runs: list[list[float]] = []  # [start, end, crossing count]
    count = 0
    for a, z in zip(xs, xs[1:]):
        count += edges[a]
        if runs and runs[-1][2] == count:
            runs[-1][1] = z
        else:
            runs.append([a, z, count])
    least = min(run[2] for run in runs)
    best = [run for run in runs if run[2] == least]
    if len(best) != 1 or best[0][0] == lo or best[0][1] == hi:
        return None
    return (best[0][0] + best[0][1]) / 2


def _rows(boxes: dict[int, Box], column: list[int]) -> list[list[int]] | None:
    """Group a column's stream into printed rows; None unless top-to-bottom."""
    rows: list[list[int]] = []
    for i in column:
        x0, y0, _, y1 = boxes[i]
        if rows:
            px0, py0, _, py1 = boxes[rows[-1][-1]]
            if _same_row(boxes[i], boxes[rows[-1][-1]]):
                if x0 <= px0:  # same row must continue rightwards
                    return None
                rows[-1].append(i)
                continue
            if y0 + y1 <= py0 + py1:  # a new row must be lower
                return None
        rows.append([i])
    return rows


def _continues_article(
    lines: list[dict], boxes: dict[int, Box],
    columns: list[tuple[list[list[int]], float, float]],
) -> bool:
    """A long article can continue across the gutter without another heading."""
    if min(len(rows) for rows, _, _ in columns) < 8:
        # A short article can introduce the entire list in the next column.
        lrows, rrows = columns[0][0], columns[1][0]
        return (
            lines[lrows[-1][-1]]["text"].endswith(":")
            and lines[rrows[0][0]]["text"].startswith("(a) ")
            and [lines[row[0]]["text"][:3] for row in rrows
                 if re.match(r"^\([a-z]\)", lines[row[0]]["text"])] == ["(a)", "(b)"]
            and lines[rrows[-1][-1]]["text"].endswith(".")
        )
    # Require numbered paragraphs or points anchored at both column margins,
    # starting over at the last centred heading in the left column.
    paragraphs: list[tuple[int, int]] = []
    points: list[tuple[int, int]] = []
    for side, (rows, x0, x1) in enumerate(columns):
        for row in rows:
            text = " ".join(lines[i]["text"] for i in row)
            if _HEADING.fullmatch(text) or damaged_article_number(text) is not None:
                paragraphs.clear()
                points.clear()
            elif boxes[row[0]][0] - x0 <= 0.06 * (x1 - x0):
                if para := re.match(r"^(\d{1,2})\s*\.\s+[A-Z]", text):
                    paragraphs.append((int(para[1]), side))
                elif point := re.match(r"^\(\s*([a-z])\s*\)\s+", text):
                    points.append((ord(point[1]) - ord("a") + 1, side))
    if len(paragraphs) >= 3 and paragraphs == [(n, 0) for n in range(1, len(paragraphs) + 1)]:
        # A dash list may straddle the gutter inside the last paragraph.
        # Require the stem, a hanging continuation on both sides, and the next dash.
        (lrows, lx, _), (rrows, rx, _) = columns
        tail = [" ".join(lines[i]["text"] for i in row) for row in lrows]
        head = [" ".join(lines[i]["text"] for i in row) for row in rrows]
        left_indent = boxes[lrows[-1][0]][0] - lx
        right_indent = boxes[rrows[0][0]][0] - rx
        if (
            tail[-3].endswith(":") and tail[-2].startswith("— ")
            and tail[-1][-1].isalpha() and re.match(r"^(?:and|or) ", head[0])
            and left_indent > 6 and abs(left_indent - right_indent) < 3
            and any(line.startswith("— ") for line in head[1:4])
        ):
            return True
    if (
        paragraphs == [(1, 0), (2, 1)]
        and lines[columns[0][0][-1][-1]]["text"][-1].isalpha()
        and lines[columns[1][0][0][0]]["text"][0].islower()
    ):
        return True
    return any(
        len(seq) >= 3 and seq[0][1] == 0 and seq[-1][1] == 1
        and all(value == i for i, (value, _) in enumerate(seq, 1))
        for seq in (paragraphs, points)
    )


def _corroborated(
    lines: list[dict], boxes: dict[int, Box], left: list[int], right: list[int], width: float,
    *, recitals: bool,
) -> bool:
    """Geometry and text must both confirm reading the left column first."""
    columns: list[tuple[list[list[int]], float, float]] = []
    for column in (left, right):
        rows = _rows(boxes, column)
        if rows is None or len(rows) < _MIN_ROWS:
            return False
        columns.append((rows, min(boxes[i][0] for i in column), max(boxes[i][2] for i in column)))
    (_, left_x0, left_x1), (_, right_x0, right_x1) = columns
    narrow, wide = sorted((left_x1 - left_x0, right_x1 - right_x0))
    line_height = median(boxes[i][3] - boxes[i][1] for i in left + right)
    if (
        right_x0 - left_x1 < max(0.02 * width, line_height)  # clear physical gutter
        or not 0.4 * width < (left_x1 + right_x0) / 2 < 0.6 * width
        or narrow < 0.3 * width or narrow < 0.85 * wide  # two real text columns
    ):
        return False
    text = "".join(lines[i]["text"] for i in left + right)
    digits = sum(c.isdigit() for c in text)
    if digits > 0.25 * (digits + sum(c.isalpha() for c in text)):  # figure tables
        return False

    numbers: list[int] = []
    sides: set[int] = set()
    body: list[int] = []  # letters of ordinary text following each heading
    signed = False
    for side, (rows, x0, x1) in enumerate(columns):
        prose = letters = 0
        previous = ""
        for row in rows:
            if len(row) == 2 and lines[row[0]]["text"] == "^" and _HEADING.fullmatch(lines[row[1]]["text"]):
                row = row[1:]
            text = " ".join(lines[i]["text"] for i in row)
            preceding, previous = previous, text
            r0, r1 = min(boxes[i][0] for i in row), max(boxes[i][2] for i in row)
            count = sum(c.isalpha() for c in text)
            in_body = not signed and not _SIGNATURE.match(text)
            if in_body:
                letters += count
            if in_body and r1 - r0 >= 0.6 * (x1 - x0) and sum(
                boxes[i][2] - boxes[i][0] for i in row
            ) >= 0.5 * (r1 - r0):
                prose += count
            if _ANNEX.match(text):
                return False
            if recitals:
                if _ARTICLE_ONLY.fullmatch(text) or _ENACTING.search(text) or _SIGNATURE.match(text):
                    return False
                if mark := _MARK.fullmatch(lines[row[0]]["text"]):
                    if (
                        len(row) < 2 or not _WHEREAS.match(lines[row[1]]["text"])
                        or boxes[row[0]][0] - x0 > 0.1 * (x1 - x0)
                    ):
                        return False
                    numbers.append(int(mark.group(1)))
                    sides.add(side)
            elif _SIGNATURE.match(text):
                if side == 0:  # the signature must close the right column
                    return False
                signed = True
            elif (heading := _HEADING.fullmatch(text)) or damaged_article_number(text) is not None:
                if (
                    r0 - x0 < 0.1 * (x1 - x0) and text.endswith(".")
                    and re.search(r"\b(?:in|of|with|under|to|by)$", preceding)
                ):
                    if body:
                        body[-1] += count
                    continue
                if signed or r1 - r0 > 0.5 * (x1 - x0) or abs(r0 + r1 - x0 - x1) > 0.2 * (x1 - x0):
                    return False  # headings are short and centred in their column
                number = int("".join(heading[1].split())) if heading else damaged_article_number(text)
                if number is None:
                    return False
                numbers.append(number)
                sides.add(side)
                body.append(0)
            elif _ARTICLE_ONLY.fullmatch(text):
                return False  # bare "Article" or uncentred reference: ambiguous
            elif body and not signed:
                body[-1] += count
        if prose < 0.6 * letters:  # mostly short rows: table or list, not prose
            return False
    return (
        all(b == a + 1 for a, b in zip(numbers, numbers[1:]))
        and (recitals or bool(body) and min(body) >= _MIN_LETTERS)
        and (
            sides == {0, 1}
            or (not recitals and sides == {1} and len(numbers) >= 3
                and lines[left[-1]]["text"][-1].isalpha()
                and lines[right[0]]["text"][0].islower()
                and any(re.match(r"^\d{1,2} *\.", lines[i]["text"]) for i in left))
            or (not recitals and sides == {0} and not signed
                and _continues_article(lines, boxes, columns))
        )
    )
