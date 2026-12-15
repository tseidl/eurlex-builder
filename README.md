# eurlex-builder

[![Software DOI](https://img.shields.io/badge/Software_DOI-10.5281%2Fzenodo.21496963-blue)](https://doi.org/10.5281/zenodo.21496963)
[![CI](https://github.com/tseidl/eurlex-builder/actions/workflows/ci.yml/badge.svg)](https://github.com/tseidl/eurlex-builder/actions/workflows/ci.yml)

> Build research-ready datasets from EU legislative data — recitals, articles, points, and the network between them.

`eurlex-builder` is a configurable Python pipeline that turns the [EUR-Lex / Cellar](https://eur-lex.europa.eu/) corpus into provision-level Parquet tables for quantitative research. It fetches every directive, regulation, decision, or communication you ask for, extracts text at the granularity you need (whole article, numbered paragraph, or lettered point), collects metadata + inter-document relations, and ships the result as one DuckDB file plus four Parquet tables.

It is, to our knowledge, the first open-source tool to extract EU legislative text at **configurable sub-article granularity** across EUR-Lex's **heterogeneous document formats** — from modern HTML to 1970s text-only pages to scanned PDFs.

The package accompanies Seidl and Kosti (2026), "Mapping Europe's Digital Acquis: A Granular History of EU Digital Policymaking", SocArXiv preprint, [doi:10.31235/osf.io/7hv94_v1](https://doi.org/10.31235/osf.io/7hv94_v1). Replication package: [osf.io/suf9m](https://osf.io/suf9m/).

![Landmark EU regulations decomposing into recitals and (sub-)articles](https://raw.githubusercontent.com/tseidl/eurlex-builder/main/figure-decomposition.png)

---

## Highlights

- **Sub-article granularity.** One config switch chooses whether each article is one row, one row per numbered paragraph (`Art. 5(1)`), or one row per lettered point (`Art. 5(1)(a)`) — following the EU Joint Practical Guide.
- **Six HTML structures + PDF fallback.** Automatic detection across EUR-Lex's HTML eras (Standard OJ, Manual CSS, class-based, text-only, consolidated-norm, classless) with Docling/pymupdf for older docs that have no machine-readable HTML.
- **Two query modes.** Fixed (give us a list of CELEX IDs / procedure numbers) or descriptive (date range + doc types + optional EuroVoc keyword filter).
- **Inter-document relations.** Citations, amendments, legal basis, repeals, consolidations — all in one table for network analysis.
- **Guarded translation built in.** Non-English-only documents are translated via pinned Helsinki-NLP Opus-MT revisions, separately at document level (`works.full_text`) and per-unit (`text_units.text_translated`). Token-bounded retries and quality guards reject degenerate output without replacing the source text.
- **Reproducible + resumable.** A single YAML defines the dataset; a checkpoint table in DuckDB makes the pipeline restart-safe and incremental.
- **Auditable runs.** DuckDB stores every validated config, its SHA-256 hash, runtime versions, and completion status; `validate` checks structural integrity without modifying the database.
- **Parallel mode.** Multi-threaded fetching with `parallel: true`; sequential writes keep DuckDB contention-free.

> **Full-text retrieval works for every document type; granular extraction does
> not.** Whatever the pipeline reaches, `works.full_text` is fetched and stored —
> the caveats here concern the decomposition into text units. Regulations,
> directives, and decisions are validated against official documents and are what
> the accompanying paper is built on. Communications extract well but have known
> gaps; **proposals (PC) and staff working documents (SC) lose units to modern
> templates, and case law (sector 6) yields zero text units — silently** (and is
> reachable only in fixed mode). Read
> [Verification status](#verification-status) before running anything outside
> the validated three.

---

## Quick start

```bash
pip install "eurlex-builder[all]"
```

Create a `config.yaml`. You can either request specific acts by CELEX ID (**fixed mode**) or search by date range and document type (**descriptive mode**):

**Fixed mode** — specific acts:

```yaml
metadata:
  project_name: "GDPR + AI Act"

data:
  mode: "fixed"
  celex_ids:
    - "32016R0679"    # GDPR
    - "32024R1689"    # AI Act

processing:
  text_extraction:
    article_granularity: paragraph

output:
  output_directory: "./output"
```

**Descriptive mode** — all acts matching a search:

```yaml
metadata:
  project_name: "EU digital regulations 2020–2025"

data:
  mode: "descriptive"
  document_types:
    - "regulation"
    - "directive"
  start_date: 2020-01-01
  end_date: 2025-12-31
  filter_keywords:           # optional EuroVoc filter
    - "artificial intelligence"
    - "data protection"

processing:
  text_extraction:
    article_granularity: paragraph
  parallel: true
  max_workers: 8

output:
  output_directory: "./output"
```

Run:

```bash
eurlex-builder run config.yaml
```

You'll get `output/eurlex_builder.duckdb` plus four Parquet files: `works.parquet`, `text_units.parquet`, `relations.parquet`, `eurovoc.parquet`. The database filename is always `eurlex_builder.duckdb` — it's the `output_directory` that separates projects, so give each config its own (e.g. `./output/digital-regs`).

```python
import polars as pl
text_units = pl.read_parquet("output/text_units.parquet")

# All paragraph-1 rows of GDPR Article 5
text_units.filter(
    (pl.col("celex_id") == "32016R0679")
    & (pl.col("type") == "article")
    & (pl.col("number") == "5")
)
```

---

## Why eurlex-builder

| | What it is | Why we built our own |
|---|---|---|
| **{eurlex} (R)** | Document retrieval | Handles retrieval but not structured extraction or translation; we provide both at multiple granularities |
| **EUPLEX** | Complexity indicators | Publishes derived metrics (readability, word counts) without the underlying text |
| **EUPROPS** | Manually curated text | One-off snapshot; not re-runnable or extendable to new time windows / doc types / granularities |
| **eurlex-builder** | **Configurable pipeline** | **Reproducible, provision-level output with structured extraction, translation, and inter-document relations — ready for NLP, classification, and network analysis** |

---

## Installation

Requires Python 3.11+.

```bash
# Core only (HTML extraction + parquet output)
pip install eurlex-builder

# With PDF support (Docling + pymupdf)
pip install "eurlex-builder[pdf]"

# With translation (Opus-MT via Hugging Face)
pip install "eurlex-builder[translate]"

# Everything (recommended for production runs)
pip install "eurlex-builder[all]"
```

For development, install from a checkout instead:

```bash
git clone https://github.com/tseidl/eurlex-builder.git
cd eurlex-builder
python -m venv .venv && source .venv/bin/activate

# Core only (HTML extraction + parquet output)
pip install -e .

# With PDF support (Docling + pymupdf)
pip install -e ".[pdf]"

# With translation (Opus-MT via Hugging Face)
pip install -e ".[translate]"

# Everything (recommended for production runs)
pip install -e ".[all]"

# Plus dev tools (pytest)
pip install -e ".[dev]"
```

---

## Configuration reference

A single YAML file defines the dataset. Only the `data` section is required; everything else has sensible defaults. Unknown keys and malformed CELEX IDs are rejected rather than silently ignored.

<details>
<summary><strong>metadata</strong> &nbsp;— stamped onto the output, not used for filtering</summary>

| Field | Type | Default | Description |
|-------|------|---------|-------------|
| `project_name` | string | `"eurlex-builder Dataset"` | Embedded in output metadata |
| `author` | string | `""` | Author name |
| `description` | string | `"A dataset built with eurlex-builder."` | Free-text description |
| `version` | string | `"1.0"` | Dataset version |

</details>

<details>
<summary><strong>data (fixed mode)</strong> &nbsp;— specific documents</summary>

Provide CELEX IDs or interinstitutional procedure numbers. At least one is required.

```yaml
data:
  mode: "fixed"
  celex_ids:
    - "32016R0679"
  procedure_numbers:
    - "2021/0106"      # resolved to CELEX IDs via SPARQL
```

| Field | Type | Default | Description |
|-------|------|---------|-------------|
| `mode` | `"fixed"` | — | Required |
| `celex_ids` | list of strings | `[]` | CELEX identifiers |
| `procedure_numbers` | list of strings | `[]` | Interinstitutional procedure refs (e.g. `"2021/0106"`) |

</details>

<details>
<summary><strong>data (descriptive mode)</strong> &nbsp;— search by date / type / keyword</summary>

```yaml
data:
  mode: "descriptive"
  document_types:
    - "regulation"
    - "directive"
    - "decision"
    - "communication"
  start_date: 1979-01-01
  end_date: 2026-04-30
  filter_keywords:
    - "artificial intelligence"
    - "digital"
  include_corrigenda: false
  include_consolidated_texts: false
```

| Field | Type | Default | Description |
|-------|------|---------|-------------|
| `mode` | `"descriptive"` | — | Required |
| `document_types` | list of strings | — | Required. At least one. Mapped to CELEX type codes (`regulation`→R, `directive`→L, `decision`→D, `communication`→DC, `proposal`→PC, `staff working document`→SC) |
| `start_date` | date | — | Required (`YYYY-MM-DD`) |
| `end_date` | date | — | Required, must be after `start_date` |
| `filter_keywords` | list of strings | `[]` | EuroVoc keyword filter. Empty = no filter; no matched or accepted concepts stops discovery with an error |
| `include_corrigenda` | bool | `false` | Include corrigenda |
| `include_consolidated_texts` | bool | `false` | Include consolidated texts (CELEX sector 0) |

</details>

<details>
<summary><strong>processing.text_extraction</strong> &nbsp;— structural extraction + granularity</summary>

| Field | Type | Default | Description |
|-------|------|---------|-------------|
| `include_recitals` | bool | `true` | Extract recitals (preamble "whereas" clauses) |
| `include_articles` | bool | `true` | Extract articles (operative provisions) |
| `include_annexes` | bool | `true` | Extract annexes |
| `strip_boilerplate` | bool | `true` | Strip signature blocks ("Done at Brussels…") and binding clauses from the last article |
| `store_raw_html` | bool | `false` | Store decoded source markup in `works.full_text_html`, using its declared encoding without rewriting the HTML. Substantially increases DB size; useful for debugging |
| `article_granularity` | `"article"` \| `"paragraph"` \| `"point"` | `"article"` | One row per article (default), per numbered paragraph, or per lettered point. See **Granularity** below |

</details>

<details>
<summary><strong>processing.translation</strong> &nbsp;— Opus-MT for non-English docs</summary>

| Field | Type | Default | Description |
|-------|------|---------|-------------|
| `translate_full_text` | bool | `true` | Translate `works.full_text` (one big blob per doc) |
| `translate_text_units` | bool | `true` | Translate `text_units.text` (per recital/article/paragraph) |
| `max_full_text_chars` | int | `100000` | Skip `full_text` translation above this length. `0` disables the cap. `text_units` are still translated |

</details>

<details>
<summary><strong>processing (top-level)</strong> &nbsp;— parallel, relations, EuroVoc</summary>

| Field | Type | Default | Description |
|-------|------|---------|-------------|
| `automated_mode` | bool | `false` | Skip interactive EuroVoc keyword review |
| `parallel` | bool | `false` | Multi-threaded fetching |
| `max_workers` | int (1–16) | `4` | Number of parallel threads. Four is the conservative default because each PDF-processing thread owns a Docling worker. HTML-dominant runs may benefit from 8; benchmark on the target machine rather than assuming more workers are faster |
| `include_relations` | bool | `true` | Fetch + store inter-document relations |
| `include_eurovoc` | bool | `false` | Include EuroVoc descriptors in metadata fetch (also via the `enrich` command) |
| `fetch_original_recitals_for_consolidated` | bool | `true` | Consolidated texts: fetch recitals from the original act |
| `fetch_original_relations_for_consolidated` | bool | `true` | Consolidated texts: merge relations from original |

</details>

<details>
<summary><strong>output</strong></summary>

| Field | Type | Default | Description |
|-------|------|---------|-------------|
| `formats` | list | `["parquet"]` | `"parquet"` and/or `"csv"`. Parquet is recommended |
| `output_directory` | string | `"./output"` | Output path. Created if missing |

</details>

---

## Granularity

EU drafting convention recognises three operative levels (Joint Practical Guide of the Council, Commission, and Parliament):

```
Article 5
  Paragraph 5(1)
    Point 5(1)(a)
    Point 5(1)(b)
```

`eurlex-builder` lets you emit each as a row:

| `article_granularity` | Row schema | Example: GDPR Art. 3 |
|---|---|---|
| `"article"` (default) | One row per article. Reproduces the conventional act-level view. `paragraph_num` and `point_letter` are NULL | 1 row |
| `"paragraph"` | One row per numbered paragraph (`1.`, `2.`, `1a.`, …). `paragraph_num` set; `point_letter` NULL | 3 rows |
| `"point"` | One row per lettered point (`(a)`, `(b)`, …) when present, else per paragraph. Both columns set when applicable | 5 rows (paragraphs 1 and 3 → 1 row each; paragraph 2 → stem + (a) + (b)) |

A short preamble before paragraph `1.` gets its own row with `paragraph_num = "0"`. Articles in amending acts (lists of edits to other regulations) are flagged `subtype = 'amendment_item'`; substantive replacement text within them stays untagged so downstream classifiers can keep it.

In an explicit list of definitions, at least three consecutive numbered
entries starting with a quoted term can use `(1)`, `(2)`, … as markers.
Their numbers go in `paragraph_num`, so lettered lists inside different
definitions have distinct parents. The introductory text gets number `0`.

Recitals are emitted identically across all granularity settings.

For modern OJ articles the parser uses paragraph IDs when every direct
paragraph has a unique ID matching its printed number and parent article.
Quoted replacement articles then stay within the amendment. Articles inside
an explicit annex container remain part of the annex and are omitted when
`include_annexes` is false.

Some older competition decisions have two sections headed “I. THE FACTS”
and “II. LEGAL ASSESSMENT” between “Whereas” and the enacting formula.
For this layout each section is stored as a recital with its printed
`title` and a NULL `number`. These can be much longer than numbered recitals.

For legacy HTML, numbered table rows are accepted as recitals only when they
form a credible drafting sequence. Nested numbered tables remain inside their
parent recital, embedded sibling lists are excluded only when the main sequence
resumes, and a table continuation is joined to preceding paragraph recitals
only when every earlier number is present. For legacy PDFs, a
page-break fragment such as `(1) of Regulation ...` remains part of the active
recital instead of starting a false numbered sequence.

---

## CLI commands

### `eurlex-builder run <config.yaml>`

Run the pipeline.

| Argument | Description |
|---|---|
| `config` | YAML config file |
| `--fresh` | Clear checkpoints for the selected documents and re-process them |
| `--retry-failed` | Resume pending and failed documents in the selection (also the default) |
| `--limit N` | Process only the first N remaining documents; later runs resume the rest |

The CLI resumes by default and skips only successful checkpoints. After an
interrupted `--fresh` rebuild, re-run without `--fresh`. Both `--limit` and
`--retry-failed` are incompatible with `--fresh`. For the Python API, use
`Pipeline.run(resume=True)` to resume. A bare `Pipeline.run()` starts a fresh run.

Exports cover **all works in the database**. The default store checks the
text extraction settings of retained works before clearing any checkpoints.
To change granularity or other extraction settings, use a new directory or
select all affected works with `--fresh`. Older rows without recorded settings
produce a warning. This check cannot establish which parser version produced
an older row.

If any document attempted in this invocation fails, the command exits with
status **1** after saving and exporting successful results. Its run manifest
records `complete_with_failures`. Historical failures outside the attempted
selection do not affect this exit status. Use `--retry-failed` to retry failures.
A Python call to `Pipeline.run()` returns `RunResult(processed, failed)` with
counts for the invocation. Discovery and other fatal errors still raise.

Each successful document and its checkpoint commit together in DuckDB.
A failed refresh keeps the previous rows, which can still appear in exports.
If those rows have known incompatible extraction settings, the run skips
Parquet/CSV export entirely and leaves the previous files in place. Resume
the rebuild and check `validate` before using the results.

Keyword filtering stops with an error if no EuroVoc concepts match or all
matches are rejected. Set `filter_keywords: []` explicitly for an unfiltered
date/type search. Failed selection leaves existing checkpoints intact.

### `eurlex-builder translate <db>`

Translate non-English content. Resumable; skips already-translated rows.

| Argument | Description |
|---|---|
| `db` | Path to the DuckDB file |
| `--max-full-text-chars` | Cap for `works.full_text` translation (default 100000) |
| `--no-full-text` | Skip `works.full_text` phase |
| `--no-text-units` | Skip `text_units.text` phase |
| `--retry-rejected` | Explicitly retry unchanged rows previously rejected by the translation quality policy |

Translation is interruption-safe at row level. Rejected outputs remain in the
source language and are recorded in `_translation_failures`; an ordinary resume
skips unchanged current-policy rejections, while `--retry-rejected` tries them
again. A source-text or policy-version change invalidates the corresponding
ledger entry automatically.

### `eurlex-builder enrich <db>`

Add post-hoc metadata via SPARQL — no re-fetching content. Adds entry-into-force date, ELI, author institutions, subject matter, procedure type/reference/legal basis, EuroVoc descriptors, and repeal relations.

| Argument | Description |
|---|---|
| `db` | Path to the DuckDB file |
| `--select` | Categories: `metadata`, `relations`, `eurovoc`. Default: all |
| `--parallel` | Fetch SPARQL queries in parallel |
| `--max-workers` | Number of parallel workers (default 4) |
| `--force` | Re-enrich already-enriched docs |

Completion is tracked separately for `metadata`, `relations`, and `eurovoc`, so categories can be run independently and resumed later. A successful response includes category completion sentinels; only then can an empty refresh remove stale values. Databases enriched by older releases are migrated to all-category checkpoints from `enriched_at` instead of unexpectedly re-fetching every work.

If enrichment fails for any document, the CLI exits with status **1** after
saving successful updates.

Standalone `enrich` and `translate` update DuckDB. They warn about adjacent
Parquet/CSV files and leave them untouched. To regenerate the four analytical
tables without fetching documents, run the following Python code with your
own paths and formats. It replaces existing files in the chosen directory.

```python
import duckdb
from eurlex_builder.storage.export import export_tables

with duckdb.connect("output/eurlex_builder.duckdb", read_only=True) as db:
    export_tables(db, "output", ["parquet"])  # Add "csv" if needed.
```

### `eurlex-builder status <db>`

Print checkpoint counts and failure reasons using a read-only connection.

### `eurlex-builder validate <db>`

Run read-only integrity checks for checkpoint/work consistency, orphaned rows, stable unit identity, duplicate keys/order, translated-fallback markers, and degenerate stored translations. The command exits non-zero when an error is found and reports expected data gaps and recorded translation rejections as warnings.

---

## Output schema

| File | Description |
|---|---|
| `eurlex_builder.duckdb` | Working database with data tables, checkpoints, and run manifests |
| `works.parquet` | One row per document |
| `text_units.parquet` | One row per recital / article (or paragraph / point at sub-article granularity) / annex |
| `relations.parquet` | One row per inter-document relation |
| `eurovoc.parquet` | EuroVoc descriptors per document (populated by `enrich`) |
| `pipeline.log` | Full run log |
| `missing_content.tsv` | Docs with no text in any language (kept in `works` as empty rows) |
| `non_english_content.tsv` | Docs with non-English content (candidates for translation) |

<details>
<summary><strong>works</strong> &nbsp;— one row per document</summary>

| Column | Type | Description |
|---|---|---|
| `celex_id` | VARCHAR PK | CELEX identifier (e.g. `32016R0679`) |
| `title` | VARCHAR | English title from SPARQL; falls back to another language when no English title exists |
| `date_adopted` | DATE | Document adoption date |
| `document_type` | VARCHAR | Derived from CELEX type code |
| `language` | VARCHAR | Language of fetched content; NULL when no content could be fetched |
| `full_text` | VARCHAR | Full document text (translated to English if non-English source) |
| `full_text_original` | VARCHAR | Original-language text (non-English docs only) |
| `full_text_html` | VARCHAR | Decoded source HTML markup (only if `store_raw_html: true`); not an archive of exact response bytes |
| `content_source` | VARCHAR | Provenance tag (`cellar_html_eng`, `cellar_pdf_fra`, …). Suffixes record fallbacks — see below |
| `date_entry_into_force` | DATE | Populated by `enrich` |
| `date_end_of_validity` | DATE | Populated by `enrich`; `9999-12-31` if still in force |
| `is_in_force` | BOOLEAN | Populated by `enrich` |
| `eli` | VARCHAR | European Legislation Identifier URI |
| `author` | VARCHAR | Author institution(s) (e.g. `EP; CONSIL`) |
| `subject_matter` | VARCHAR | EU subject matter classification(s) |
| `procedure_type` | VARCHAR | e.g. `OLP` for ordinary legislative |
| `procedure_reference` | VARCHAR | e.g. `2012/0011/COD` |
| `procedure_legal_basis` | VARCHAR | Treaty legal basis |
| `enriched_at` | TIMESTAMP | Most recent enrichment timestamp; category completion is tracked internally in `_enrichment_checkpoint` |

**`content_source` suffixes.** The base tag names the format and language that
supplied the text. Suffixes record fallback and recovery steps:

- `__pdf_<lang>_fallback_<structures>` — corroborated units of the named
  structural types were added from a same-language PDF while the HTML text was
  retained.
- `__pymupdf_<reason>` — degraded PDF extraction after a Docling timeout,
  partial result, crash, conversion error, oversize guard, or empty result.
- `__translated` — translate-before-extract output (see the FAQ).
- `__recital_footnotes`, `__preamble_columns` and `__operative_columns`
  record footnote removal or reading-order repairs on the PyMuPDF fallback.
  `__final_amendment` records a final entry-into-force article recovered
  across a missing closing quotation mark on a verified two-column page.
- `__pymupdf_headings`, `__pymupdf_columns` and `__pymupdf_recitals`
  record Docling repairs corroborated by the same PDF's text layer. They
  identify a delayed heading, a misplaced passage or a merged recital.
  `__pymupdf_articles` records missing articles added from a complete
  text-layer sequence. Layout repairs leave the source `full_text` unchanged.

</details>

<details>
<summary><strong>text_units</strong> &nbsp;— one row per recital / article / paragraph / point / annex</summary>

| Column | Type | Description |
|---|---|---|
| `id` | INTEGER PK | Internal surrogate key; may change after re-extraction |
| `celex_id` | VARCHAR FK | Parent document |
| `unit_order` | INTEGER | Stable one-based order within a document |
| `unit_key` | VARCHAR | Deterministic key built from CELEX and structural coordinates; duplicate coordinates receive an occurrence suffix |
| `type` | VARCHAR | `recital`, `article`, `annex`, `paragraph` (COMs, proposals, staff working documents), `footnote`, `body` (fallback) |
| `subtype` | VARCHAR | `"subheading"` (short recitals), `"table"` (COM table paragraphs), `"amendment_item"` (mechanical edits in amending acts), or NULL |
| `number` | VARCHAR | Unit number (e.g. `"1"`, `"IV"`, `"A"`) |
| `paragraph_num` | VARCHAR | `"1"`, `"1a"`, `"2"`, … when `article_granularity` ≠ `"article"`; `"0"` for preamble before paragraph 1. NULL otherwise |
| `subparagraph_num` | VARCHAR | One-based subparagraph coordinate when point granularity emits structurally separate unnumbered subparagraphs |
| `point_letter` | VARCHAR | `"a"`, `"b"`, … (or `"aa"` for amendment-inserted points) when `article_granularity = "point"`. NULL otherwise |
| `title` | VARCHAR | Article, annex or section title |
| `text` | VARCHAR | Extracted text |
| `text_translated` | VARCHAR | English translation (populated by `translate`) |

</details>

<details>
<summary><strong>relations</strong> &nbsp;— one row per inter-document tie</summary>

| Column | Type | Description |
|---|---|---|
| `id` | INTEGER PK | Auto-increment |
| `source_celex` | VARCHAR FK | Source CELEX ID |
| `target_celex` | VARCHAR | Target CELEX ID |
| `relation_type` | VARCHAR | `cites`, `amends`, `adopts`, `based_on`, `proposes_to_amend`, `consolidates`, `repeals`, `implicitly_repeals` |

</details>

<details>
<summary><strong>dataset_runs</strong> &nbsp;— reproducibility manifest stored in DuckDB</summary>

Each pipeline invocation records its validated configuration JSON and SHA-256 hash, package and Python versions, installed extraction/translation dependency versions, Git revision and dirty-worktree flag when run from a checkout, timestamps, and final status. The pinned translation-model revisions live in the recorded source revision. Run manifests remain in DuckDB and are not duplicated into the four analytical Parquet tables.

</details>

---

## FAQ

<details>
<summary><strong>How do I speed up large runs?</strong></summary>

Set `parallel: true`. The default `max_workers: 4` is what the full corpus run
actually used, and it is the right starting point for a mixed HTML/PDF corpus
because each PDF-processing thread owns a Docling worker. Modern HTML-heavy
runs are mainly limited by Cellar requests and may benefit from 8. More workers
help only until CPU, memory, or the shared Cellar request limit is saturated;
16 workers can be slower on a memory-constrained machine. Benchmark on the
target machine rather than assuming more workers are faster. DuckDB writes
remain sequential, so workers do not contend for the database.

For a clean rebuild, use a new output directory and let checkpoints make it
restart-safe. Do not pass `--fresh` again after an interruption. Source PDFs
and Docling intermediates are not cached, so changing only the output directory
does not reuse extraction from an older dataset.

</details>

<details>
<summary><strong>What's the difference between <code>paragraph</code> and <code>point</code> granularity?</strong></summary>

`paragraph` splits each article on its numbered paragraphs (`1.`, `2.`, `1a.`). Lettered sub-points stay inside the parent paragraph row.

`point` goes one level deeper: when a paragraph contains lettered points like GDPR Art. 6(1)(a)…(f), each gets its own row. Point markers are validated against the drafting sequence — amendment-inserted points like `(aa)` get their own rows, while roman sub-points `(i)`, `(ii)` stay inside their parent point. Articles without lettered points behave identically under either setting.

HTML element boundaries may also expose formally separate unnumbered subparagraphs at point granularity; these receive `subparagraph_num`. PDF line wrapping alone never creates subparagraph rows.

Use `paragraph` when each numbered paragraph encodes one obligation and that's the analytical unit you want. Use `point` when paragraphs sometimes serve as umbrella stems ("processing shall be lawful only if at least one applies:") with the substantive content entirely in the points.

</details>

<details>
<summary><strong>Can I compare the same law across languages?</strong></summary>

Yes. The optional `multilingual` command uses the laws in an existing dataset
to create a separate dataset of official language versions. Shared EUR-Lex HTML
identifiers pair corresponding articles and numbered paragraphs, so you can
compare the same passage side by side across languages.

```bash
eurlex-builder multilingual output/eurlex_builder.duckdb --languages eng deu fra
```

You can select any of the 24 official EU languages; English, German and French
are just examples. The original dataset and usual workflow stay unchanged.
Missing or unsupported HTML versions are reported, and some consolidated texts
support articles only. See the
[multilingual extraction guide](https://github.com/tseidl/eurlex-builder/blob/main/docs/multilingual-extraction.md)
for output details and an example joining matching passages.

</details>

<details>
<summary><strong>Is the data reproducible?</strong></summary>

At the analytical level, with caveats. A clean Git revision, validated config,
recorded dependency versions, and unchanged source bytes should reproduce the
same structural content. Use `unit_key`, not the internal integer `id`, as the
stable text-unit identity. Important limits are:

1. EUR-Lex content can change post-publication (corrigenda, consolidation updates). Re-running later may pick up newer versions.
2. Docling conversion deadlines are wall-clock based. Machine load can decide whether a difficult PDF completes or receives a queryable PyMuPDF fallback suffix.
3. Parallel completion order can change internal surrogate IDs even when `unit_key` and content are identical.

</details>

<details>
<summary><strong>How do I extend an existing run to newer legislation?</strong></summary>

Update `end_date` in the YAML and re-run **without** `--fresh`. The checkpoint table will skip the docs already processed and only fetch the new ones. Run `eurlex-builder enrich` afterwards to fill enrichment columns for the new docs.

</details>

<details>
<summary><strong>How do I make a clean dataset after extraction changes?</strong></summary>

Use a new `output_directory` for the strongest reproducibility boundary, then
run the current config normally. An empty database is already a fresh run, so
`--fresh` is only needed when deliberately rebuilding the selected documents in
an existing database. If that rebuild is interrupted, resume without `--fresh`.
Commit the extraction changes before starting so the run manifest records a
clean, exact Git revision.

Raw HTML is retained only when `store_raw_html: true`; downloaded PDFs and
Docling's intermediate output are not cached. A clean rebuild therefore
redownloads source documents and re-runs PDF extraction. This is slower, but it
ensures every exported row was produced by the same package version and config.
Run `eurlex-builder validate <db>` after the build and enrichment steps.

For the one-off migration from the pre-isolation PDF extractor, follow
[PDF isolation migration and repair](https://github.com/tseidl/eurlex-builder/blob/main/docs/pdf-isolation-repair.md). It records
the affected CELEX IDs, makes incomplete repair state queryable, and prevents a
later unavailable source response from silently preserving suspect PDF output.

</details>

<details>
<summary><strong>What happens to documents the pipeline can't fetch?</strong></summary>

They stay in `works` as rows with empty text columns and an entry in `missing_content.tsv`. This keeps the dataset transparent — a missing row is worse than a row with NAs, because it silently drops data. Transient request and SPARQL failures are checkpointed as failed instead, so `--retry-failed` can recover them. If content that was fetched previously later becomes unavailable, the stored content is preserved.

</details>

<details>
<summary><strong>Why DuckDB + Parquet rather than SQLite?</strong></summary>

DuckDB writes columnar Parquet natively (no glue code), reads faster than SQLite for the analytical queries researchers actually run, and has direct interop with Polars / Arrow / R. The DuckDB file also acts as a single-file checkpoint store so the pipeline is restart-safe.

</details>

<details>
<summary><strong>How do I cite this in a paper?</strong></summary>

See **Citation** below. If your paper uses the dataset rather than the pipeline directly, please also reference the source: *EUR-Lex / Cellar, Publications Office of the European Union.*

</details>

<details>
<summary><strong>Can I add a custom data source / extractor?</strong></summary>

The sequential extraction core accepts custom `DataSource`, `TextExtractor`, `Store`, and `Checkpoint` implementations through the protocols in `src/eurlex_builder/protocols.py`. The default wiring is `CellarSource` + `HtmlExtractor` + `PdfExtractor` + `DuckDBStore`. Parallel source creation, built-in translation, run manifests, and detailed statistics currently assume the default components; custom implementations should use sequential mode or provide equivalent methods.

</details>

<details>
<summary><strong>Why does descriptive mode miss some documents that the {eurlex} R package finds?</strong></summary>

Descriptive mode filters by CELEX type code (D, R, L) and sector. The `{eurlex}` R package filters by `work_has_resource-type` URIs, a partially overlapping semantic classification. Documents like merger decisions (CELEX type `M`), budget acts (`B`), and sector-5 Parliament documents show up in `{eurlex}` but not in a CELEX-type query. These are absent by design, not a bug. See **Roadmap** for planned resource-type support.

</details>

<details>
<summary><strong>Why does a <code>--fresh</code> re-run produce slightly different row counts for PDF-extracted documents?</strong></summary>

PDF counts can change when Docling's segmentation changes, a document takes the PyMuPDF fallback, or a parser fix changes structural recognition. Check `content_source` and the run manifest for the extraction path and software versions. Compare the preserved `full_text` as well as unit counts; matching counts alone do not establish complete or correctly ordered text.

</details>

<details>
<summary><strong>What is the translate-before-extract fallback?</strong></summary>

For non-English legislative PDFs, the pipeline can translate the extracted markdown to English via Opus-MT and re-parse it when requested structures are missing. This includes fewer than three requested recitals or no requested articles. The translated parse must add at least one requested identifier, retain the existing identifiers in order within each structure type and preserve known article subdivision coordinates. Translation is all-or-nothing under the same quality guards used by the standalone command. Affected rows are marked with `content_source` ending in `__translated` and have `text_translated` pre-filled.

The extractor recognises article headings, recital openers and signature
and annex boundaries directly in French, German, Italian, Dutch and Spanish.
This retains source-language structure even if translation fails. See the
[PDF recovery validation](https://github.com/tseidl/eurlex-builder/blob/main/docs/pdf-preamble-review-2026-09-17.md).

</details>

<details>
<summary><strong>How are two-column PDFs handled?</strong></summary>

On older English Official Journal pages, the extractor checks page geometry
against the text layer and looks for evidence of reading order in recital,
article and list numbering. It can also reconnect some unnumbered preambles.
The PyMuPDF fallback reads confirmed columns from left to right. When Docling
misplaces a passage, the extractor can use the same PDF to check the proposed
order before moving it. Ambiguous pages keep their original order.

This needs a usable text layer. Scans, damaged headings and complex layouts
can still produce incomplete or interleaved text. Check the
[column recovery results](https://github.com/tseidl/eurlex-builder/blob/main/docs/pdf-column-review-2026-12-14.md)
for examples and remaining errors.

</details>

---

## Verification status

The configuration accepts six document types plus raw CELEX IDs, but they are not equally validated. A smoke test (July 2026, v0.1.0, 17 documents spanning 1962–2021; full report in [docs/doc-type-verification.md](https://github.com/tseidl/eurlex-builder/blob/main/docs/doc-type-verification.md)) established:

| Document type | Status |
|---|---|
| **Regulations, directives, decisions** | **Validated.** Repeated full-corpus runs with structural QA against official documents. This is the path the accompanying paper is built on. |
| **Communications (DC)** | Verified for single-stream HTML across eras (88–98% text coverage). Known gaps: HTTP-300 annex streams are not merged into the act stream, and long archival PDFs can fall back to coarse page-scale chunks after a Docling timeout. |
| **Proposals (PC)** | Older samples (1995, 1998) extract nearly completely. Modern legislative-proposal templates (DSA, AI Act era) are **broken**: recitals, article headings, and points use CSS classes the COM extractor does not handle, and separate annex streams are dropped. |
| **Staff working documents (SC)** | Older single-stream samples extract at ~97%. Modern multipart impact assessments are **broken**: the `Numbered-Para` body class is skipped and the second HTML part is discarded entirely. |
| **Case law (sector 6: CJ/CC/CO)** | **Unsupported.** Fixed mode fetches metadata, relations, and full text, but produces zero text units — silently, with exit 0. Descriptive mode cannot discover sector-6 documents at all. |

`eurlex-builder validate` flags the silent-failure cases: a work with stored full text but zero text units is an **error** (exit 1), and a document type outside the supported extraction set is a **warning**; the pipeline also logs a warning at run time when a document has no extractor branch. What validation still cannot measure is extraction *coverage* — a database whose modern proposals silently lost their recitals to unhandled CSS classes passes, because no source-text baseline is stored. Do not read a passing validation as evidence that an unverified document type extracted completely.

---

## Architecture

```
config.yaml (Pydantic-validated)
  ├─ EuroVoc keyword resolution (SPARQL, optional interactive review)
  ├─ Procedure number → CELEX resolution (SPARQL)
  ├─ CELEX ID discovery (SPARQL descriptive query)
  ├─ Per-document processing (parallel or sequential):
  │     metadata fetch         — SPARQL: title, date, relations
  │     content fetch           — REST: XHTML / HTML / PDF (six-language fallback)
  │     text extraction         — lxml: 6 HTML structures + paragraph splitting
  │                               PDF: persistent isolated Docling workers, with
  │                               per-document hard timeouts and pymupdf fallback
  │     translate-before-extract — Opus-MT fallback when a non-English legislative
  │                                PDF misses requested structures. Translates the
  │                                extracted markdown and re-parses from English.
  │     storage                 — DuckDB: works, text_units, relations, checkpoint
  ├─ Translation                — Opus-MT, sequential post-processing
  ├─ Enrichment                 — SPARQL: dates, ELI, procedure, EuroVoc, repeals
  ├─ Export                     — Arrow batches → Parquet (PyArrow) / CSV (Polars)
  └─ Reports                    — missing-content TSV, extraction stats
```

*More on how the six HTML structures are detected and parsed: [extraction approach](https://github.com/tseidl/eurlex-builder/blob/main/docs/extraction-approach-summary.md).*

All data sourced through official EU APIs:
- **SPARQL**: `https://publications.europa.eu/webapi/rdf/sparql`
- **REST**: `https://publications.europa.eu/resource/celex/`

No scraping.

---

## Citation

If you use this package, please cite the accompanying paper and the software:

```bibtex
@misc{seidl_kosti_2026,
  author  = {Seidl, Timo and Kosti, Nir},
  title   = {Mapping Europe's Digital Acquis: A Granular History of EU Digital Policymaking},
  year    = {2026},
  howpublished = {SocArXiv preprint},
  doi     = {10.31235/osf.io/7hv94_v1}
}

@software{eurlex_builder,
  author  = {Seidl, Timo},
  title   = {eurlex-builder: a configurable Python pipeline for EU legislative datasets},
  year    = {2026},
  url     = {https://github.com/tseidl/eurlex-builder},
  doi     = {10.5281/zenodo.21496963}
}
```

The DOI above is the Zenodo *concept DOI*, which always points to the latest release. For reproducibility, cite the *version DOI* of the release you actually used (listed on the Zenodo record) and state the version number. See also [`CITATION.cff`](https://github.com/tseidl/eurlex-builder/blob/main/CITATION.cff).

---

## Authors

- **Timo Seidl** — Assistant Professor, Technical University of Munich
- **Claude (Anthropic)** — Co-author (software design and implementation). Built with [Claude Code](https://claude.ai/code).

## Acknowledgments

- **Sebastian Rein** ([eulex-build](https://github.com/sebastianrein/eulex-build)) for the initial impetus, the YAML-driven configuration architecture, the fixed-vs-descriptive query mode design, EuroVoc keyword filtering, and the structural-decomposition target schema (recitals / articles / annexes + inter-document relations). The package builds on the foundation of his MA thesis on EU legislative data extraction (TUM, 2026).
- The maintainers of [EUR-Lex / Cellar](https://op.europa.eu/), [Docling](https://github.com/DS4SD/docling), [Helsinki-NLP Opus-MT](https://huggingface.co/Helsinki-NLP), [DuckDB](https://duckdb.org/), and [Polars](https://pola.rs/).

## Roadmap

- **Discovery by resource-type, not just CELEX-type.** Today's descriptive mode filters by CELEX type code (D, R, L) + sector. EUR-Lex also exposes `work_has_resource-type` URIs (`DEC`, `DEC_IMPL`, `DEC_DEL`, `REG_FINANC`, …) which form a *semantic* classification overlapping but not identical to the CELEX letter. Adding `type_basis: celex | resource_type | both` to the YAML — with explicit per-doc-type `resource_types` lists — would let researchers opt into broader sets (e.g. merger decisions with CELEX-type `M`, budget decisions with `B`, framework decisions, joint decisions). Default stays CELEX so existing configs reproduce the same corpus.
- **Modern COM-template support.** The July 2026 smoke test (see **Verification status**) found that current proposal and impact-assessment templates use CSS classes the COM extractor skips (`li ManualConsidrant` recitals, `Titrearticle` article headings, `li Point*`, `li Numbered-Para`), and that HTTP-300 multipart representations are truncated to the first stream (annexes and part-2 files are never fetched). Fixing both would make DSA/AI-Act-era proposals and impact assessments extractable.
- **Case-law extraction (sector 6).** CJ/CC/CO documents currently map to `unknown` and yield zero text units. Judgments have their own stable structure (grounds, decision on costs, operative part) that a dedicated extractor could target; descriptive mode would also need case-law entries in the `document_types` mapping.
- **Dataset linkage layer.** Left-join helpers to enrich our `works` table with EUPROPS (manually curated text resource), EUPLEX (complexity indicators), and EUPOL (policy domain coding) via CELEX ID — combining their derived columns with our structured text for the same acts.
- **Pittsburgh Archive fallback** ([Archive of European Integration](https://aei.pitt.edu/)) as a secondary content source for documents that EUR-Lex cannot serve. The Pittsburgh archive holds digitised early-period European Community materials (1950s–1990s) that occasionally fill EUR-Lex gaps.
- **Gated OCR/VLM fallback for the residual failure set.** Keep OCR disabled by default and consider it only when official HTML is absent or low-information and Docling/PyMuPDF fails to recover the requested structure. Start with a bounded canary, record model/version/input/output hashes and cost, emit faithful Markdown, and accept it only when the existing deterministic parser gains a requested structure without regressions. Benchmark managed [Mistral OCR](https://docs.mistral.ai/models/model-cards/ocr-4-0) against local [GLM-OCR](https://github.com/zai-org/GLM-OCR) before selecting a backend.
- **Incremental update mode** — delta runs that fetch only acts adopted since the last completed run.

## License

MIT
