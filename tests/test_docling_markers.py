"""Regression tests for Docling markdown recital/article marker repairs."""

from __future__ import annotations

from eurlex_builder.extractors.pdf import _parse_legislative_markdown


def _parse(markdown: str) -> list[dict]:
    return _parse_legislative_markdown(
        markdown, language="eng", include_articles=True, include_recitals=True, include_annexes=True,
    )


def _numbers(units: list[dict], kind: str) -> list[str]:
    return [str(u["number"]) for u in units if u.get("type") == kind]


def _unit(units: list[dict], kind: str, number: str) -> dict:
    return next(u for u in units if u.get("type") == kind and str(u["number"]) == number)


# --- Recitals (31995L0046 two-column Docling output) ---------------------------------


def _directive(recital_lines: list[str], article_lines: list[str] | None = None) -> str:
    return "\n\n".join([
        "DIRECTIVE 95/46/EC OF THE EUROPEAN PARLIAMENT AND OF THE COUNCIL",
        *recital_lines,
        "HAVE ADOPTED THIS DIRECTIVE:",
        *(article_lines or ["## Article 1", "Member States shall protect personal data."]),
    ])


def _whereas(n: int, spaced: str | None = None) -> str:
    number = spaced if spaced is not None else f" {n} "
    return f"- ({number}) Whereas consideration number {n} applies;"


def test_spaced_whereas_openers_yield_all_72_recitals():
    lines = []
    for n in range(1, 73):
        lines.append(_whereas(n))
        if n == 3:  # real footnotes attached to recital 3
            lines.append("( 1 ) OJ No C 277, 5. 11. 1990, p. 3.")
            lines.append("- ( 2 ) OJ No C 159, 17. 6. 1991, p. 38.")
    units = _parse(_directive(lines))
    assert _numbers(units, "recital") == [str(n) for n in range(1, 73)]
    assert "consideration number 72 applies" in _unit(units, "recital", "72")["text"]
    assert all(
        not _unit(units, "recital", str(n))["text"].lstrip("- ").startswith(("( 1 ) OJ", "( 2 ) OJ", "OJ"))
        for n in range(1, 73)
    )


def test_split_recital_digits_joined_only_when_sequence_corroborates():
    lines = [_whereas(n) for n in range(1, 11)] + [_whereas(11, " 1 1 "), _whereas(12)]
    assert _numbers(_parse(_directive(lines)), "recital") == [str(n) for n in range(1, 13)]


def test_split_recital_digits_without_corroboration_abstain():
    lines = [_whereas(n) for n in range(1, 4)] + [_whereas(11, " 1 1 ")]
    assert "11" not in _numbers(_parse(_directive(lines)), "recital")


def test_whereas_lines_after_enacting_formula_untouched():
    articles = [
        "## Article 1",
        "Member States shall protect personal data.",
        "- ( 9 ) Whereas this sentence belongs to the article;",
    ]
    units = _parse(_directive([_whereas(n) for n in range(1, 4)], articles))
    assert _numbers(units, "recital") == ["1", "2", "3"]
    assert "( 9 ) Whereas this sentence belongs to the article" in _unit(units, "article", "1")["text"]


# --- Article headings (31962R0017, 31995L0046) ---------------------------------------


def _regulation(*blocks: str) -> str:
    return "\n\n".join([
        "REGULATION No 17",
        "Whereas a first regulation implementing the Treaty should be adopted;",
        "HAS ADOPTED THIS REGULATION:",
        *blocks,
    ])


def _article(heading: str, body: str) -> list[str]:
    return [heading, body]


def test_dotted_article_heading_between_consecutive_neighbours():
    md = _regulation(
        *_article("## Article 10", "Body ten."),
        *_article("## Article. 11", "Body eleven."),
        *_article("## Article 12.", "Body twelve."),
    )
    units = _parse(md)
    assert _numbers(units, "article") == ["10", "11", "12"]
    assert "Body eleven." in _unit(units, "article", "11")["text"]


def test_split_digit_article_headings_between_consecutive_neighbours():
    md = _regulation(
        *_article("## Article 10", "Body ten."),
        *_article("## Article 1 1", "Body eleven."),
        *_article("## Article 12", "Body twelve."),
        *_article("## Article 17", "Body seventeen."),
        *_article("## Article 1 8", "Body eighteen."),
        *_article("## Article 19", "Body nineteen."),
    )
    units = _parse(md)
    assert _numbers(units, "article") == ["10", "11", "12", "17", "18", "19"]
    assert "Body eighteen." in _unit(units, "article", "18")["text"]


def test_garbled_heading_without_consecutive_neighbours_abstains():
    md = _regulation(
        *_article("## Article 10", "Body ten."),
        *_article("## Article 1 1", "Body unknown."),
        *_article("## Article 13", "Body thirteen."),
    )
    assert "11" not in _numbers(_parse(md), "article")


def test_adjacent_garbled_headings_abstain():
    md = _regulation(
        *_article("## Article 10", "Body ten."),
        *_article("## Article 1 1", "Body a."),
        *_article("## Article 1 2", "Body b."),
        *_article("## Article 13", "Body thirteen."),
    )
    numbers = _numbers(_parse(md), "article")
    assert "11" not in numbers and "12" not in numbers


def test_prose_reference_with_split_digits_is_not_rewritten():
    md = _regulation(
        *_article("## Article 10", "As referred to in Article 1 1 of Regulation No 99."),
        *_article("## Article 11", "Body eleven."),
        *_article("## Article 12", "Body twelve."),
    )
    units = _parse(md)
    assert _numbers(units, "article") == ["10", "11", "12"]
    assert "Article 1 1 of Regulation No 99" in _unit(units, "article", "10")["text"]


def test_garbled_heading_inside_quoted_replacement_abstains():
    md = _regulation(
        "## Article 10",
        "The following Article is inserted in Regulation No 99: ‘",
        "## Article 1 1",
        "Inserted text.’",
        *_article("## Article 12", "Body twelve."),
    )
    assert "11" not in _numbers(_parse(md), "article")


def test_garbled_heading_after_annex_abstains():
    md = _regulation(
        *_article("## Article 10", "Body ten."),
        "## ANNEX I",
        "Annex content.",
        *_article("## Article. 11", "Annex table row."),
        *_article("## Article 12", "Annex row."),
    )
    assert "11" not in _numbers(_parse(md), "article")


def test_lowercase_fragment_in_numbered_recital_does_not_discard_body():
    units = _parse(_directive([
        "( 1 ) Whereas one principle applies;", "whereas", "a further requirement follows;",
        "( 2 ) Whereas the second principle applies;",
    ]))
    assert _numbers(units, "recital") == ["1", "2"]
    assert "whereas a further requirement follows" in units[0]["text"]


def test_plain_headings_with_wrapped_treaty_references():
    units = _parse(_regulation(
        "Article 10", "This shall apply under the provisions in force.",
        "Article. 11", "The Commission applies", "Article 85", "( 1 ) and Article 86 of the Treaty.",
        "Article 12", "Other provisions remain in force.", "Article 10", "(3 ) to (6) shall apply.",
    ))
    assert _numbers(units, "article") == ["10", "11", "12"]
    assert "Article 85" in _unit(units, "article", "11")["text"]
    assert "Article 10" in _unit(units, "article", "12")["text"]


def test_mixed_list_bullets_require_siblings_and_preserve_words():
    md = _regulation(
        "## Article 1", "- 1 . A controller shall:", "- ( a ) check;", "- ( b ) verify.",
        "2. The remaining provisions apply.", "## Article 2", "- 1 . A single list item.",
    )
    kwargs = dict(include_articles=True, include_recitals=True, include_annexes=True)
    units = _parse_legislative_markdown(md, article_granularity="point", **kwargs)
    assert [(u["paragraph_num"], u["point_letter"], u["text"]) for u in units if u["type"] == "article"] == [
        ("1", None, "A controller shall:"), ("1", "a", "check;"), ("1", "b", "verify."),
        ("2", None, "The remaining provisions apply."), (None, None, "- 1 . A single list item."),
    ]
    assert "- 1 . A controller" in _unit(_parse(md), "article", "1")["text"]


def test_replacement_text_is_not_renumbered_as_a_list():
    md = _regulation(
        "## Article 1", "The following text is inserted: ‘", "- 1 . First.", "2. Second.’",
    )
    units = _parse_legislative_markdown(
        md, article_granularity="point", include_articles=True, include_recitals=False, include_annexes=False,
    )
    assert len(units) == 1
    assert "- 1 . First." in units[0]["text"]


def test_broken_language_code_in_masthead_does_not_create_paragraph_23():
    for header in [
        "23 . U. 95\n[ EN\nOfficial Journal of the European Communities\nNo L 281/39",
        "No L 281 /44\nQn\n23 . 11 . 95\nOfficial Journal of the European Communities",
        "23 . 11 . 95\nNo L 281 /46\nEN\nOfficial Journal of the European Communities",
    ]:
        md = _regulation("Article 28", "1. The authorities shall", header, "be consulted.", "2. The second rule.")
        rows = _parse_legislative_markdown(
            md, article_granularity="paragraph", include_articles=True, include_recitals=False, include_annexes=False,
        )
        assert [row["paragraph_num"] for row in rows] == ["1", "2"]
        assert rows[0]["text"] == "The authorities shall be consulted."


def test_only_mastheads_at_page_boundaries_are_removed():
    from eurlex_builder.extractors.pdf import _strip_legacy_page_headers

    for page in [
        "23 . 11 . 95\nEN\nOfficial Journal of the European Communities",
        "23. An actual paragraph\nOfficial Journal of the European Communities\nNo L 281/39",
        "23 . 11 . 95\n2.\nOfficial Journal of the European Communities\nNo L 281/39",
        "A citation to\n88\nOfficial Journal of the European Communities",
    ]:
        text = f"An article.\n\n{page}\nMore text."
        assert _strip_legacy_page_headers(text) == text


def test_multiple_damaged_ocr_labels_require_complete_run_and_clean_anchors():
    labels = ["Article 44", "Articl ' 45", "Articl i 46", "Articl ? 47", "Articl ? 48", "Article 49"]
    text = _regulation(*(f"## {label}\n\nThe provision shall apply." for label in labels))
    assert _numbers(_parse(text), "article") == list(map(str, range(44, 50)))
    for damaged in (text.replace(" 47", " 48"), text.replace("## Articl i", "Articl i"),
                    text.replace("Article 49", "Article 50")):
        assert "45" not in _numbers(_parse(damaged), "article")


def test_ocr_five_and_spaced_citations_do_not_create_extra_articles():
    text = _regulation(
        "## Article 134", "Article 118 ( 1 ), (2) and (4) shall apply.",
        "## Article 13S", "The customs authorities shall act.",
        "## Article 136", "Article 147 ( 2) shall not apply.",
    )
    units = _parse(text)
    assert _numbers(units, "article") == ["134", "135", "136"]
    assert _unit(units, "article", "134")["text"].startswith("Article 118 ( 1 )")
    assert "135" not in _numbers(_parse(text.replace("Article 136", "Article 137")), "article")


def test_legacy_pdf_titles_end_before_the_next_article():
    source = _regulation(
        "## Article 5", "These requirements shall apply.", "SECTION", "1",
        "PRINCIPLES RELATING TO DATA QUALITY", "## Article 6", "Other terms apply.",
    )
    header = "Official Journal of the European Communities\n"
    assert _unit(_parse(header + source), "article", "5")["text"] == "These requirements shall apply."
    for uncertain in (source, header + source.replace("Article 6", "Article 8"),
                      header + source.replace("QUALITY", "quality.")):
        assert "PRINCIPLES" in _unit(_parse(uncertain), "article", "5")["text"]


def test_complete_procedural_notes_do_not_split_a_recital():
    references = [
        "(') OJ No C 277, .5 . II . 1990, p. 3 and OJ No C 311 , 27. 11 . 1992, p. 30.",
        "( 2 ) OJ No C 159, 17. 6. 1991 , p 38.",
        "(') Opinion of the European Parliament of 11 March 1992 (OJ No C 94, 13 . 4. 1992, p. 198 ), "
        "confirmed on 2 December 1993 ( OJ No C 342, 20. 12 . 1993, p. 30); Council common position "
        "of 20 February 1995 (OJ No C 93, 13 . 4. 1995, p. 1 ) and Decision of the European Parliament "
        "of 15 June 1995 ( OJ No C 166, 3 . 7. 1995).",
    ]
    text = _directive([
        "(3) Whereas in accordance with", *references, "Article 7a of the Treaty, free movement is ensured;",
    ])
    assert _unit(_parse(text), "recital", "3")["text"].endswith(
        "in accordance with Article 7a of the Treaty, free movement is ensured;",
    )
    changed = text.replace("confirmed on", "Member States must act on")
    assert "Member States must act" in _unit(_parse(changed), "recital", "3")["text"]


def test_standalone_ocr_point_label_inside_a_numbered_definition():
    md = _regulation(
        "Article 4", "For the purposes of this Code, the following definitions shall apply:",
        "(1) 'Goods' means listed products.", "(2) 'Use' means:", "(a)", "placing;", "(b) entry.",
        "(3) 'Procedure' means:", "(a )", "release;", "(b)", "transit.",
    )
    units = _parse_legislative_markdown(
        md, include_articles=True, include_recitals=False, include_annexes=False, article_granularity="point",
    )
    assert [(r["paragraph_num"], r["point_letter"], r["text"]) for r in units if r["point_letter"]] == [
        ("2", "a", "placing;"), ("2", "b", "entry."), ("3", "a", "release;"), ("3", "b", "transit."),
    ]


def test_legacy_pdf_subsection_needs_the_numbered_chapter_and_an_uppercase_title():
    text = _regulation(
        "Article 21", "These requirements shall apply.", "CHAPTER 2", "ORIGIN C'F GOODS",
        "Sect on 1", "Non-preferential origin", "Article 22", "Further rules shall apply.",
    )
    source = "Official Journal of the European Communities\n" + text
    assert _unit(_parse(source), "article", "21")["text"] == "These requirements shall apply."
    uncertain = source.replace("ORIGIN C'F GOODS", "The goods have a designated origin.")
    assert "designated origin" in _unit(_parse(uncertain), "article", "21")["text"]
