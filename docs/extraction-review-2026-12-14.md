# Extraction and restart checks, 14 December 2026

This review covers the first round of changes for 0.4.0, using commit
`4d61904` as the baseline. The paper dataset was opened read-only.
No paper data or published archives were changed.

The [subsequent column checks](pdf-column-review-2026-12-14.md) use the
working tree described here as their baseline. They also test the original
PDFs for cases where saved text alone cannot establish reading order.

## What changed on real documents

| CELEX | Earlier result | Result after the changes |
|---|---|---|
| 31979R1271, 31979R0707 | Articles 2, 2 and 2, 2, 3 respectively | Articles 1, 2 and 1, 2, 3. References to the laws being amended stay in Article 1. |
| 31979R1793 | Article 4 disappeared behind two repeal references | Articles 1 through 5, with both repeals in Article 4 |
| 31979D0549 | Nine article rows at paragraph granularity | Three rows. The phrase “of the Region of Umbria” survives six intervening page notes. |
| 31979R0101 | Twenty article rows at paragraph granularity | Three rows. Article 2 retains the complete date “22 January 1979”. |
| 31985D0206, 31985D0609 | Treaty references became Articles 85 and 86 | Five and eight operative articles. Two titled sections of reasoning precede them. |
| 31987R4001 | Articles 15 and 1 | Articles 1 and 2. A table placeholder had interrupted quoted replacement law. |
| 31991R3300, 31992R2913 | A wrapped reference could become a heading | The reference remains in its sentence. The Customs Code has consecutive article IDs 1 through 253. |
| 32025R0351, 32026R0330 | Replacement-law numbering disrupted the outer list | Article 1 has paragraphs 1 through 18 and 1 through 3 respectively. The inserted headings stay with the amendment. |
| 32026R0562, 32026D0070 | 29 and 24 article rows at article granularity | 23 and 4. Articles within explicit annex containers remain in the annex text. |
| 32025D1258, 32026D0539 | 29 and 17 article rows | 6 and 4. Separately attached draft decisions outside explicit annex containers still contribute articles. |

The two 1985 decisions use a narrow convention. The parser requires
“Whereas”, exactly two Roman-numbered sections headed “I. THE FACTS” and
“II. LEGAL ASSESSMENT”, and a decision formula followed by the first
operative heading. Each section is one unnumbered recital with its printed
title. This preserves the intervening reasoning without inventing recital
numbers. The resulting sections can be very long. They should be distinguished
from ordinary numbered recitals in length or frequency comparisons.

## Evidence and limits

* The source replay used 31 English Cellar HTML responses and the
  [English PDF for 31979R0101](https://publications.europa.eu/resource/cellar/f6956c6d-20cc-4592-bb46-09b2001dd3b0.0003.01/DOC_1)
  with PyMuPDF forced for both runs. The PDF SHA-256 was
  `dbf613d30c4a3f8951c05652ee823145bc4adc39f71a3286fa108f9efdf3883b`.
  The remaining historical examples were 31979D0510, 31979R0270, 31979R0460,
  31980L0215 and 31981D0526. Each run used article, paragraph and point
  granularity crossed with all eight combinations of recitals, articles and
  annexes. The comparison applied final-article boilerplate removal and
  excluded empty rows. It compared ordered hashes of the extracted unit
  dictionaries by type. Of 768 comparisons, 270 changed across 21 targeted
  documents. These are deliberately selected cases.
* All 24 comparisons were identical for each of the 11 controls
  31995L0046, 32000D0520, 32016R0679, 32018L1972, 32018R1725, 32019L0790,
  32022D2481, 32022L2555, 32022R2065, 32023R2854 and 32024R1689.
  The last nine also matched the official-language HTML extractor on 2,526
  paragraph coordinates and texts after accounting for the visible number.
  Both paths share some HTML helpers, so agreement is a consistency check.
* Across the four annex examples, all 147 paragraph rows removed from the
  article list had matching text inside an annex. The check compared the
  lowercase letters a–z in each passage, ignoring digits, spacing, punctuation
  and other characters. It cannot certify exact source fidelity.
* A separate replay used 118 saved PDF texts, taking up to 12 per decade,
  document type and English/other group in CELEX hash order, with text length
  from 500 to 80,000 characters. It used the original text when available,
  then the stored full text. It exercised the legislative parser and cleanup
  at all three granularities. Of 354 comparisons, 167 changed across 60
  documents. Inspection of deleted English word sequences found journal and
  page markers, OCR artefacts and the stock binding formula. This check is
  insensitive to numbers, single letters, punctuation and errors already
  present in both outputs.
* In 31979R1974 the next page contains instructions for printing and
  supplying sacks. A rule that cut the unit at the first numbered journal
  note had erased them at article granularity. A shortened case now checks
  all three granularities. In 31986L0654 the reference to Article 6 stays
  inside Article 1. In 31982R1487 a misplaced operative fragment no longer
  extends the last recital. The saved text still interleaves the two
  operative articles, so their wording remains unreliable.
* Damaged or compound citations can still leave noise, including in
  31987L0167 and 31987L0601. The parser preserves ambiguous text. The
  saved-text replay did not run Docling, OCR, translation or page geometry
  recovery. Neither replay estimates coverage or effects on paper results.

## Package checks

The offline suite passed 643 tests on Python 3.13.9 and 3.14.7. Ruff,
configured mypy, wheel and source builds and `twine check` passed locally.
Tests exercise rollback during document and checkpoint writes, incompatible
granularities after a failed rebuild, scoped retries, read-only status,
partial enrichment failure, batched exports, empty tables and interrupted
export generation. The README gives the standalone DuckDB export procedure.

Per-work settings cover text extraction and the original-recital option.
They cannot certify identical code, source responses or model versions.
Legacy rows without settings generate a warning. A failed refresh retains
the earlier data. Exports are withheld if a replacement with incompatible
settings fails. Completed files are staged before replacement, but separate
file renames do not constitute a transaction across the entire directory.
