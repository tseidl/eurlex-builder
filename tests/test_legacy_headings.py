"""Shortened Cellar examples where an Article reference is part of the prose."""

from __future__ import annotations

from html import escape

import pytest

from eurlex_builder.extractors.html import HtmlExtractor


def _units(celex: str, *lines: str, granularity: str = "article") -> list[dict]:
    paragraphs = "".join(f"<p>{escape(line)}</p>" for line in lines)
    raw = f'<html><body><div id="TexteOnly">{paragraphs}</div></body></html>'
    return HtmlExtractor().extract(celex, raw.encode(), article_granularity=granularity)


@pytest.mark.parametrize("granularity", ["article", "paragraph", "point"])
@pytest.mark.parametrize(("celex", "reference"), [
    ("31979R1271", "ARTICLE 2 OF REGULATION ( EEC ) NO 1079/77 SHALL BE REPLACED"),
    ("31979R0707", "ARTICLE 2 ( 2 ) OF REGULATION ( EEC ) NO 1054/78 IS HEREBY REPLACED"),
])
def test_capitalised_reference_belongs_to_outer_article(celex, reference, granularity):
    units = _units(
        celex, "HAS ADOPTED THIS REGULATION :", "ARTICLE 1",
        reference + " BY THE FOLLOWING :", "' REPLACEMENT TEXT . '",
        "ARTICLE 2", "THIS REGULATION SHALL ENTER INTO FORCE TODAY .",
        granularity=granularity,
    )
    assert [u["number"] for u in units] == ["1", "2"]
    assert units[0]["text"].startswith(reference)
    assert "REPLACEMENT TEXT" in units[0]["text"]


def test_two_consecutive_repeals_are_neither_headings_nor_titles():
    references = [
        "ARTICLE 5 OF REGULATION NO 3084/78 IS HEREBY REPEALED",
        "ARTICLE 1 OF REGULATION NO 3086/78 IS HEREBY REPEALED",
    ]
    units = _units(
        "31979R1793", "HAS ADOPTED THIS REGULATION :", "ARTICLE 4", *references,
        "ARTICLE 5", "THIS REGULATION SHALL ENTER INTO FORCE TODAY .",
    )
    assert [u["number"] for u in units] == ["4", "5"]
    assert units[0]["text"] == " ".join(references)
    assert units[0]["title"] is None


def test_article_reference_in_reasoning_does_not_open_an_article():
    reference = "Article 85 refers to agreements which affect trade between Member States."
    units = _units(
        "31985D0206", "Whereas:", "(1) The criterion is as follows.", reference,
        "HAS ADOPTED THIS DECISION:", "Article 1", "The agreements are prohibited.",
    )
    assert [(u["type"], u["number"]) for u in units] == [("recital", "1"), ("article", "1")]
    assert reference in units[0]["text"]
    assert units[1]["text"] == "The agreements are prohibited."


def test_split_reference_is_part_of_sentence():
    units = _units(
        "31991R3300", "Article 2", "Article 1",
        "shall not apply to products originating in Yugoslavia.",
    )
    assert units[0]["title"] is None
    assert units[0]["text"].startswith("Article 1 shall not apply")


@pytest.mark.parametrize(("outer", "ref", "continuation"), [
    ("134", "118", "(1), (2) and (4) and Article 119 shall apply mutatis mutandis."),
    ("159", "147", "(2) and Article 148 (b) shall not apply in the context of standard exchange."),
])
def test_split_multiple_paragraph_references_stay_in_outer_article(outer, ref, continuation):
    units = _units("31992R2913", f"Article {outer}", f"Article {ref}", continuation)
    assert [u["number"] for u in units] == [outer]
    assert units[0]["text"] == f"Article {ref} {continuation}"


def test_later_adoption_does_not_hide_main_articles():
    units = _units(
        "X", "Article 1", "The attached decision is approved.", "Article 2", "Final rule.",
        "Done at Brussels, 1 March 1980.", "ANNEX",
        "HAS ADOPTED THIS DECISION:", "Article 1", "Attached text.",
    )
    assert [u["number"] for u in units if u["type"] == "article"] == ["1", "2"]
    assert "Attached text." in units[-1]["text"]


def test_capitalised_inline_provisions_still_open_articles():
    units = _units(
        "X", "HAS ADOPTED THIS DECISION:",
        "ARTICLE 1 THE MEASURE IS APPROVED.", "ARTICLE 2 IN FRANCE IT SHALL APPLY TODAY.",
    )
    assert [u["number"] for u in units] == ["1", "2"]


@pytest.mark.parametrize(("table", "closing", "numbers"), [
    (">TABLE>", "This Regulation shall be binding in its entirety.", ["1", "2"]),
    (">TABLE>", "This Regulation shall be binding in its entirety.'.", ["1"]),
    (">TABLE>", "The replacement text continues.", ["1"]),
    ("Replacement text.", "This Regulation shall be binding in its entirety.", ["1"]),
])
def test_missing_quote_after_table_needs_full_closing_sequence(table, closing, numbers):
    units = _units(
        "31987R4001", "Article 15 thereof,", "Whereas the measure is needed,",
        "HAS ADOPTED THIS REGULATION:", "Article 1",
        "Article 1 of Regulation (EEC) No 2783/75 is replaced by the following:",
        "'Article 1", "The following products:", table, "Article 2",
        "This Regulation shall enter into force on 1 January 1988.",
        closing, "Done at Brussels, 23 December 1987.",
    )
    articles = [u for u in units if u["type"] == "article"]
    assert [u["number"] for u in articles] == numbers
    assert table in articles[0]["text"]
    assert "enter into force" in articles[-1]["text"]


@pytest.mark.parametrize("inline", [False, True])
def test_printed_sections_in_competition_decisions_are_not_numbered_recitals(inline):
    first = "<p>I. THE FACTS" + (" " if inline else "</p><p>") + "1. The agreements</p>"
    raw = f"""<html><body><div id="TexteOnly"><p>Whereas:</p>{first}
    <p>7 The parties reached agreement.</p><p>II. LEGAL ASSESSMENT</p>
    <p>Article 85 refers to agreements.</p><p>The decision follows.</p>
    <p>HAS ADOPTED THIS DECISION:</p><p>Article 1</p><p>The agreement is prohibited.</p>
    </div></body></html>""".encode()
    units = HtmlExtractor().extract("31985D0206", raw)
    assert [(u["type"], u["number"], u["title"]) for u in units] == [
        ("recital", None, "I. THE FACTS"),
        ("recital", None, "II. LEGAL ASSESSMENT"),
        ("article", "1", None),
    ]
    assert units[0]["text"] == "1. The agreements 7 The parties reached agreement."
    assert units[1]["text"] == "Article 85 refers to agreements. The decision follows."
    assert HtmlExtractor().extract("31985D0206", raw, include_recitals=False) == units[2:]
    assert HtmlExtractor().extract("31985D0206", raw, include_articles=False) == units[:2]


def test_other_section_sequences_do_not_trigger_competition_template():
    units = _units(
        "31985D0206", "Whereas:", "I. THE FACTS", "1. The agreements",
        "II. LEGAL ASSESSMENT", "Article 85 refers to agreements.", "III. REMEDIES",
        "HAS ADOPTED THIS DECISION:", "Article 1", "The agreement is prohibited.",
    )
    assert not any(u.get("title") == "II. LEGAL ASSESSMENT" for u in units)
    assert units[-1]["text"] == "The agreement is prohibited."


@pytest.mark.parametrize("heading", [
    ["CHAPTER IV TRANSFER OF PERSONAL DATA TO THIRD COUNTRIES"],
    ["CHAPTER 4", "OBLIGATION TO ASSIGN GOODS PRESENTED TO CUSTOMS A CUSTOMS-APPROVED TREATMENT OR USE"],
    ["CHAPTER 3", "OTHER TYPES OF TREATMENT", "Section 1", "Free zones and free warehouses", "A. General"],
])
def test_division_titles_do_not_leak_into_preceding_html_articles(heading):
    rows = _units(
        "31995L0046", "Article 24", "Member States shall implement this Directive.",
        *heading, "Article 25", "Other provisions shall apply.",
    )
    assert rows[0]["text"] == "Member States shall implement this Directive."
    assert rows[1]["number"] == "25"


def test_quoted_html_division_and_unconfirmed_title_stay_in_body():
    rows = _units(
        "31995L0046", "Article 24", "The following shall be inserted: ‘", "CHAPTER IV",
        "PROVISIONS", "Article 2", "The first point.’", "CHAPTER V MORE PROVISIONS",
        "Other text follows.", "Article 25", "Other provisions shall apply.",
    )
    assert "CHAPTER IV PROVISIONS Article 2" in rows[0]["text"]
    assert "CHAPTER V MORE PROVISIONS" in rows[0]["text"]
