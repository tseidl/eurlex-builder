# eurlex-builder 0.4.0 — More reliable extraction and safer restarts

This release improves how eurlex-builder separates recitals, articles and
annexes, especially in older issues of the Official Journal.

- Reads two-column English PDFs in the correct order when the page layout
  and text agree. In the 1992 Community Customs Code, both PDF paths now
  recover all 253 articles in order. OCR errors can still affect wording.
- Keeps cross-references, quoted amendments and articles inside annexes
  from creating spurious article boundaries in more HTML and PDF layouts.
  Lettered lists within numbered definitions keep their own parent numbers.
- Saves each document and its checkpoint together in DuckDB. Failed
  replacements retain the previous data. A run stops before exporting
  documents with known incompatible extraction settings.
- Exports large datasets in smaller batches and flags documents that have
  full text but no extracted units. Standalone enrichment returns a nonzero
  exit code if some requests fail.

**For existing datasets**, upgrading leaves stored results intact. Fresh
runs can produce different text, counts and identifiers. To apply the fixes
consistently, rebuild the full selection in a separate output directory.
Keep the original version and data for replication.

The [extraction review](https://github.com/tseidl/eurlex-builder/blob/v0.4.0/docs/extraction-review-2026-12-14.md)
and [PDF comparisons](https://github.com/tseidl/eurlex-builder/blob/v0.4.0/docs/pdf-column-review-2026-12-14.md)
describe the cases tested and the remaining limitations.
