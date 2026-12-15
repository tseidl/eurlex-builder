"""Regressions for PDF preambles, cross-references and conservative layout recovery."""

from __future__ import annotations

import copy
import itertools
import json
import re
import sys
from collections import Counter
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from eurlex_builder.extractors import pdf
from eurlex_builder.extractors.pdf_layout import (
    _footnote_lines,
    prepare_pymupdf_structure,
)
from eurlex_builder.pipeline import Pipeline

FIXTURES = Path(__file__).parent / "fixtures" / "pdf"
PAGES = {p["id"]: p for p in json.loads((FIXTURES / "preamble-layout-pages.json").read_text())}
FIRST_PAGES = [p for p in PAGES.values() if p["celex_id"] == "32016R0679" and p["page"] == 1]


def parse(text: str, **options) -> list[dict]:
    """Request all structures unless a test selects a particular subset."""
    return pdf._parse_legislative_markdown(text, **{
        "include_recitals": True, "include_articles": True, "include_annexes": True, **options,
    })


@pytest.fixture
def fake_pdf(monkeypatch):
    """Replay saved public PDF geometry through the same API used by PyMuPDF."""
    class Page:
        def __init__(self, record):
            self.record = record
            self.rect = SimpleNamespace(width=record["width"], height=record["height"])

        def get_text(self, kind=None, **kwargs):
            return {"blocks": self.record["blocks"]} if kind == "dict" else self.record["raw_text"]

    class Document(list):
        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        @property
        def page_count(self):
            return len(self)

        def load_page(self, n):
            return self[n]

        def close(self):
            pass

    def install(records):
        monkeypatch.setitem(sys.modules, "pymupdf", SimpleNamespace(
            TEXTFLAGS_TEXT=195, open=lambda *a, **kw: Document(Page(p) for p in records),
        ))
        return "\n\n".join(p["raw_text"] for p in records if p["raw_text"])

    return install


@pytest.mark.parametrize("record", FIRST_PAGES, ids=lambda p: p["language"])
def test_official_first_page_recitals_exclude_small_citation_footnotes(fake_pdf, record):
    source = fake_pdf([record])
    text, changes = prepare_pymupdf_structure(b"%PDF-fixture", source, record["language"])
    units = parse(text, language=record["language"])
    assert [u["number"] for u in units if u["type"] == "recital"] == ["1", "2", "3"]
    assert changes == {"recital_footnotes": [1]}
    assert "95/46" in units[-1]["text"]  # The actual recital also cites legislation.
    assert "229" not in text  # The smaller-font OJ/JO/ABl/GU/PB/DO citation is a footnote.
    assert pdf.extract_pdf_full_text(b"%PDF-fixture") == source


@pytest.mark.parametrize("key", ["32016R0679-ita-p27", "32016R0679-nld-p30", "32019R2088-eng-p2"])
def test_footnotes_can_span_blocks_or_much_of_the_bottom_half(fake_pdf, key):
    page = PAGES[key]
    first = next(p for p in FIRST_PAGES if p["language"] == page["language"])
    source = fake_pdf([first, page])
    text, changes = prepare_pymupdf_structure(b"%PDF-fixture", source, page["language"])
    assert changes["recital_footnotes"] == [1, 2]
    second = text.split("\n\n", 1)[1]
    assert "(1) Regolamento (UE)" not in second
    assert "(1) Verordening (EU)" not in second
    assert "(4) Directive 2009/65/EC" not in second
    assert "recital_footnotes" in changes


def test_slightly_overlapping_footnote_boxes_on_pymupdf_128(fake_pdf):
    first = next(p for p in FIRST_PAGES if p["language"] == "eng")
    page = PAGES["32014L0065-eng-p2-pymupdf128"]
    source = fake_pdf([first, page])
    text, changes = prepare_pymupdf_structure(b"%PDF-fixture", source, "eng")
    assert changes["recital_footnotes"] == [1, 2]
    assert "( 1 ) Regulation (EU) No 600/2014" not in text
    assert "The limitation of the scope concerning commodity derivatives" in text
    assert "parties and trade repositories (OJ L 201" not in text


def test_spanish_columns_recover_recitals_and_correct_article_membership(fake_pdf):
    page = PAGES["31982D0809-spa-p1"]
    source = (FIXTURES / "31982D0809-spa.md").read_text()
    rest = source.removeprefix(page["raw_text"]).strip()
    assert fake_pdf([page, {**page, "raw_text": rest, "blocks": []}]) == source
    text, changes = prepare_pymupdf_structure(b"%PDF-fixture", source, "spa")
    assert changes == {"preamble_columns": [1]}
    assert Counter(text.split()) == Counter(source.split())
    units = parse(text, language="spa")
    assert [(u["type"], u["number"]) for u in units] == [
        ("recital", "1"), ("recital", "2"), ("article", "1"), ("article", "2"),
        ("annex", "I"), ("annex", "II"),
    ]
    assert units[0]["text"].startswith("Considerando que el Sexto Convenio")
    assert units[1]["text"].startswith("Considerando que es, pues, conveniente")
    assert units[2]["text"].startswith("Para el 30 de abril de 1982")
    assert "Visto" not in units[2]["text"]
    assert "Considerando" not in units[2]["text"]
    assert units[3]["text"].startswith("Se autoriza al Presidente del Consejo")
    old_annexes = [u for u in parse(source, language="spa") if u["type"] == "annex"]
    assert units[-2:] == old_annexes
    assert pdf.extract_pdf_full_text(b"%PDF-fixture") == source


CONTINUED = "31983D0142-eng-p1"
CONTINUED_ORDER = ("head", "left", "preamble", "operative", "notes")


def _text(line: dict) -> str:
    return "".join(span["text"] for span in line["spans"]).strip()


def _stream(page: dict) -> list[dict]:
    return [
        line for block in page["blocks"] if block["type"] == 0
        for line in block["lines"] if _text(line)
    ]


def _continued_parts(page: dict) -> dict[str, list[dict]]:
    """Split the real page geometry into title, column runs and bottom notes."""
    lines = _stream(page)
    body = [line for line in lines if line["bbox"][1] >= 250]
    return {
        "head": [line for line in lines if line["bbox"][1] < 250],
        "left": [line for line in body if line["bbox"][2] < 400 and line["bbox"][1] < 910],
        "preamble": [line for line in body if line["bbox"][0] > 400 and line["bbox"][1] < 600],
        "operative": [line for line in body if line["bbox"][0] > 400 and line["bbox"][1] >= 600],
        "notes": [line for line in body if line["bbox"][2] < 400 and line["bbox"][1] >= 910],
    }


def _restream(page: dict, lines: list[dict]) -> dict:
    """Keep the text layer consistent with a test-only geometry stream order."""
    return {**page, "raw_text": "\n".join(map(_text, lines)),
            "blocks": [{"type": 0, "lines": [line]} for line in lines]}


def test_right_column_recital_continuation_reads_complete_left_then_right(fake_pdf):
    page = PAGES[CONTINUED]
    source = fake_pdf([page])
    text, changes = prepare_pymupdf_structure(b"%PDF-fixture", source, "eng")
    assert changes == {"preamble_columns": [1]}
    lines = text.splitlines()
    # A permutation of the original lines: nothing lost, added, merged or edited.
    assert sorted(lines) == sorted(line.strip() for line in source.splitlines() if line.strip())
    assert Counter(text.split()) == Counter(source.split())
    assert text.count("­") == source.count("­")
    parts = _continued_parts(page)
    assert lines == [_text(line) for key in CONTINUED_ORDER for line in parts[key]]

    def at(fragment: str) -> int:
        return next(i for i, line in enumerate(lines) if fragment in line)

    anchors = [
        "COMMISSION DECISION", "THE COMMISSION OF THE EUROPEAN", "Whereas the Commission, pursuant",
        "Whereas the French Republic has requested", "Whereas, for the early years",
        "Whereas the Advisory Committee", "HAS ADOPTED THIS DECISION", "commemorating war dead",
        "OJ No L 94",
    ]
    assert [at(a) for a in anchors] == sorted(at(a) for a in anchors)
    assert at("expired on 31 December 1981 and the rele") + 1 == at("vant authorization need not")
    assert at("members of this Decision") + 1 == at("HAS ADOPTED THIS DECISION")
    # Fragments on jittering baselines keep their stream (reading) order.
    row = lines.index("Sixth")
    assert lines[row:row + 6] == ["Sixth", "Directive,", "authorizations", "should", "be", "granted"]
    assert at("points 2 and") + 1 == at("of Annex F, are approximate figures")
    assert lines[-len(parts["notes"]):] == [_text(line) for line in parts["notes"]]
    recitals = [u["text"] for u in parse(text) if u["type"] == "recital"]
    assert any(
        "Whereas the French Republic has requested" in r and "vant authorization need not" in r
        for r in recitals
    )
    assert pdf.extract_pdf_full_text(b"%PDF-fixture") == source


@pytest.mark.parametrize("variation", [
    "already_left_first", "central_body_line", "row_interleaved", "complete_left_column",
    "single_column", "wrong_language", "quoted",
])
def test_continued_columns_stay_quiet_without_clear_evidence(fake_pdf, variation):
    page = copy.deepcopy(PAGES[CONTINUED])
    parts = _continued_parts(page)
    language = "eng"
    if variation == "already_left_first":
        page = _restream(page, [line for key in CONTINUED_ORDER for line in parts[key]])
    elif variation == "central_body_line":
        parts["left"][11]["bbox"][2] = parts["preamble"][0]["bbox"][2]
    elif variation == "row_interleaved":
        rows = itertools.zip_longest(parts["left"], parts["preamble"] + parts["operative"])
        page = _restream(page, parts["head"] + [x for row in rows for x in row if x] + parts["notes"])
    elif variation == "complete_left_column":
        parts["left"][-1]["spans"][-1]["text"] += "."
        page = _restream(page, _stream(page))
    elif variation == "single_column":
        for line in _stream(page):
            line["bbox"] = [0, line["bbox"][1], page["width"], line["bbox"][3]]
    elif variation == "wrong_language":
        language = "spa"
    else:
        page["raw_text"] = "Replacement wording: ‘\n" + page["raw_text"] + "\n’."
        page["blocks"].insert(0, {"type": 0, "lines": [
            {"bbox": [50, 0, 530, 10], "spans": [{"text": "Replacement wording: ‘", "size": 10}]},
        ]})
        page["blocks"].append({"type": 0, "lines": [
            {"bbox": [50, 1000, 55, 1010], "spans": [{"text": "’.", "size": 10}]},
        ]})
    source = fake_pdf([page])
    assert prepare_pymupdf_structure(b"%PDF-fixture", source, language) == (source, {})


@pytest.mark.parametrize("variation", ["source_mismatch", "geometry_mismatch", "no_gutter", "wrong_language"])
def test_ambiguous_or_mismatched_layout_retains_original_text(fake_pdf, variation):
    page = copy.deepcopy(PAGES["31982D0809-spa-p1"])
    language = "spa"
    if variation == "geometry_mismatch":
        page["blocks"][0]["lines"][0]["spans"][0]["text"] += " extra"
    if variation == "no_gutter":
        for block in page["blocks"]:
            for line in block["lines"]:
                line["bbox"] = [0, line["bbox"][1], page["width"], line["bbox"][3]]
    if variation == "wrong_language":
        language = "eng"
    source = fake_pdf([page])
    if variation == "source_mismatch":
        source += "\nAdditional source text"
    assert prepare_pymupdf_structure(b"%PDF-fixture", source, language) == (source, {})


def test_failed_geometry_read_preserves_source(monkeypatch):
    monkeypatch.setitem(sys.modules, "pymupdf", SimpleNamespace(open=Mock(side_effect=RuntimeError)))
    assert prepare_pymupdf_structure(b"bad", "Original text", "eng") == ("Original text", {})


def test_floating_footnote_digits_do_not_start_extra_recitals(fake_pdf):
    source = fake_pdf([PAGES["32010R1095-eng-p1"], PAGES["32010R1095-eng-p2"]])
    text, changes = prepare_pymupdf_structure(b"%PDF-fixture", source, "eng")
    units = parse(text)
    assert [u["number"] for u in units] == list(map(str, range(1, 11)))
    assert changes == {"recital_footnotes": [1, 2]}
    assert "establishing a European single rule book" in units[4]["text"]
    assert pdf.extract_pdf_full_text(b"%PDF-fixture") == source


@pytest.mark.parametrize("label,size,expected_removed", [("1", 6, True), ("1", 10, False), ("2", 6, False)])
def test_floating_marker_requires_small_digit_and_matching_footnote(label, size, expected_removed):
    lines = [
        {"text": "The preceding substantive body continues.", "bbox": [60, 500, 540, 520], "size": 10, "block": 0},
        {"text": "(1) OJ L 1, p. 2.", "bbox": [60, 750, 540, 760], "size": 8, "block": 1},
        {"text": f"({label})", "bbox": [100, 500, 107, 510], "size": 10, "number_size": size, "block": 2},
    ]
    assert (2 in _footnote_lines(lines, 10, 800)) == expected_removed


@pytest.mark.parametrize("variation", ["body_font", "not_at_bottom", "no_citation", "no_number", "title_dominates"])
def test_footnote_guards_preserve_ordinary_preamble_text(variation):
    lines = [
        {"text": "The preceding substantive text is retained.", "bbox": [60, 600, 540, 620], "size": 10, "block": 0},
        {"text": "(1) Directive 1/2020 (OJ L 1, p. 2).", "bbox": [60, 750, 540, 760], "size": 8, "block": 1},
    ]
    body_size = 10
    if variation == "body_font":
        lines[1]["size"] = 10
    elif variation == "not_at_bottom":
        lines[1]["bbox"] = [60, 640, 540, 650]
    elif variation == "no_citation":
        lines[1]["text"] = "(1) A substantive numbered reason without a citation."
    elif variation == "no_number":
        lines[1]["text"] = "A substantive reason citing OJ L 1, p. 2."
    else:
        body_size = 20
        lines[1]["size"] = 10
    assert _footnote_lines(lines, body_size, 800) == set()


def test_layout_cleanup_does_not_apply_to_operative_or_annex_pages(fake_pdf):
    first = PAGES["31982D0809-spa-p1"]
    subsequent = PAGES["32016R0679-spa-p1"]
    source = fake_pdf([first, subsequent])
    text, changes = prepare_pymupdf_structure(b"%PDF-fixture", source, "spa")
    assert changes == {"preamble_columns": [1]}
    assert text.split("\n\n", 1)[1] == subsequent["raw_text"]


@pytest.mark.parametrize("flags", list(itertools.product([False, True], repeat=3)))
def test_timeout_integration_keeps_raw_text_and_records_layout_provenance(fake_pdf, monkeypatch, flags):
    page = PAGES["31982D0809-spa-p1"]
    source = fake_pdf([page])
    worker = Mock()
    worker.convert.return_value = pdf._DoclingResult(failure_reason="timeout")
    monkeypatch.setattr(pdf, "_get_docling_worker", lambda: worker)
    meta = {}
    recitals, articles, annexes = flags
    units = pdf.PdfExtractor().extract(
        "31982D0809", b"%PDF-fixture", language="spa", out_metadata=meta,
        include_recitals=recitals, include_articles=articles, include_annexes=annexes,
    )
    assert Counter(u["type"] for u in units) == {
        k: v for k, v in [("recital", 2 if recitals else 0), ("article", 2 if articles else 0)] if v
    }
    assert meta.get("pdf_layout_changes", {}) == ({"preamble_columns": [1]} if units else {})
    metadata = {"content_source": "cellar_pdf_spa"}
    Pipeline._apply_pdf_provenance(metadata, meta)
    assert metadata["content_source"] == "cellar_pdf_spa__pymupdf_timeout" + (
        "__preamble_columns" if units else ""
    )
    assert pdf.extract_pdf_full_text(b"%PDF-fixture") == source


def test_docling_markdown_does_not_receive_pymupdf_geometry_repair(monkeypatch):
    def markdown(*args, out_metadata):
        out_metadata.update(pdf_backend="docling")
        return "Whereas:\n(1) The genuine reason.\nHAS ADOPTED THIS DECISION:\nArticle 1\nThe rule."

    monkeypatch.setattr(pdf, "extract_pdf_markdown", markdown)
    repair = Mock(side_effect=AssertionError("Geometry belongs only to the raw text fallback"))
    monkeypatch.setattr(pdf, "prepare_pymupdf_structure", repair)
    assert len(pdf.PdfExtractor().extract("TEST", b"%PDF-fixture")) == 2
    repair.assert_not_called()


def test_body_fallback_retains_original_text_after_layout_cleanup(fake_pdf, monkeypatch):
    source = fake_pdf([PAGES["31982D0809-spa-p1"]])
    worker = Mock()
    worker.convert.return_value = pdf._DoclingResult(failure_reason="timeout")
    monkeypatch.setattr(pdf, "_get_docling_worker", lambda: worker)
    monkeypatch.setattr(pdf, "_parse_legislative_markdown", lambda *a, **kw: [])
    meta = {}
    units = pdf.PdfExtractor().extract("TEST", b"%PDF-fixture", language="spa", out_metadata=meta)
    assert units == [{"type": "body", "number": None, "title": None, "text": source}]
    assert meta["markdown"] == source
    assert "pdf_layout_changes" not in meta


def test_quoted_legislative_text_is_not_a_column_repair_anchor(fake_pdf):
    page = copy.deepcopy(PAGES["31982D0809-spa-p1"])
    page["raw_text"] = "Replacement wording: ‘\n" + page["raw_text"] + "\n’."
    page["blocks"].insert(0, {"type": 0, "lines": [
        {"bbox": [50, 0, 530, 10], "spans": [{"text": "Replacement wording: ‘", "size": 10}]},
    ]})
    page["blocks"].append({"type": 0, "lines": [
        {"bbox": [50, 800, 55, 810], "spans": [{"text": "’.", "size": 10}]},
    ]})
    source = fake_pdf([page])
    assert prepare_pymupdf_structure(b"%PDF-fixture", source, "spa") == (source, {})


@pytest.mark.parametrize("reference", ["Article 263 TFEU.", "Article 267 TFEU as interpreted by the Court."])
def test_preamble_cross_references_cannot_end_recitals(reference):
    text = f"Whereas:\n(143) A remedy is available under\n{reference}\n(144) The next reason.\nHAS ADOPTED THIS REGULATION:\nArticle 1\nThe rule."
    units = parse(text)
    assert [(u["type"], u["number"]) for u in units] == [("recital", "143"), ("recital", "144"), ("article", "1")]
    assert reference in units[0]["text"]


@pytest.mark.parametrize("reference,number", [("Article 51;", "51"), ("Article 2;", "2"), ("Article 2.", "2"), ("Article 39 by providing resources.", "39"), ("Article 16 concerning guidelines.", "16"), ("Article 5 thereof, shall apply.", "5")])
def test_wrapped_references_remain_in_their_enclosing_article(reference, number):
    text = f"HAS ADOPTED THIS REGULATION:\nArticle 1\nThe measure is specified in\n{reference}\nArticle 2\nThe second rule."
    units = parse(text)
    assert [u["number"] for u in units] == ["1", "2"]
    assert reference in units[0]["text"]


@pytest.mark.parametrize("formula", ["", "HAS\nADOPTED THIS DECISION:\n", "Has adopted this decision:\n"])
def test_genuine_standalone_articles_survive_missing_or_wrapped_formula(formula):
    units = parse(f"Whereas the first reason;\n{formula}Article 1.\nThe first rule.\nArticle 2\nThe second rule.")
    assert [u["number"] for u in units if u["type"] == "article"] == ["1", "2"]


def test_next_article_survives_incomplete_preceding_line():
    units = parse("Article 1\nAn OCR-truncated body ends in\nArticle 2\nThe second rule.")
    assert [u["number"] for u in units] == ["1", "2"]


@pytest.mark.parametrize("prose", ["the Union whereby they have adopted and are applying", "have adopted and are applying"])
def test_ordinary_adoption_prose_cannot_end_recitals(prose):
    text = f"Whereas:\n(44) The reason concerns\n{prose}\nUnion law.\n(45) The next complete reason.\nHAVE ADOPTED THIS REGULATION:\nArticle 1\nThe rule."
    units = parse(text)
    assert [(u["type"], u["number"]) for u in units] == [("recital", "44"), ("recital", "45"), ("article", "1")]
    assert prose in units[0]["text"]


@pytest.mark.parametrize("record", FIRST_PAGES, ids=lambda p: p["language"])
def test_native_recital_gaps_and_restarts_are_preserved(record):
    markers = {
        "eng": "Whereas:", "fra": "considérant ce qui suit:", "deu": "in Erwägung nachstehender Gründe:",
        "ita": "considerando quanto segue:", "nld": "Overwegende hetgeen volgt:", "spa": "Considerando lo siguiente:",
    }
    units = parse(markers[record["language"]] + "\n(7) First complete reason.\n(9) Second complete reason.\n(7) Restarted complete reason.", language=record["language"])
    assert [u["number"] for u in units] == ["7", "9", "7"]


def test_wrapped_unnumbered_whereas_does_not_discard_following_recitals():
    units = parse("Whereas the first complete reason;\nWhereas\nall decisions require review;\nWhereas the third complete reason;\nHAS ADOPTED THIS DECISION:\nArticle 1\nThe rule.")
    recitals = [u for u in units if u["type"] == "recital"]
    assert [u["number"] for u in recitals] == ["1", "2", "3"]
    assert recitals[1]["text"] == "Whereas all decisions require review;"


def test_spaced_numbered_whereas_keeps_its_explicit_identifier_and_words():
    units = parse("( 4 )\nWhereas the fourth reason;\n(1 )\nWhereas\nthe first reason;\n( 2)\nWhereas the second reason;\nHAVE ADOPTED THIS DIRECTIVE:\nArticle 1\nThe rule.")
    recitals = [u for u in units if u["type"] == "recital"]
    assert [u["number"] for u in recitals] == ["4", "1", "2"]
    assert recitals[1]["text"] == "(1) Whereas the first reason;"


def test_spaced_number_without_whereas_is_not_promoted_to_a_recital():
    units = parse("Having regard to the Treaty;\n( 1 )\nA citation without a recital opener.\nHAS ADOPTED THIS DECISION:\nArticle 1\nThe rule.")
    assert [(u["type"], u["number"]) for u in units] == [("article", "1")]


def test_isolated_ocr_letter_does_not_hide_final_article_after_quoted_amendment():
    units = parse("HAS ADOPTED THIS REGULATION:\nArticle 1\nThe following Article 2a is inserted:\n'Article 2a\nThe quoted amendment applies.'\nArticle 2\nl\nThis Regulation shall enter into force tomorrow.")
    assert [u["number"] for u in units] == ["1", "2"]
    assert "Article 2a" in units[0]["text"]
    assert units[1]["text"] == "l This Regulation shall enter into force tomorrow."


def test_isolated_letter_before_reference_continuation_does_not_create_article():
    units = parse("Article 1\nThe rule applies under\nArticle 2\nl\nof the preceding regulation.")
    assert [u["number"] for u in units] == ["1"]
    assert "Article 2" in units[0]["text"]


def test_correlation_table_annex_references_stay_inside_the_table():
    text = "Article 1\nThe rule.\nDone at Brussels, 1 January 2020.\nANNEX I\nThe first attachment.\nANNEX III\nCORRELATION TABLE\nArticle 76\nArticle 81\nAnnex I\nArticle 76(1), point (a)\nAnnex II\nAnnex I and Annex II\nAnnex VI\nAnnex II\n—\nAnnex III\nEN"
    units = parse(text)
    annexes = [u for u in units if u["type"] == "annex"]
    assert [u["number"] for u in annexes] == ["I", "III"]
    assert annexes[-1]["text"] == " ".join(text.split("ANNEX III\n", 1)[1].splitlines())


@pytest.mark.parametrize("heading", ["ANNEX III", "## Annex III", "Annex III"])
def test_genuine_annex_after_a_correlation_table_still_starts_a_unit(heading):
    units = parse(f"Article 1\nThe rule.\nDone at Brussels, 1 January 2020.\nANNEX II\nCorrelation table\nArticle 1\nArticle 2\n{heading}\nSupplementary technical requirements apply.")
    assert [u["number"] for u in units if u["type"] == "annex"] == ["II", "III"]


def test_annex_reference_guard_requires_an_explicit_correlation_table():
    units = parse("Article 1\nThe rule.\nDone at Brussels, 1 January 2020.\nANNEX I\nThe first attachment.\nAnnex II\nArticle 1\nAn attached legal instrument.")
    assert [u["number"] for u in units if u["type"] == "annex"] == ["I", "II"]


def test_attached_article_after_correlation_table_is_not_a_table_row():
    units = parse("Article 1\nThe rule.\nDone at Brussels, 1 January 2020.\nANNEX II\nCorrelation table\nArticle 1\nArticle 2\nAnnex III\nArticle 1\nAn attached legal instrument starts here.")
    assert [u["number"] for u in units if u["type"] == "annex"] == ["II", "III"]


def test_final_correlation_cells_before_page_footer_do_not_split_annex():
    units = parse("Article 1\nThe rule.\nDone at Brussels, 1 January 2020.\nANNEX IV\nCorrelation table\nArticle 1\nArticle 2\nAnnex I\nAnnex I\nAnnex II\nAnnex II\nEN")
    annexes = [u for u in units if u["type"] == "annex"]
    assert [u["number"] for u in annexes] == ["IV"]
    assert annexes[0]["text"].endswith("Annex I Annex I Annex II Annex II EN")


def test_next_outer_annex_before_footer_is_retained():
    units = parse("Article 1\nThe rule.\nDone at Brussels, 1 January 2020.\nANNEX II\nCorrelation table\nArticle 1\nArticle 2\nAnnex III\nArticle 1\nEN\nSubstantive content on the next page.")
    assert [u["number"] for u in units if u["type"] == "annex"] == ["II", "III"]


@pytest.mark.parametrize("formula", ["HAS ADOPTED THIS\nREGULATION:", "HAS ADOPTED THIS FRAMEWORK DECISION:", "HAS ADOPTED THE FOLLOWING REGULATION:", "Has adopted this guideline:"])
def test_wrapped_and_alternative_act_formulae_do_not_leak_into_recitals(formula):
    units = parse(f"Whereas:\n(1) The substantive reason.\n{formula}\nArticle 1\nThe rule.")
    assert units[0]["text"] == "(1) The substantive reason."
    assert [u["number"] for u in units if u["type"] == "article"] == ["1"]


@pytest.mark.parametrize("next_text", ["Whereas the complete reason is stated here.", "The complete reason is stated here."])
def test_small_recital_label_is_not_mistaken_for_a_footnote_anchor(next_text):
    lines = [
        {"text": "The preceding substantive body continues.", "bbox": [60, 480, 540, 490], "size": 10, "block": 0},
        {"text": "(1)", "bbox": [60, 500, 70, 510], "size": 6, "number_size": 6, "block": 1},
        {"text": next_text, "bbox": [90, 500, 540, 520], "size": 10, "block": 1},
        {"text": "(1) OJ L 1, p. 2.", "bbox": [60, 750, 540, 760], "size": 8, "block": 2},
    ]
    assert _footnote_lines(lines, 10, 800, re.compile(r"^Whereas\b")) == {3}


def test_annex_after_correlation_table_survives_page_header_and_numbering_gap():
    units = parse("Article 1\nThe rule.\nDone at Brussels, 1 January 2020.\nANNEX II\nCorrelation table\nArticle 1\nArticle 2\nAnnex IV\nEN\nL 351/32\nOfficial Journal of the European Union\n20.12.2012\nArticle 1\nSubstantive content on the next page.")
    assert [u["number"] for u in units if u["type"] == "annex"] == ["II", "IV"]


@pytest.mark.parametrize("articles", [True, False])
@pytest.mark.parametrize("variant", ["confirmed", "missing", "different_digit", "changed_context"])
def test_docling_merged_recital_requires_same_pdf_continuation(fake_pdf, monkeypatch, articles, variant):
    source = fake_pdf([PAGES[CONTINUED]])
    layer, _ = prepare_pymupdf_structure(b"%PDF-fixture", source, "eng")
    expected = [u for u in parse(layer) if u["type"] == "recital"]
    first, second, third, fourth = [u["text"] for u in expected]
    split = second.index("vant authorization")
    displaced = second[split:]
    if variant == "missing":
        displaced = ""
    if variant == "different_digit":
        displaced = displaced.replace("28", "29")
    if variant == "changed_context":
        first += " Additional text."
    md = "\n\n".join([
        "Having regard to the Treaty, " + displaced, first, second[:split] + third, fourth,
        "HAS ADOPTED THIS DECISION:", "## Article 1", "Docling article text.",
        "## ANNEX I", "Docling annex text.",
    ])

    def convert(*args, out_metadata):
        out_metadata.update(pdf_backend="docling", markdown=md, pdf_text_layer=source)
        return md

    monkeypatch.setattr(pdf, "extract_pdf_markdown", convert)
    meta = {}
    actual = pdf.PdfExtractor().extract(
        "31983D0142", b"%PDF-fixture", out_metadata=meta, include_articles=articles,
    )
    assert meta["markdown"] == md and meta["pdf_text_layer"] == source
    assert actual[-1]["text"] == "Docling annex text."
    assert [u["text"] for u in actual if u["type"] == "article"] == (
        ["Docling article text."] if articles else []
    )
    if variant == "confirmed":
        assert [u["text"] for u in actual if u["type"] == "recital"] == [
            pdf._clean_pdf_artifacts(u["text"]) for u in expected
        ]
        assert meta["pdf_layout_changes"] == {"preamble_columns": [1]}
        work = {"content_source": "cellar_pdf_eng"}
        Pipeline._apply_pdf_provenance(work, meta)
        assert work["content_source"] == "cellar_pdf_eng__pymupdf_recitals"
    else:
        assert len([u for u in actual if u["type"] == "recital"]) == 3
        assert "pdf_representation_repair" not in meta
        assert "pdf_layout_changes" not in meta


@pytest.mark.parametrize("header", [
    "88\nOfficial Journal of the European Communities",
    "Official Journal of the European Communities\n89",
    "23 . 11 . 95\n1 EN\nI\nOfficial Journal of the European Communities\nNo L 281/37",
])
def test_older_headers_do_not_interrupt_recital_prose(header):
    units = parse(f"Whereas the provisions under\n\n{header}\nwhich the Commission acts apply;")
    assert units[0]["text"] == "Whereas the provisions under which the Commission acts apply;"


def test_1962_unnumbered_recitals_span_the_gutter(fake_pdf):
    page, _ = json.loads((FIXTURES / "english-columns.json").read_text())
    source = fake_pdf([page])
    view, changes = prepare_pymupdf_structure(b"%PDF-fixture", source, "eng")
    assert changes == {"preamble_columns": [1]}
    assert Counter(view.split()) == Counter(source.split())
    recitals = parse(view)
    assert [r["number"] for r in recitals] == list(map(str, range(1, 13)))
    assert recitals[5]["text"].startswith("Whereas it may be in the interest of undertakings")
    assert "know whether any agreements" in recitals[5]["text"]
    assert recitals[6]["text"].startswith("Whereas, in order to secure uniform application")
    assert recitals[-1]["text"].endswith("unlimited jurisdiction in respect of decisions under")


@pytest.mark.parametrize("backend", ["pymupdf", "docling"])
def test_1995_page_with_recitals_and_articles_reads_each_band_separately(fake_pdf, monkeypatch, backend):
    _, page = json.loads((FIXTURES / "english-columns.json").read_text())
    source = fake_pdf([page])

    def convert(*args, out_metadata):
        text = source if backend == "pymupdf" else page["markdown"]
        out_metadata.update(pdf_backend=backend, markdown=text, pdf_text_layer=source)
        return text

    monkeypatch.setattr(pdf, "extract_pdf_markdown", convert)
    meta = {}
    actual = pdf.PdfExtractor().extract(
        "31995L0046", b"%PDF-fixture", article_granularity="point", out_metadata=meta,
    )
    assert [u["number"] for u in actual if u["type"] == "recital"] == ["70", "71", "72"]
    assert "performance of a contract concluded" in actual[0]["text"]
    assert actual[1]["text"].lstrip("- ").startswith("(71) Whereas")
    assert [u["point_letter"] for u in actual if u.get("point_letter")] == list("abcde")
    processing = [u for u in actual if "means, such as collection" in u["text"]]
    assert [(u["number"], u["point_letter"]) for u in processing] == [("2", "b")]
    assert meta["pdf_text_layer"] == source
    if backend == "docling":
        assert meta["pdf_representation_repair"] == "pymupdf_columns"
        assert Counter(meta["markdown"].splitlines()) == Counter(page["markdown"].splitlines())
    else:
        assert meta["pdf_layout_changes"] == {"preamble_columns": [1], "operative_columns": [1]}
        assert Counter(meta["markdown"].split()) == Counter(source.split())


def _legacy_pages(celex: str) -> list[dict]:
    """Replay the OCR line boxes without depending on fonts or block grouping."""
    records = json.loads((FIXTURES / "legacy-columns.json").read_text())
    pages = []
    for page in records[celex]["pages"].values():
        lines = [
            {"bbox": box, "spans": [{"text": text, "size": 10}]}
            for *box, text in page["lines"]
        ]
        pages.append({
            "width": page["width"], "height": page["height"],
            "raw_text": "\n".join(line[-1] for line in page["lines"]),
            "blocks": [{"type": 0, "lines": lines}],
        })
    return pages


def _legacy_units(fake_pdf, monkeypatch, celex):
    source = fake_pdf(_legacy_pages(celex))
    meta = {"pdf_backend": "pymupdf", "markdown": source}
    monkeypatch.setattr(pdf, "extract_pdf_markdown", lambda *a, **kw: source)
    units = pdf.PdfExtractor().extract(celex, b"%PDF-fixture", out_metadata=meta)
    assert Counter(filter(None, source.splitlines())) == Counter(filter(None, meta["markdown"].splitlines()))
    assert meta["pdf_layout_changes"]["preamble_columns"] == [1]
    articles = {u["number"]: u["text"] for u in units if u["type"] == "article"}
    assert len(articles) == sum(u["type"] == "article" for u in units)
    return [u["text"] for u in units if u["type"] == "recital"], articles, meta


def test_1987_last_article_before_signature_and_annex(fake_pdf, monkeypatch):
    recitals, articles, meta = _legacy_units(fake_pdf, monkeypatch, "31987L0601")
    assert len(recitals) == 8
    assert recitals[0].startswith("Whereas more flexible procedures")
    assert recitals[3].startswith("Whereas, by virtue of Article 189")
    assert list(articles) == list(map(str, range(1, 14)))
    assert articles["11"].endswith("which they adopt for the application of this Directive.")
    assert articles["12"].endswith("submitted by 1 November 1989 .")
    assert articles["13"] == "This Directive is addressed to the Member States."
    assert meta["pdf_layout_changes"]["operative_columns"] == [2, 3, 4, 5]


def test_1991_preamble_and_wrapped_reference_before_article_10(fake_pdf, monkeypatch):
    recitals, articles, _ = _legacy_units(fake_pdf, monkeypatch, "31991L0629")
    assert len(recitals) == 7
    assert recitals[6].endswith("complete this task successfully,")
    assert "Whereas" not in articles["2"]
    assert list(articles) == list(map(str, range(1, 13)))
    assert articles["9"].endswith("procedure laid down in Article 10 .")
    assert articles["10"].endswith("decided against the measures by a simple majority.")


def test_customs_code_definitions_titles_and_final_amendment(fake_pdf, monkeypatch):
    recitals, articles, meta = _legacy_units(fake_pdf, monkeypatch, "31992R2913")
    assert len(recitals) == 8
    assert "implementation of common agricultural" in recitals[2]
    assert list(articles)[:8] == list(map(str, range(54, 62)))
    assert articles["59"].endswith("the customs declaration is invalidated.")
    assert "products of sea-fishing" in articles["188"]
    assert list(articles)[-2:] == ["252", "253"]
    assert articles["252"].endswith("(c) Articles 7 and 11 are hereby repealed.")
    assert articles["253"].startswith("This Regulation shall enter into force")
    assert meta["pdf_layout_changes"]["final_amendment"] == [5]
    view = meta["markdown"]
    assert view.index("'Import duties' means") < view.index("'Export duties' means")


@pytest.mark.parametrize("damage", ["signature", "point", "binding", "entry", "open"])
def test_unclosed_quote_needs_independent_proof_of_commencement(fake_pdf, damage):
    pages = _legacy_pages("31992R2913")
    last = pages[-1]
    original = {
        "signature": "Done at", "point": "(c)", "binding": "This Regulation shall be binding",
        "entry": "This Regulation shall enter", "open": "'(a)",
    }[damage]
    for line in last["blocks"][0]["lines"]:
        span = line["spans"][0]
        span["text"] = span["text"].replace(original, "'(x)" if damage == "open" else "other")
    last["raw_text"] = last["raw_text"].replace(original, "'(x)" if damage == "open" else "other")
    source = fake_pdf(pages)
    view, changes = prepare_pymupdf_structure(b"%PDF-fixture", source, "eng")
    assert view.endswith(last["raw_text"])
    assert "final_amendment" not in changes
