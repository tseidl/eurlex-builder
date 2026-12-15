"""Language and identity checks for optional structural recovery."""

from __future__ import annotations

from unittest.mock import Mock

import pytest

from eurlex_builder.config import Config
from eurlex_builder.extractors.html import HtmlExtractor
from eurlex_builder.pipeline import Pipeline, _translated_parse_is_better


def _unit(kind, number, **kwargs):
    return {"type": kind, "number": number, "text": "Provision", **kwargs}


@pytest.mark.parametrize("kind", ["article", "recital", "annex"])
def test_gain_in_one_structure_cannot_replace_or_reorder_other_ids(kind):
    source = [_unit(kind, "1"), _unit(kind, "2")]
    gain = [_unit("article" if kind == "recital" else "recital", "1")]
    assert _translated_parse_is_better(source, source + gain)
    assert not _translated_parse_is_better(source, [source[0], _unit(kind, "3")] + gain)
    assert not _translated_parse_is_better(source, source[::-1] + gain)


def test_translated_parse_must_keep_points_and_gain_real_structure():
    a = _unit("article", "1", paragraph_num="1", point_letter="a")
    b = _unit("article", "1", paragraph_num="1", point_letter="b")
    gain = _unit("recital", "1")
    assert _translated_parse_is_better([a, b], [gain, a, b])
    assert not _translated_parse_is_better([a, b], [gain, a])
    assert not _translated_parse_is_better([a, b], [gain, a, {**b, "text": ""}])
    assert not _translated_parse_is_better([gain, a], [gain, gain, a])
    assert not _translated_parse_is_better([a], [a, _unit("article", "85")])


@pytest.mark.parametrize("primary,original", [("eng", "fra"), ("fra", "eng"), ("fra", "fra")])
def test_original_language_checked_against_consolidation(primary, original):
    celex = "02016R0679-20160504"
    config = Config(data={"mode": "fixed", "celex_ids": [celex]})
    source = Mock()
    source.fetch_metadata.return_value = {"celex_id": celex, "document_type": "regulation"}
    source.fetch_content.side_effect = [
        (b'<html><body><div id="rct_1">Primary</div><div id="art_1">Law</div></body></html>',
         "html", primary),
        (b'<html><body><div id="rct_1">Original</div></body></html>', "html", original),
    ]
    source.fetch_relations.return_value = []
    pipeline = Pipeline(config, source, [HtmlExtractor()], None, None)
    result = pipeline._fetch_and_extract(celex, source)
    assert result["metadata"]["language"] == primary
    assert [u["text"] for u in result["units"]] == [
        "Original" if primary == original else "Primary", "Law",
    ]


def test_original_pdf_extractor_receives_actual_language_and_id():
    extractor = Mock()
    extractor.can_handle.return_value = True
    extractor.extract.return_value = [_unit("recital", "1")]
    source = Mock()
    source.fetch_content.return_value = (b"%PDF", "pdf", "spa")
    pipeline = Pipeline(None, source, [extractor], None, None)
    assert pipeline._fetch_original_recitals_with_source("01982D0809", source, language="spa")
    assert extractor.extract.call_args.args[0] == "31982D0809"
    assert extractor.extract.call_args.kwargs["language"] == "spa"


def test_improvement_cannot_drop_unnumbered_recitals():
    first = _unit("recital", None, title="I. THE FACTS")
    second = _unit("recital", None, title="II. LEGAL ASSESSMENT")
    assert not _translated_parse_is_better([first, second], [first, _unit("article", "1")])
