"""Article-boundary cases from historical English OJ pages."""

from __future__ import annotations

import pytest

from eurlex_builder.extractors.html import HtmlExtractor
from eurlex_builder.extractors.pdf import _parse_legislative_markdown
from eurlex_builder.extractors.splitter import split_article


@pytest.mark.parametrize("granularity", ["article", "paragraph", "point"])
def test_embedded_page_notes_preserve_both_sides(granularity):
    # 31979D0549, Article 1. The source interrupts a noun phrase with six notes.
    raw = b"""<html><body><div id="TexteOnly"><p>Article 1</p>
    <p>1. The provisions adopted in the Laws of 5 and 19 June 1978 of the (1)OJ No L 96, 23.4.1972, p. 1.
    (2)OJ No L 96, 23.4.1972, p. 9. (3)OJ No L 96, 23.4.1972, p. 15.
    (4)OJ No L 128, 19.5.1975, p. 1. (5)OJ No L 138, 26.5.1976, p. 14.
    (6)OJ No L 364, 31.12.1976, p. 62.</p>
    <p>Region of Umbria, continue to satisfy the conditions for contributions.</p>
    <p>2. The Law of 5 June 1978 satisfies the conditions.</p></div></body></html>"""
    units = HtmlExtractor().extract("31979D0549", raw, article_granularity=granularity)
    assert [u["paragraph_num"] for u in units] == (
        [None] if granularity == "article" else ["1", "2"]
    )
    assert "1978 of the Region of Umbria, continue" in units[0]["text"]
    assert "The Law of 5 June" in units[-1]["text"]


def test_page_notes_in_same_line_as_next_paragraph():
    raw = b"""<html><body><div id="TexteOnly"><p>Article 1</p>
    <p>1. First sentence. (1) OJ No L 302, 31.12.1972, p. 28.
    (2) OJ No L 26, 31.1.1977, p. 81. 2. Member States shall not authorize imports.</p>
    </div></body></html>"""
    units = HtmlExtractor().extract("31981D0526", raw, article_granularity="paragraph")
    assert [(u["paragraph_num"], u["text"]) for u in units] == [
        ("1", "First sentence."), ("2", "Member States shall not authorize imports."),
    ]


@pytest.mark.parametrize("granularity", ["article", "paragraph", "point"])
def test_pdf_wrapped_year_and_footnotes(granularity):
    # 31979R0101, printed pages L 15/1–2. Includes OCR mistakes in note markers.
    text = """Article 2
This Regulation shall enter into force on 22 January
1979 .
(*) OJ No L 106, 12. 5. 1971, p. 1 .
(s) OJ No L 178, 1. 7. 1978, p. 63 .
(4) OJ No L 133, 22. 5. 1978, p. 1 .
0 OJ No L 246, 8 . 9. 1978, p. 9.
(») OJ No L 182, 5. 7. 1978, p. 7.

No L 15/2
Official Journal of the European Communities
22. 1 . 79
This Regulation shall be binding in its entirety."""
    units = _parse_legislative_markdown(
        text, include_recitals=True, include_articles=True, include_annexes=True,
        article_granularity=granularity,
    )
    assert len(units) == 1
    assert units[0]["paragraph_num"] is None
    assert units[0]["text"] == (
        "This Regulation shall enter into force on 22 January 1979 . "
        "This Regulation shall be binding in its entirety."
    )


def test_ambiguous_inline_reference_is_preserved_and_not_split():
    parts = ["1. See OJ L 123, 1. 2. 2001, p. 37. The text continues. 2. Next."]
    units = split_article(parts, number="4", title=None, granularity="paragraph")
    assert [u["paragraph_num"] for u in units] == ["1", "2"]
    assert units[0]["text"] == "See OJ L 123, 1. 2. 2001, p. 37. The text continues."


def test_wrapped_year_without_citation_preserves_subsequent_numbering():
    parts = ["1. From 2 June", "1980. This measure applies.", "2. The rest."]
    units = split_article(parts, number="1", title=None, granularity="paragraph")
    assert [u["paragraph_num"] for u in units] == ["1", "2"]
    assert units[0]["text"] == "From 2 June 1980. This measure applies."


def test_reject_spurious_lenient_jump_without_losing_text():
    parts = ["1. See p. 62. The remainder. 2. Next.", "3. Third."]
    units = split_article(parts, number="1", title=None, granularity="paragraph")
    assert [u["paragraph_num"] for u in units] == ["1", "2", "3"]
    assert units[0]["text"] == "See p. 62. The remainder."


def test_pdf_all_caps_amendment_reference_does_not_open_an_article():
    units = _parse_legislative_markdown(
        "HAS ADOPTED THIS REGULATION:\nARTICLE 1\n"
        "ARTICLE 2 ( 2 ) OF REGULATION NO 1054/78 IS REPLACED.\n"
        "ARTICLE 2\nTHIS REGULATION SHALL APPLY.",
        include_articles=True, include_recitals=True, include_annexes=True,
    )
    assert [(u["number"], u["text"]) for u in units] == [
        ("1", "ARTICLE 2 ( 2 ) OF REGULATION NO 1054/78 IS REPLACED."),
        ("2", "THIS REGULATION SHALL APPLY."),
    ]


def test_all_caps_binding_formula_and_date_without_trimming_ordinary_phrases():
    from eurlex_builder.utils import strip_boilerplate

    law = "THIS REGULATION SHALL ENTER INTO FORCE ON 2 JULY 1979 ."
    binding = " THIS REGULATION SHALL BE BINDING IN ITS ENTIRETY AND DIRECTLY APPLICABLE IN ALL MEMBER STATES ."
    signature = " DONE AT LUXEMBOURG , 25 JUNE 1979 ."
    assert strip_boilerplate(law + binding + signature) == law
    assert strip_boilerplate(law + signature) == law
    assert strip_boilerplate("THE WORK IS DONE AT A LATER DATE.") == "THE WORK IS DONE AT A LATER DATE."


@pytest.mark.parametrize("granularity", ["article", "paragraph", "point"])
def test_wrapped_notes_cannot_erase_the_following_page(granularity):
    from eurlex_builder.extractors.pdf import _clean_pdf_artifacts
    from eurlex_builder.utils import strip_boilerplate

    # 31979R1974. Both dates and page numbers can wrap onto separate lines.
    text = """Article 1
4 . The successful tenderer shall deliver the product in sacks of 50 kilograms .
(>) OJ No L 166, 25 . 6 . 1976, p.
1 .
( 3 ) OJ No L 281 ,
1 .
1 1 . 1975, p. 89 .
(5) OJ No L 263, 19 . 9 . 1973, p.
1 .
8 . 9 . 79
Official Journal of the European Communities
No L 228 /9
On the sacks shall be printed a red cross 15 x 15 cm ."""
    units = _parse_legislative_markdown(
        text, include_recitals=True, include_articles=True, include_annexes=True,
        article_granularity=granularity,
    )
    assert len(units) == 1
    assert "50 kilograms . On the sacks" in strip_boilerplate(_clean_pdf_artifacts(units[0]["text"]))
    incomplete = "Text (1) OJ No L 263, [unclear] On the sacks shall be printed a red cross."
    assert strip_boilerplate(_clean_pdf_artifacts(incomplete)) == incomplete


def test_numbered_citation_cannot_truncate_recital():
    sentence = "The market in the (1) OJ No L 96, 23.4.1972, p. 1. Community is affected."
    raw = f'<html><body><div id="rct_1">{sentence}</div></body></html>'
    units = HtmlExtractor().extract("31979R1974", raw.encode())
    assert units[0]["text"] == "The market in the Community is affected."


@pytest.mark.parametrize("final_opinion", [True, False])
def test_pre_enactment_page_break_only_stops_at_complete_committee_opinion(final_opinion):
    # 31982R1487. In the text layer a second column precedes the first.
    opinion = ("Whereas the measures provided for in this Regulation are in accordance "
               "with the opinion of the Management Committee for Cereals,")
    first = opinion if final_opinion else "Whereas the following conditions for"
    text = f"""{first}
(') OJ No L 281 , 1 . 11 . 1975, p.
1 .
(3) OJ No L 281 , 1 . 11 . 1975, p. 78.
No L 160/ 18
Official Journal of the European Communities
11 . 6. 82
export refunds shall be as set out in the Annex hereto.
HAS ADOPTED THIS REGULATION :
Article 1
The corrective amount shall be fixed."""
    units = _parse_legislative_markdown(
        text, include_recitals=True, include_articles=True, include_annexes=True,
    )
    assert units[0]["text"] == (
        first if final_opinion else first + " export refunds shall be as set out in the Annex hereto."
    )


@pytest.mark.parametrize("header", [
    "No L 21 / 10\nOfficial Journal of the European Communities\n30 .\n1 . 79",
    "EN\nOfficial Journal of the European Communities\n1.7.2000\nL 161/46",
    "18 .\n1 . 97\nI EN\nNo L 16/97\nOfficial Journal of the European Communities",
])
def test_only_complete_page_headers_are_removed(header):
    units = _parse_legislative_markdown(
        f"Article 1\nPublication in the Official Journal is required.\n{header}\nIt takes effect today.",
        include_articles=True, include_recitals=True, include_annexes=True,
    )
    assert units[0]["text"] == "Publication in the Official Journal is required. It takes effect today."
