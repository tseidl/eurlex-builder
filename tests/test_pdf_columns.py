from __future__ import annotations

import pytest

from eurlex_builder.extractors.pdf_columns import operative_column_order

W = 600.0
L = (60.0, 280.0)
R = (320.0, 540.0)


def ln(x0: float, y: float, x1: float, text: str, h: float = 10.0) -> dict:
    return {"text": text, "bbox": (x0, y, x1, y + h), "size": 9.0, "block": 0, "number_size": 0.0}


def full(col: tuple[float, float], y: float, text: str) -> dict:
    return ln(col[0], y, col[1], text)


def head(col: tuple[float, float], y: float, number: int) -> dict:
    centre = (col[0] + col[1]) / 2
    return ln(centre - 18, y, centre + 18, f"Article {number}")


def masthead() -> list[dict]:
    return [
        ln(60, 40, 110, "No L 96/47"),
        ln(200, 40, 400, "Official Journal of the European Communities"),
        ln(490, 40, 540, "15. 4. 83"),
    ]


def order(lines: list[dict], kept: list[int] | None = None) -> list[int]:
    kept = list(range(len(lines))) if kept is None else kept
    return operative_column_order(lines, kept, W)


def decision_page(right: tuple[float, float] = R, last: int = 3) -> list[dict]:
    """Stream: right column part, left column, signature, left column tail."""
    return masthead() + [
        full(right, 80, "7. Transactions concerning gold other than gold"),  # 3
        full(right, 92, "for industrial use referred to in point 26;"),  # 4
        head(right, 116, last),  # 5
        full(right, 134, "This Decision is addressed to the Member States."),  # 6
        head(L, 80, 2),  # 7
        full(L, 98, "For the purpose of calculating the resources"),  # 8
        full(L, 110, "base the Member State is authorized to estimate"),  # 9
        full(L, 122, "the following categories of transactions:"),  # 10
        ln(right[0], 160, right[0] + 160, "Done at Brussels, 11 March 1983."),  # 11
        ln(right[0] + 80, 176, right[0] + 180, "For the Commission"),  # 12
        full(L, 146, "6. Supplies of recuperable material and waste."),  # 13
    ]


DECISION_ORDER = [0, 1, 2, 7, 8, 9, 10, 13, 3, 4, 5, 6, 11, 12]


# --- positive cases ---------------------------------------------------------

def test_decision_page_reads_left_column_then_right_with_signature() -> None:
    assert order(decision_page()) == DECISION_ORDER


def test_split_heading_and_everything_below_full_width_passage_unchanged() -> None:
    lines = masthead() + [
        full(R, 70, "export refunds fixed in advance for cereals"),  # 3
        ln(320, 80, 470, "shall be as set out in the Annex hereto."),  # 4
        ln(60, 70, 210, "HAS ADOPTED THIS REGULATION:"),  # 5
        ln(152, 100, 180, "Article"),  # 6
        ln(184, 101.3, 188, "1"),  # 7
        head(R, 104, 2),  # 8
        full(L, 122, "The corrective amount referred to in Article 16 of"),  # 9
        ln(320, 122.3, 480, "This Regulation shall enter into force on"),  # 10
        ln(490, 122, 540, "11 June"),  # 11
        full(L, 133, "Regulation No 2727/75 which is applicable to"),  # 12
        ln(320, 133.5, 345, "1982."),  # 13
        ln(110, 170, 490, "This Regulation shall be binding in its entirety and "
                          "directly applicable in all Member"),  # 14
        ln(110, 181, 140, "States."),  # 15
        ln(110, 205, 260, "Done at Brussels, 10 June 1982."),  # 16
        ln(350, 222, 450, "For the Commission"),  # 17
        ln(280, 260, 320, "ANNEX"),  # 18
        ln(60, 280, 120, "10.01"),  # 19
        ln(330, 280, 360, "0"),  # 20
    ]
    assert order(lines) == [0, 1, 2, 5, 6, 7, 9, 12, 3, 4, 8, 10, 11, 13, *range(14, 21)]


def test_long_interleaving_keeps_jittered_fragments_in_stream_order() -> None:
    lines = masthead() + [
        full(R, 70, "decisions and concerted practices of this kind"),  # 3
        head(L, 70, 2),  # 4
        full(L, 88, "Upon application the Commission may certify that"),  # 5
        full(R, 82, "shall be notified to the Commission forthwith."),  # 6
        head(R, 104, 4),  # 7
        ln(60, 106.3, 66, "1."),  # 8: y0 jitters below its row partner
        ln(80, 105.0, 280, "Where the Commission finds an infringement it"),  # 9
        full(R, 122, "Agreements in existence at the date of entry into"),  # 10
        full(L, 118, "may require the undertakings to bring it to an end."),  # 11
        head(L, 140, 3),  # 12
        ln(320, 134, 330, "2."),  # 13
        ln(340, 133, 540, "Paragraph 1 shall not apply to such practices."),  # 14
        full(L, 158, "The Commission shall specify the date from which"),  # 15
        full(R, 146, "These practices may be notified to the Commission."),  # 16
        full(L, 170, "the decision takes effect after the notification."),  # 17
    ]
    result = order(lines)
    assert result == [0, 1, 2, 4, 5, 8, 9, 11, 12, 15, 17, 3, 6, 7, 10, 13, 14, 16]
    assert result.index(8) < result.index(9) and result.index(13) < result.index(14)


def test_already_ordered_stream_is_unchanged() -> None:
    lines = [decision_page()[i] for i in DECISION_ORDER]
    assert order(lines) == list(range(len(lines)))


def test_excluded_index_is_not_reintroduced() -> None:
    kept = [i for i in range(14) if i != 9]
    assert order(decision_page(), kept) == [i for i in DECISION_ORDER if i != 9]


# --- abstention cases -------------------------------------------------------

def _replaced(index: int, line: dict) -> list[dict]:
    lines = decision_page()
    lines[index] = line
    return lines


def _swapped() -> list[dict]:
    lines = decision_page()
    lines[3], lines[4] = lines[4], lines[3]
    return lines


def _without(index: int) -> list[dict]:
    lines = decision_page()
    del lines[index]
    return lines


def _full_width_page() -> list[dict]:
    return masthead() + [
        ln(282, 70, 318, "Article 2"),
        ln(60, 88, 540, "This text runs across the whole printed width of the page."),
        ln(60, 100, 540, "It continues on the next line without any column gutter."),
        ln(282, 118, 318, "Article 3"),
        ln(60, 136, 540, "This Decision is addressed to all the Member States."),
    ]


def _two_band_page() -> list[dict]:
    return masthead() + [
        full(R, 80, "the transactions listed in the preceding Article;"),
        head(R, 98, 3),
        full(R, 116, "Member States shall inform the Commission thereof."),
        head(L, 80, 2),
        full(L, 98, "The Member State is authorized to use estimates"),
        full(L, 110, "for the categories of transactions listed below,"),
        ln(60, 140, 540, "This passage is printed across the whole width of the page."),
        head(L, 160, 4),
        full(L, 178, "This Decision shall apply from the first of January."),
        full(L, 190, "It shall be published in the Official Journal soon."),
        head(R, 160, 5),
        full(R, 178, "This Decision is addressed to the Member States."),
        full(R, 190, "It shall be notified to the governments concerned."),
    ]


def _numeric_table_page() -> list[dict]:
    lines = masthead() + [head(L, 62, 1), head(R, 62, 2)]
    for row in range(6):
        y = 80 + 12 * row
        lines += [
            ln(60, y, 140, f"10.0{row} B"), ln(150, y, 280, "0 0 -5.00"),
            ln(320, y, 440, f"11.0{row} A"), ln(450, y, 540, "+10.00"),
        ]
    return lines


@pytest.mark.parametrize("lines", [
    pytest.param(decision_page(last=4), id="non-consecutive-headings"),
    pytest.param(decision_page(right=(284.0, 504.0)), id="no-clear-gutter"),
    pytest.param(_replaced(5, full(R, 116, "Further provisions apply to these items.")),
                 id="headings-in-one-column"),
    pytest.param(_swapped(), id="column-stream-not-top-to-bottom"),
    pytest.param(decision_page() + [ln(60, 170, 220, "Done at Brussels, 12 March 1983.")],
                 id="signature-in-left-column"),
    pytest.param(decision_page() + [ln(400, 200, 460, "ANNEX")], id="annex-in-band"),
    pytest.param(decision_page() + [ln(60, 170, 105, "Article 85")], id="uncentred-reference"),
    pytest.param(_without(6), id="heading-without-text"),
    pytest.param(_without(1), id="no-crossing-masthead-above"),
    pytest.param(_full_width_page(), id="full-width-prose"),
    pytest.param(_two_band_page(), id="headings-in-two-bands"),
    pytest.param(_numeric_table_page(), id="numeric-table"),
])
def test_declines_and_returns_kept_unchanged(lines: list[dict]) -> None:
    kept = list(range(len(lines)))
    assert operative_column_order(lines, kept, W) == kept


@pytest.mark.parametrize("marker", ["point", "paragraph"])
@pytest.mark.parametrize("last", [3, 4])
def test_heading_in_one_column_needs_consecutive_subdivisions(marker, last):
    def label(n):
        return f"({chr(96+n)} )" if marker == "point" else f"{n} ."

    left = [head(L, 80, 5)] + [
        full(L, 100 + i * 12, f"{label(i//4+1) if i % 4 == 0 else ''} This paragraph continues here.")
        for i in range(8)
    ]
    right = [
        full(R, 80 + i * 12, f"{label(last) if i == 3 else ''} The remaining provisions shall apply.")
        for i in range(9)
    ]
    lines = masthead() + right + left
    result = order(lines)
    assert sorted(result) == list(range(len(lines)))
    assert [lines[i] for i in result] == (masthead() + left + right if last == 3 else lines)


@pytest.mark.parametrize("boundary", ["ANNEX I", "Done at Brussels, 11 March 1983."])
def test_operative_repairs_cannot_start_after_full_width_boundary(boundary):
    lines = decision_page()
    lines.insert(3, ln(120, 55, 480, boundary))
    assert order(lines) == list(range(len(lines)))


@pytest.mark.parametrize("variant", ["confirmed", "no_dash", "indent", "closed", "no_stem"])
def test_dash_list_continues_across_columns_only_with_hanging_indent(variant):
    left = [
        head(L, 80, 28),
        full(L, 100, "1. Member States shall appoint a supervisory authority."),
        full(L, 112, "The authority shall exercise its powers independently."),
        full(L, 128, "2. The authorities shall be consulted on proposals."),
        full(L, 140, "Other national measures remain applicable."),
        full(L, 156, "3. Each authority shall have the following" + ("." if variant == "no_stem" else ":")),
        full(L, 168, "— powers to gain access to data and information"),
        ln(75, 180, 280, "concerning the relevant operations" + ("." if variant == "closed" else "")),
    ]
    right = [
        ln(320 if variant == "indent" else 335, 80, 540, "and to collect the information necessary"),
        ln(335, 92, 540, "for the performance of its supervisory duties,"),
        full(R, 108, ("" if variant == "no_dash" else "— ") + "effective powers of intervention,"),
        *[full(R, 120 + 12*i, "including further requirements for individuals.") for i in range(6)],
    ]
    lines = masthead() + left[:2] + right + left[2:]
    assert [lines[i] for i in order(lines)] == (masthead() + left + right if variant == "confirmed" else lines)
