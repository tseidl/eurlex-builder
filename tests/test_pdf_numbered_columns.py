"""Synthetic two-column pre-enactment pages for numbered_recital_order."""

from __future__ import annotations

from eurlex_builder.extractors.pdf_columns import numbered_recital_order

W = 595.0
L0, L1, R0, R1 = 50.0, 285.0, 310.0, 545.0
STEP = 12.0
PROSE = "the processing of personal data must respect the rights of persons"


def ln(x0, y, x1, text, h=10.0):
    return {"bbox": (x0, y, x1, y + h), "text": text}


def recital(x0, x1, y, n, rows=3):
    """Hanging-indent recital: separate "( n )" line, then indented prose."""
    block = [ln(x0, y, x0 + 15, f"( {n} )"), ln(x0 + 20, y, x1, f"Whereas {PROSE}")]
    return block + [ln(x0 + 20, y + STEP * k, x1, PROSE) for k in range(1, rows)]


def prose(x0, x1, y, rows):
    return [ln(x0, y + STEP * k, x1, PROSE) for k in range(rows)]


HEADER = [ln(L0, 30, R1, "No L 281/32 EN Official Journal of the European Communities 23. 11. 95")]
TITLE = [ln(L0, 42, R1, "DIRECTIVE OF THE EUROPEAN PARLIAMENT AND OF THE COUNCIL")]


def assemble(*blocks):
    lines, spans = [], []
    for block in blocks:
        spans.append(list(range(len(lines), len(lines) + len(block))))
        lines.extend(block)
    return lines, spans


def page(**override):
    """Recitals 8-9 left, continuation + 10-11 right."""
    parts = {
        "la": recital(L0, L1, 60, 8, 4),
        "lb": recital(L0, L1, 108, 9, 3),
        "ra": prose(R0 + 20, R1, 60, 1) + recital(R0, R1, 72, 10, 3),
        "rb": recital(R0, R1, 108, 11, 3),
    }
    parts.update(override)
    return parts


def run(lines, kept=None):
    kept = list(range(len(lines))) if kept is None else kept
    result = numbered_recital_order(lines, kept, W)
    assert sorted(result) == sorted(kept)
    return result, kept


def test_interleaved_blocks_read_left_then_right():
    p = page()
    lines, (h, la, ra, lb, rb) = assemble(HEADER, p["la"], p["ra"], p["lb"], p["rb"])
    lines.append(ln(L0, 800, R1, "removed by caller"))
    result, _ = run(lines, list(range(len(lines) - 1)))
    assert result == h + la + lb + ra + rb


def test_mixed_body_with_markers_already_in_sequence():
    p = page()
    la, ra = p["la"], p["ra"]
    lines, (h, la1, ra1, la2, lb, ra2, rb) = assemble(
        HEADER, la[:3], ra[:1], la[3:], p["lb"], ra[1:], p["rb"],
    )
    result, _ = run(lines)
    assert result == h + la1 + la2 + lb + ra1 + ra2 + rb


def test_first_page_inline_reference_and_trailing_notes():
    pre = [
        ln(L0, 70, L1, "THE EUROPEAN PARLIAMENT AND THE COUNCIL OF THE EUROPEAN UNION,"),
        ln(L0, 82, 260, "Having regard to the opinion of the Economic and Social Committee"),
        {"bbox": (262.0, 81.0, 274.0, 88.0), "text": "( 1 )"},  # inline reference
        ln(276, 82, 280, ","),
    ]
    notes = [
        ln(L0, 200, L0 + 12, "( 1 )", 8), ln(L0 + 16, 200, 250, "OJ No C 277, 5. 11. 1990, p. 3.", 8),
        ln(L0, 210, L0 + 12, "( 2 )", 8), ln(L0 + 16, 210, 240, "OJ No C 159, 17. 6. 1991, p. 38.", 8),
    ]
    lines, (h, t, pr, r3, r1, r2, r4, nt) = assemble(
        HEADER, TITLE, pre, recital(R0, R1, 70, 3, 4), recital(L0, L1, 94, 1, 3),
        recital(L0, L1, 130, 2, 3), recital(R0, R1, 118, 4, 3), notes,
    )
    result, _ = run(lines)
    assert result == h + t + pr + r1 + r2 + r3 + r4 + nt


def test_recitals_above_full_width_enacting_formula_only():
    p = page()
    art_l = [ln(140, 180, 195, "Article 1")] + prose(L0, L1, 192, 3)
    art_r = [ln(400, 180, 455, "Article 2")] + prose(R0, R1, 192, 3)
    lines, (h, la, ra, lb, rb, en, *arts) = assemble(
        HEADER, p["la"], p["ra"], p["lb"], p["rb"],
        [ln(220, 160, 380, "HAVE ADOPTED THIS DIRECTIVE:")],
        art_l[:1], art_r[:1], art_l[1:], art_r[1:],
    )
    result, _ = run(lines)
    assert result == h + la + lb + ra + rb + en + [i for a in arts for i in a]


def abstains(lines, kept=None):
    result, kept = run(lines, kept)
    assert result == kept


def test_abstains_on_marker_gap():
    p = page(ra=prose(R0 + 20, R1, 60, 1) + recital(R0, R1, 72, 11, 3),
             rb=recital(R0, R1, 108, 12, 3))
    abstains(assemble(HEADER, p["la"], p["ra"], p["lb"], p["rb"])[0])


def test_abstains_without_anchor_in_each_column():
    p = page()
    abstains(assemble(HEADER, p["la"], p["lb"], prose(R0 + 20, R1, 60, 7))[0])


def test_abstains_on_marker_not_followed_by_whereas():
    bad = recital(L0, L1, 108, 9, 3)
    bad[1]["text"] = PROSE
    p = page(lb=bad)
    abstains(assemble(HEADER, p["la"], p["ra"], p["lb"], p["rb"])[0])


def test_abstains_on_article_heading_in_band():
    p = page(rb=[ln(400, 108, 455, "Article 1")] + prose(R0, R1, 120, 3))
    abstains(assemble(HEADER, p["la"], p["ra"], p["lb"], p["rb"])[0])


def test_abstains_when_column_stream_is_not_top_to_bottom():
    p = page()
    abstains(assemble(HEADER, p["lb"], p["ra"], p["la"], p["rb"])[0])


def test_abstains_on_wide_crossing_splitting_recitals():
    mid = [ln(L0, 110, R1, "a full-width passage crossing the gutter")]
    lines, _ = assemble(
        HEADER, recital(L0, L1, 60, 8, 4), recital(R0, R1, 60, 9, 4), mid,
        recital(L0, L1, 125, 10, 3), recital(R0, R1, 125, 11, 3),
    )
    abstains(lines)


def test_abstains_without_crossing_line_above():
    p = page()
    abstains(assemble(p["la"], p["ra"], p["lb"], p["rb"])[0])


def test_abstains_on_ambiguous_gutter():
    lines, _ = assemble(
        HEADER, recital(50, 200, 60, 1, 4), recital(222, 372, 60, 2, 4),
        recital(395, 545, 60, 3, 4),
    )
    abstains(lines)


def test_abstains_when_notes_are_not_last():
    notes = [ln(L0, 200, L0 + 12, "( 1 )", 8), ln(L0 + 16, 200, 250, "OJ No C 277, p. 3.", 8)]
    lines, _ = assemble(
        HEADER, recital(L0, L1, 60, 1, 4), recital(L0, L1, 108, 2, 3), notes,
        recital(R0, R1, 60, 3, 4), recital(R0, R1, 108, 4, 3),
    )
    abstains(lines)


def test_abstains_on_duplicates_and_bad_width():
    p = page()
    lines, _ = assemble(HEADER, p["la"], p["ra"], p["lb"], p["rb"])
    kept = list(range(len(lines)))
    assert numbered_recital_order(lines, kept + [0], W) == kept + [0]
    assert numbered_recital_order(lines, kept, 0.0) is kept
