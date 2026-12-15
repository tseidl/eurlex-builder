"""Regression cases adapted from the Cellar XHTML of recent amending acts."""

from __future__ import annotations

import pytest

from eurlex_builder.extractors.html import HtmlExtractor


def _extract(body: str, granularity: str = "article", **options) -> list[dict]:
    raw = f'<html xmlns="http://www.w3.org/1999/xhtml"><body>{body}</body></html>'
    return HtmlExtractor().extract(
        "32026R0330", raw.encode(), article_granularity=granularity, **options,
    )


@pytest.mark.parametrize("include_annexes", [False, True])
@pytest.mark.parametrize("granularity", ["article", "paragraph", "point"])
def test_annex_articles_stay_within_annex(include_annexes, granularity):
    # 32026R0562 and 32026D0070 have numbered headings inside anx_* containers.
    units = _extract("""
      <div id="art_1"><p class="oj-ti-art">Article 1</p><p>Main act.</p></div>
      <div id="anx_I">
        <p class="oj-doc-ti">ANNEX I</p>
        <div id="001"><p class="oj-ti-art">Article 1</p><p>First attachment.</p></div>
        <div id="art_2"><p class="oj-ti-art">Article 2</p><p>Second attachment.</p></div>
      </div>
    """, granularity, include_annexes=include_annexes)
    assert [u["text"] for u in units if u["type"] == "article"] == ["Main act."]
    assert [u["text"] for u in units if u["type"] == "annex"] == (
        ["Article 1 First attachment. Article 2 Second attachment."] if include_annexes else []
    )


@pytest.mark.parametrize("with_recital", [False, True])
def test_class_based_article_stops_at_standard_annex(with_recital):
    preamble = '<div id="rct_1">(1) A reason.</div>' if with_recital else ""
    units = _extract(preamble + """
      <p class="oj-ti-art">Article 1</p><p>Main act.</p>
      <div id="anx_I">
        <div><p class="oj-ti-art">Article 1</p><p>Attached act.</p></div>
      </div>
    """)
    expected = [("recital", "(1) A reason.")] if with_recital else []
    assert [(u["type"], u["text"]) for u in units] == expected + [
        ("article", "Main act."),
        ("annex", "Article 1 Attached act."),
    ]


def test_recital_of_attached_act_is_not_promoted():
    units = _extract("""
      <div id="rct_1">(1) A reason.</div>
      <div id="anx_I"><div id="rct_1">(1) Attached reason.</div></div>
    """)
    assert [(u["type"], u["text"]) for u in units] == [
        ("recital", "(1) A reason."), ("annex", "(1) Attached reason."),
    ]


def test_wrapped_heading_and_nested_article_id_are_not_outer_provisions():
    units = _extract("""
      <div id="art_1"><div><p class="oj-ti-art">Article 1</p><p>Added:</p></div>
        <div id="art_2"><p class="oj-ti-art">‘Article 2</p>
          <div class="eli-title">Nested heading</div><p>Replacement.’</p>
        </div>
      </div>
    """)
    assert [u["text"] for u in units] == ["Added: ‘Article 2 Nested heading Replacement.’"]


@pytest.mark.parametrize("granularity", ["article", "paragraph", "point"])
def test_replacement_article_headings_belong_to_enclosing_amendment(granularity):
    # 32026R0330, Article 1(2). The opening quote is part of the inner heading.
    units = _extract("""
      <div id="art_1"><p class="oj-ti-art">Article 1</p>
        <div class="eli-title">Amendments to Regulation X</div>
        <div id="001.001"><p>1. Article 1 is deleted.</p></div>
        <div id="001.002"><p>2. New Articles 2a and 2b are added:</p>
          <div><div id="002A"><p class="oj-ti-art">‘Article 2a</p>
            <div id="002A.001"><p>1. The following apply:</p>
              <p>(a) first condition;</p><p>(b) second condition.</p></div>
          </div><div id="002B"><p class="oj-ti-art">Article 2b</p>
            <p>A company shall comply with all applicable requirements.’</p>
          </div></div>.</div>
        <div id="001.003"><p>3. The Annex is renamed.</p></div>
      </div>
    """, granularity)
    text = " ".join(u["text"] for u in units)
    assert "‘Article 2a 1. The following apply:" in text
    assert "second condition. Article 2b A company" in text
    assert "Article 1 Article 1" not in text
    if granularity == "article":
        assert len(units) == 1
    else:
        assert [(u["paragraph_num"], u["subtype"]) for u in units] == [
            ("1", "amendment_item"), ("2", None), ("3", "amendment_item")
        ]
        assert all(u["point_letter"] is None for u in units)
        assert units[0]["title"] == "Amendments to Regulation X"


@pytest.mark.parametrize("granularity", ["paragraph", "point"])
def test_quoted_law_cannot_absorb_later_anchored_amendments(granularity):
    # 32025R0351 has punctuation outside quote blocks and a repeated outer number.
    units = _extract("""
      <div id="art_1"><div class="eli-title">Amendments to Regulation X</div>
        <div id="001.004"><p>4. A point is added:</p><div><p>‘(f) New point.’</p></div>.</div>
        <div id="001.005"><p>5. A paragraph is replaced:</p>
          <div id="005.001"><p>‘1. Replacement paragraph.’</p></div>.</div>
        <div id="001.017"><p>17. In Article 17, paragraph 2 is replaced with the following:</p>
          <div id="017.002"><p>17.‘2. By derogation the following apply:</p>
            <p>(a) first;</p><p>(b) second.’</p></div>.</div>
        <div id="001.018"><p>18. Article 18 is deleted.</p></div>
      </div>
    """, granularity)
    assert [(u["paragraph_num"], u["subtype"]) for u in units] == [
        ("4", None), ("5", None), ("17", None), ("18", "amendment_item")
    ]
    assert "17.‘2." in units[2]["text"]


def test_anchored_points_and_inserted_paragraphs_preserve_boundaries():
    units = _extract("""
      <div id="art_2"><div id="002.001"><p>1. Duties:</p>
        <p>(a) report;</p><p>(b) publish.</p></div>
        <div id="002.001a"><p>1a. Retain records.</p></div>
      </div>
    """, "point")
    assert [(u["paragraph_num"], u["point_letter"]) for u in units] == [
        ("1", None), ("1", "a"), ("1", "b"), ("1a", None),
    ]


@pytest.mark.parametrize("other", [
    '<div id="001.001">2. Second.</div>',
    '<div id="002.002">2. Second.</div>',
    '<p>2. Second.</p>',
    '<div id="001.002"><p>2. Second.</p></div> Unanchored tail.',
])
def test_incomplete_or_conflicting_paragraph_anchors_keep_unanchored_text(other):
    units = _extract(f"""
      <div id="art_1"><div id="001.001"><p>1. First.</p></div>{other}</div>
    """, "paragraph")
    assert [u["paragraph_num"] for u in units] == ["1", "2"]
    assert units[0]["text"] == "First."
    assert units[1]["text"] == ("Second. Unanchored tail." if "tail" in other else "Second.")
