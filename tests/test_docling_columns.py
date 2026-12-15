"""Cross-check displaced Docling passages against verified two-column pages."""

from __future__ import annotations

from collections import Counter

import pytest

from eurlex_builder.extractors import pdf
from eurlex_builder.extractors.pdf_headings import repair_docling_columns
from eurlex_builder.pipeline import Pipeline

BEFORE = "## FINAL PROVISIONS"
HEADING = "## Article 32"
FIRST = "- 1 . Member States shall bring the relevant laws into force."
SECOND = "2. The general transition period shall be three years."
MOVED = "By way of derogation from the preceding subparagraph, the transition period for existing records shall be 12 years."
AFTER = "3. Member States may provide for additional safeguards."
DISPLACED = [BEFORE, MOVED, HEADING, FIRST, SECOND, AFTER]
PRINTED = [BEFORE, HEADING, FIRST, SECOND, MOVED, AFTER]


def test_displaced_provision_goes_after_second_paragraph_before_splitting(monkeypatch):
    intro = "- ( 1 ) Whereas certain rules apply;\nHAVE ADOPTED THIS DIRECTIVE:\n## Article 31\nThe Committee.\n"
    md = intro + "\n\n".join(DISPLACED)
    text_layer = "Unordered, unchanged PDF text layer"

    def convert(*args, out_metadata):
        out_metadata.update(pdf_backend="docling", markdown=md, pdf_text_layer=text_layer)
        return md

    def geometry(raw, source, language, *, column_pages):
        assert source == text_layer and language == "eng"
        page = "\n".join(PRINTED).replace("## ", "").replace("- ", "")
        column_pages[19] = page
        return page, {"operative_columns": [19]}

    monkeypatch.setattr(pdf, "extract_pdf_markdown", convert)
    monkeypatch.setattr(pdf, "prepare_pymupdf_structure", geometry)
    meta = {}
    units = pdf.PdfExtractor().extract(
        "TEST", b"%PDF-fixture", article_granularity="paragraph", out_metadata=meta,
    )
    assert [(u["number"], u["paragraph_num"]) for u in units if MOVED in u["text"]] == [("32", "2")]
    assert meta["markdown"] == intro + "\n\n".join(PRINTED)
    assert Counter(meta["markdown"].splitlines()) == Counter(md.splitlines())
    assert meta["pdf_text_layer"] == text_layer
    assert meta["pdf_layout_changes"] == {"docling_columns": [19]}
    work = {"content_source": "cellar_pdf_eng"}
    Pipeline._apply_pdf_provenance(work, meta)
    assert work["content_source"] == "cellar_pdf_eng__pymupdf_columns"


def test_recover_delayed_recital_before_its_continuation():
    start = "(69) Whereas a transition period is necessary;"
    ending = "the contract concluded before the entry into force of those rules;"
    next_recital = "- ( 71 ) Whereas further safeguards are necessary;"
    delayed = "- ( 70 ) Whereas it is not necessary for the data subject to give consent again to the performance of"
    last = "- ( 72 ) Whereas the final reason applies,"
    source = "\n".join([start, delayed, ending, next_recital, last])
    md = "\n".join([start, ending, next_recital, delayed, last])
    assert repair_docling_columns(md, {8: source}) == (source, [8])
    assert repair_docling_columns(source, {8: source}) == (source, [])


@pytest.mark.parametrize("variant", [
    "no_geometry", "changed_digit", "changed_context", "repeated", "annex", "quoted",
    "after_signature", "table", "no_heading", "truncated_reference",
])
def test_ambiguous_movement_keeps_docling_lines_verbatim(variant):
    md = "\n".join(DISPLACED)
    source = "\n".join(PRINTED)
    if variant == "changed_digit":
        source = source.replace("12 years", "10 years")
    elif variant == "changed_context":
        source = source.replace("three years", "five years")
    elif variant == "repeated":
        source += "\n" + MOVED
    elif variant == "annex":
        md = "## ANNEX I\n" + md
    elif variant == "quoted":
        md = "The following provisions are inserted: ‘\n" + md + "\n’."
    elif variant == "after_signature":
        md = "Done at Brussels, 20 May 1991.\n" + md
    elif variant == "table":
        md, source = (s.replace(FIRST, "| " + FIRST + " |") for s in (md, source))
    elif variant == "no_heading":
        md, source = (s.replace(HEADING, "Inside the passage") for s in (md, source))
    elif variant == "truncated_reference":
        source = source.removesuffix(AFTER)
    pages = {} if variant == "no_geometry" else {19: source}
    assert repair_docling_columns(md, pages) == (md, [])


def _inverted_page() -> tuple[list[str], list[str]]:
    first = [
        "## TITLE IV", "## CUSTOMS PROCEDURES", "## Article 1",
        "Goods may be assigned a customs-approved treatment.",
        "## Article 2", "1. A customs declaration is required.",
    ]
    second = [
        "2. The goods shall be subject to customs supervision.",
        "## Article 3", "Member States shall determine the applicable rules.",
        "## Article 4", "The declaration shall be made in writing.",
    ]
    return second + first, first + second


@pytest.mark.parametrize("include_articles", [True, False])
def test_docling_page_corroboration_before_filtering(monkeypatch, include_articles):
    unordered, printed = _inverted_page()
    md = "\n\n".join(["Whereas special provisions are necessary,", *unordered])
    layer = "Official Journal of the European Communities\n" + md

    def convert(*args, out_metadata):
        out_metadata.update(pdf_backend="docling", markdown=md, pdf_text_layer=layer)
        return md

    def geometry(*args, column_pages):
        column_pages[15] = "\n".join(printed).replace("## ", "")
        return layer, {"operative_columns": [15]}

    monkeypatch.setattr(pdf, "extract_pdf_markdown", convert)
    monkeypatch.setattr(pdf, "prepare_pymupdf_structure", geometry)
    metadata = {}
    units = pdf.PdfExtractor().extract(
        "TEST", b"%PDF-fixture", include_articles=include_articles, out_metadata=metadata,
    )
    assert metadata["pdf_layout_changes"] == {"docling_columns": [15]}
    assert metadata["pdf_text_layer"] == layer
    assert Counter(metadata["markdown"].splitlines()) == Counter(md.splitlines())
    assert units[0]["text"] == "Whereas special provisions are necessary,"
    if include_articles:
        assert [x["number"] for x in units[1:]] == ["1", "2", "3", "4"]
        assert units[2]["text"].endswith("subject to customs supervision.")
    else:
        assert len(units) == 1


@pytest.mark.parametrize("variant", ["missing", "digit", "ambiguous", "quoted", "signed", "table", "gap"])
def test_docling_page_declines_unverified_permutation(variant):
    converted, printed = _inverted_page()
    if variant == "missing":
        printed.pop(8)
    if variant == "digit":
        printed[6] = printed[6].replace("2.", "3.")
    if variant == "ambiguous":
        converted.insert(1, converted[0])
        printed.insert(6, printed[6])
    if variant == "quoted":
        converted = ["The following shall be inserted: ‘", *converted, "’."]
    if variant == "signed":
        converted.insert(0, "Done at Brussels, 20 May 1991.")
    if variant == "table":
        printed[6] = converted[0] = "| A table row |"
    if variant == "gap":
        printed[-2] = converted[3] = "## Article 62"
    md = "\n".join(converted)
    source = "\n".join(printed).replace("## ", "")
    assert pdf.repair_docling_pages(md, {15: source}) == (md, [])


def test_displaced_recital_must_be_present_in_full_in_citations():
    missing = "Whereas common rules on the approval of fares must apply across the territory of all Member States;"
    first = "Whereas the first principle shall apply;"
    last = "Whereas the last principle shall also apply,"
    formula = "HAS ADOPTED THIS DIRECTIVE:"
    layer = "\n".join([first, missing, last, formula])
    md = "\n".join(["Having regard to the Treaty, " + missing, first, last, formula])
    old = pdf._parse_legislative_markdown(
        md, include_articles=False, include_annexes=False, include_recitals=True,
    )
    recovered = pdf._recover_merged_recital(old, md, layer)
    assert recovered and [r["text"] for r in recovered] == [first, missing, last]
    assert pdf._recover_merged_recital(old, md.replace("fares", "taxes"), layer) is None
