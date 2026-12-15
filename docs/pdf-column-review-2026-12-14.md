# Reading order in older English Official Journal PDFs

The three English cases left open in the
[September review](pdf-preamble-review-2026-09-17.md) now give the expected
recital and article identifiers in order on both PDF paths. A fourth case
recovers a missing operative article. Text quality still varies within units.

## Initial comparison with official HTML

The baseline is the local package after the
[December maintenance changes](extraction-review-2026-12-14.md), before the
column work. Both parsers received the same PDF bytes and saved conversions.
Results below count individual recitals and articles that passed a text
comparison against the English HTML for the same CELEX identifier.

| English source PDF | Reference units | Docling before | Docling after | PyMuPDF before | PyMuPDF after |
|---|---:|---:|---:|---:|---:|
| [31962R0017](https://publications.europa.eu/resource/cellar/7b33d160-973d-4e05-aa52-9272aa2006cc.0008.01/DOC_1) | 13 recitals + 24 articles | 35 | 37 | 3 | 37 |
| [31983D0142](https://publications.europa.eu/resource/cellar/b5565188-648d-4793-a1bc-f336d20a7a1f.0006.02/DOC_1) | 4 recitals + 3 articles | 4 | 7 | 1 | 7 |
| [31995L0046](https://publications.europa.eu/resource/cellar/775a4724-2086-4a06-9213-1a4e6489053b.0008.02/DOC_1) | 72 recitals + 34 articles | 24 | 103 | 60 | 103 |
| **Total** | **150** | **63** | **147** | **64** | **147** |

The comparison used article granularity, all structures enabled, final-article
boilerplate cleanup and nonempty units. Each reference unit had to have
exactly one PDF match by type and number. The comparison case-folded the HTML
title and body and the PDF body, retaining letters and digits. It summed the
ordered matching blocks from Python's `difflib.SequenceMatcher` with HTML
first and `autojunk=False`. A unit passed if at least 90% of the longer
string matched. This is a diagnostic threshold used for this review only.
It can miss a legally significant change such as a single incorrect digit.

Of 150 units, 122 matched exactly after that normalisation with default
Docling and 126 with PyMuPDF. Three units in the 1995 directive fell below
90% on both paths. Recital 3 contained a block of journal notes. Articles
5 and 9 included the following section headings. The follow-up below
addresses these cases. Even the high-scoring cases can retain OCR spacing and header noise.

[31982R1487](https://publications.europa.eu/resource/cellar/3a3d3d21-adf8-4d2e-9ccf-7764be721c09.0004.01/DOC_1)
was checked separately against the printed second page. The fallback used to
return just Article 2. Article 1 now contains the corrective amount and the
reference to the annex, and Article 2 gives the date of entry into force,
11 June 1982. Docling already recovered both. No HTML comparison was included
for this document.

## Why coverage alone missed the problem

The four PDFs contain 31 pages. A CPU run of Docling 2.107.0 with its default
OCR and a second run with OCR disabled both produced at least 91.9% of the
text layer's letter count and 93.3% of its alphabetic word count on every
page. These ratios measure volume. They cannot detect a passage printed
twice or assigned to another article. A 70% threshold would have flagged
zero pages. The two runs had identical Markdown on the 1982 and 1983 acts.

The runs took roughly 196 and 10 seconds respectively for conversion after
initialisation on two CPU threads. Each setting ran once with cached models.
This sample contains usable text layers and gives no evidence about OCR on
scans. The package's OCR settings and dependencies are unchanged.

## Recovery and safeguards

- PyMuPDF supplies bounding boxes for each line. A structural view can reorder
  an unambiguous two-column region while keeping full-width headings in place.
  The text layer has to agree with the geometry. Numbered recitals, centred
  article headings or continued lists must support the proposed reading order.
  A narrower check handles an unnumbered recital continuing at the top right.
  The stored source text is unchanged.
- The 1983 Docling conversion put part of a recital in the preceding citations
  and merged two openers. Recovery requires the missing passage to appear
  there and the reconstructed text to explain the entire difference.
- On the 1995 directive, verified page order moved four Docling lines on
  pages 8, 9 and 19. Each move had to reproduce a contiguous passage with
  unchanged surrounding lines. This restores the continuation of recital 70,
  the definition in Article 2(b), an exception in Article 3(2) and the
  derogation in Article 32(2). The fallback also restores the dash list
  in Article 28(3). A page date had previously created spurious paragraph
  23 in six articles.
- Damaged English article numbers require consecutive neighbouring headings.
  Spaced recital numbers, Markdown bullets and list markers are checked before
  subdivision. Reordering cannot supply words absent from both representations.

## Follow-up on the historical failures

The follow-up uses the parser at the end of the first comparison above as
its baseline. The same saved PDF conversions went through both parsers.
Inspection also exposed a reference error. In older HTML, a chapter number
and its title can share a paragraph. Both input formats sometimes attached
the title to the preceding article. For example, Article 24 of the 1995
directive ended with the heading for Chapter IV. Both columns of results
below use the **same corrected HTML extraction** and the 90% screen above.
The earlier table keeps its original reference and counts.

| Source and unit | Default Docling before → after | PyMuPDF before → after | Exact after, Docling / PyMuPDF |
|---|---:|---:|---:|
| [31992R2913](https://publications.europa.eu/resource/cellar/f71bf004-2920-47fc-bd9a-35e63b480baf.0008.02/DOC_1), 253 articles | 207 → 252 | 186 → 252 | 205 / 215 |
| 31992R2913, 8 recitals | 6 → 8 | 0 → 8 | 8 / 8 |
| 31995L0046, 34 articles | 31 → 34 | 31 → 34 | 26 / 27 |
| 31995L0046, 72 recitals | 71 → 72 | 71 → 72 | 67 / 69 |

In the Customs Code, both paths now return Articles 1–253 in order, compared
with 240 article rows from Docling and 241 from PyMuPDF. The only article
below the threshold is Article 62. Repeated wording confuses the matching
blocks. The two normalised strings have an edit distance of five over 383
characters. Some errors are genuine, including “signed aid contain” in the
PDF text layer. The parser leaves them visible. The 1995 directive now
passes all 106 checks, including recital 3 and Articles 5 and 9.

- [31987L0601](https://publications.europa.eu/resource/cellar/47640e2f-3dca-4da0-821f-9f71621a9e34.0006.01/DOC_1)
  now gives eight recitals and 13 articles on each path. The fallback reads
  Article 12 before Article 13 and the signature. The revision deadline
  and proposal date belong to Article 12. Docling had attached recital 4
  to the Treaty citation. Recovery requires the entire passage there and
  agreement on the other seven recitals.
- [31991L0629](https://publications.europa.eu/resource/cellar/c94bfea0-2d45-45ae-abb1-d68e9c6a9feb.0004.01/DOC_1)
  now gives seven recitals and 12 articles on each path. The fallback had
  placed the preamble inside Article 2. A wrapped reference to Article 10
  stays in Article 9. The vote by simple majority concludes Article 10 before
  Article 11 starts. These two directives were checked against selected
  printed passages, without an HTML score.
- In the Customs Code, Docling moved lines on pages 2, 15, 36, 37, 47 and
  48 only when a unique permutation reproduced the complete printed page
  after normalising layout and list formatting. This returns the Italian
  territory clause to Article 3 and the second paragraph to Article 59.
  A separate fallback check on page 50 keeps the repeal in Article 252
  and the commencement clause in Article 253. The scan shows a closing
  quotation mark missing from the text layer. Recovery requires the final
  heading outside the original quotation, the numbered sequence, the list
  across both columns, the binding clause and the signature.
- Article 4 has 24 numbered definitions. Previously the splitter treated
  two successive lettered lists as one. In all three PDF runs and HTML,
  definition 15 now contains (a)–(e) and definition 16 contains (a)–(h).
  HTML additionally records a subparagraph break in definition 8.
  The comparisons above score whole articles.

## Quick OCR comparison

Each run used Docling 2.107.0 with cached models and two CPU threads.
The 50-page Customs Code took 180.1 seconds with default OCR and 13.6
seconds with OCR disabled. The direct conversion ran outside the package's
120-second timeout so both outputs could be inspected. A pipeline run at
that speed would use PyMuPDF. The only difference in the two Customs Code
conversions was a stray digit in Article 130 with OCR enabled. The 1995
directive gained a stray language label in recital 7. Both shorter directives
gave identical structural units with and without OCR. These single runs
measure the cost on these particular scans.

A separate image-only check used pages 3 and 5 of 31987L0601 and pages 3
and 4 of 31991L0629. Removing their invisible text left zero extractable
characters and pixel-identical renders at 144 dpi. Against the original
hidden layer, both Docling with RapidOCR and OCRia-nano-1 via LiteParse
matched 1,948 of 2,033 tokens (95.8%). This counts the multiset intersection
of lowercased English words and digit runs per page, ignoring image markup.
The hidden layer itself contains errors and overlap ignores order. On the
1987 closing page Docling put Article 13 after the annex and OCRia put it
inside the preceding paragraph. No backend won this small check. It gives
no basis for changing the default or disabling OCR on image-only pages.

## Verification and limits

The initial check covered 288 combinations of four PDFs, three extraction
paths, three granularities and eight inclusion settings. The follow-up
repeated the 288 checks on the 1987, 1991, 1992 and 1995 documents, reusing
the saved Docling conversions and each PDF's prepared layout. Every setting
returned the corresponding subset of the all-structures result. This checks
internal consistency. Text comparisons and targeted passage checks assess
fidelity to the source.

The 18 English PDFs also ran through PyMuPDF 1.27.2.3 and 1.28.2 at article
granularity. The extracted units agreed across versions. The four modern
controls (32014L0065, 32016R0679, 32019R2088, 32026R0330) matched their
pre-column baselines. The remaining historical probes were 31979D0549,
31979R0101, 31979R1974, 31985L0649, 31986L0654, 31987L0167, 31987L0601,
31991L0629, 31992L0080 and 31992R2913. The four modern controls also
matched the first comparison at paragraph and point granularity. Beyond the
four follow-up documents, the fallback changed the preamble order in
31985L0649, 31987L0167 and 31992L0080. These have no whole-text score.

These deliberately selected cases do not estimate corpus accuracy. The
offline tests include public page excerpts with geometry and source hashes
in [the PDF fixtures](../tests/fixtures/pdf/README.md). No paper data were
rebuilt.
