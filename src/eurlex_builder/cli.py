"""Command-line interface for eurlex-builder."""

from __future__ import annotations

import argparse
import sys

from eurlex_builder import __version__


def _positive_int(value: str) -> int:
    parsed = int(value)
    if parsed < 1:
        raise argparse.ArgumentTypeError("must be at least 1")
    return parsed


def _nonnegative_int(value: str) -> int:
    parsed = int(value)
    if parsed < 0:
        raise argparse.ArgumentTypeError("must be at least 0")
    return parsed


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        prog="eurlex-builder",
        description="Build research-ready datasets from EU legislative data.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = parser.add_subparsers(dest="command")

    # run subcommand
    run_parser = sub.add_parser("run", help="Run the pipeline with a config file.")
    run_parser.add_argument("config", help="Path to YAML configuration file.")
    run_parser.add_argument(
        "--fresh",
        action="store_true",
        help="Clear selected checkpoints and re-process those documents.",
    )
    run_parser.add_argument(
        "--retry-failed", action="store_true",
        help="Resume pending and failed documents (also the default).",
    )
    run_parser.add_argument(
        "--limit",
        type=_positive_int,
        help="Process at most this many remaining documents (for resumable canaries).",
    )

    # status subcommand
    status_parser = sub.add_parser("status", help="Show pipeline checkpoint status.")
    status_parser.add_argument("db", help="Path to DuckDB database file.")

    # translate subcommand
    translate_parser = sub.add_parser(
        "translate", help="Translate non-English text units to English."
    )
    translate_parser.add_argument("db", help="Path to DuckDB database file.")
    translate_parser.add_argument(
        "--max-full-text-chars", type=_nonnegative_int, default=100_000,
        help="Skip full_text translation for documents longer than this "
        "(default: 100000). Text units are still translated. Set to 0 to disable.",
    )
    translate_parser.add_argument(
        "--no-full-text", action="store_true",
        help="Skip works.full_text translation entirely (only translate text_units).",
    )
    translate_parser.add_argument(
        "--no-text-units", action="store_true",
        help="Skip text_units.text translation entirely (only translate works.full_text).",
    )
    translate_parser.add_argument(
        "--retry-rejected", action="store_true",
        help="Retry translations previously rejected by quality guards.",
    )

    # enrich subcommand
    enrich_parser = sub.add_parser(
        "enrich", help="Enrich documents with additional SPARQL metadata."
    )
    enrich_parser.add_argument("db", help="Path to DuckDB database file.")
    enrich_parser.add_argument(
        "--select", nargs="+", default=["all"],
        choices=["all", "metadata", "relations", "eurovoc"],
        help="Categories to enrich (default: all).",
    )
    enrich_parser.add_argument("--parallel", action="store_true", help="Fetch SPARQL in parallel.")
    enrich_parser.add_argument("--max-workers", type=_positive_int, default=4, help="Number of parallel workers (default: 4).")
    enrich_parser.add_argument("--force", action="store_true", help="Re-enrich already enriched documents.")

    validate_parser = sub.add_parser(
        "validate", help="Validate dataset integrity without modifying the database."
    )
    validate_parser.add_argument("db", help="Path to DuckDB database file.")

    multilingual_parser = sub.add_parser(
        "multilingual", help="Extract official language versions into a separate dataset."
    )
    multilingual_parser.add_argument(
        "db", help="Existing dataset (read-only source of CELEX IDs)."
    )
    multilingual_parser.add_argument(
        "--languages", nargs="+", required=True,
        help="Official EU language codes, e.g. eng deu fra (en de fr also accepted).",
    )
    multilingual_parser.add_argument(
        "--output-directory",
        help="Separate output directory (default: <database-name>-multilingual).",
    )
    multilingual_parser.add_argument(
        "--formats", nargs="+", choices=["parquet", "csv"], default=["parquet"],
    )
    multilingual_parser.add_argument(
        "--limit", type=_positive_int,
        help="Process at most this many remaining documents, across requested languages.",
    )
    multilingual_parser.add_argument(
        "--retry-unavailable", action="store_true",
        help="Retry unavailable or unsupported HTML; failed requests are retried automatically.",
    )

    args = parser.parse_args(argv)

    if args.command == "run":
        if args.fresh and args.limit:
            run_parser.error("--limit cannot be combined with --fresh")
        if args.fresh and args.retry_failed:
            run_parser.error("--retry-failed cannot be combined with --fresh")
        _run(
            args.config,
            resume=not args.fresh,
            retry_failed=args.retry_failed,
            limit=args.limit,
        )
    elif args.command == "status":
        _status(args.db)
    elif args.command == "translate":
        _translate(
            args.db,
            max_full_text_chars=args.max_full_text_chars,
            translate_full_text=not args.no_full_text,
            translate_text_units=not args.no_text_units,
            retry_rejected=args.retry_rejected,
        )
    elif args.command == "enrich":
        _enrich(args.db, select=args.select, parallel=args.parallel,
                max_workers=args.max_workers, force=args.force)
    elif args.command == "validate":
        _validate(args.db)
    elif args.command == "multilingual":
        _multilingual(
            args.db, languages=args.languages, output_directory=args.output_directory,
            formats=args.formats, limit=args.limit, retry_unavailable=args.retry_unavailable,
        )
    else:
        parser.print_help()
        sys.exit(1)


def _require_db(db_path: str) -> None:
    """Exit with an error if the DuckDB file doesn't exist.

    Without this check, duckdb.connect() would silently create a new empty
    database at a mistyped path.
    """
    from pathlib import Path
    if not Path(db_path).exists():
        sys.exit(f"Error: database file not found: {db_path}")


def _multilingual(db_path: str, **kwargs) -> None:
    """Run the optional official-language export without modifying the input dataset."""
    _require_db(db_path)
    import logging
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    from eurlex_builder.multilingual import extract_multilingual_database
    try:
        result = extract_multilingual_database(db_path, **kwargs)
    except ValueError as exc:
        raise SystemExit(f"Error: {exc}") from exc
    print(f"Multilingual output: {result.output_directory}")
    print(
        f"Extracted: {result.extracted}; skipped: {result.skipped}; "
        f"unavailable: {result.unavailable}; unsupported: {result.unsupported}; failed: {result.failed}"
    )
    if result.failed:
        raise SystemExit(1)


def _run(
    config_path: str,
    *,
    resume: bool = False,
    retry_failed: bool = False,
    limit: int | None = None,
) -> None:
    from eurlex_builder.errors import SelectionError
    from eurlex_builder.pipeline import Pipeline

    pipeline = Pipeline.from_config_file(config_path)
    try:
        outcome = pipeline.run(resume=resume, retry_failed=retry_failed, limit=limit)
    except SelectionError as exc:
        raise SystemExit(f"Error: {exc}") from exc
    if outcome.failed:
        raise SystemExit(1)


def _translate(
    db_path: str,
    *,
    max_full_text_chars: int = 100_000,
    translate_full_text: bool = True,
    translate_text_units: bool = True,
    retry_rejected: bool = False,
) -> None:
    _require_db(db_path)
    import logging
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    from eurlex_builder.translate import translate_database
    translate_database(
        db_path,
        translate_full_text=translate_full_text,
        translate_text_units=translate_text_units,
        max_full_text_chars=max_full_text_chars,
        retry_rejected=retry_rejected,
    )
    _warn_existing_exports(db_path)


def _warn_existing_exports(db_path: str) -> None:
    """Standalone commands cannot assume ownership of adjacent files."""
    from pathlib import Path

    from eurlex_builder.storage.export import TABLES

    folder = Path(db_path).parent
    if any((folder / f"{table}.{fmt}").exists() for table in TABLES for fmt in ("csv", "parquet")):
        print(
            "Existing Parquet/CSV files were not refreshed. Read the DuckDB database "
            "for current data or refresh exports before using them.",
            file=sys.stderr,
        )


def _enrich(db_path: str, *, select: list[str], parallel: bool, max_workers: int, force: bool) -> None:
    _require_db(db_path)
    import logging
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    from eurlex_builder.enrich import enrich_database
    categories = {"metadata", "relations", "eurovoc"} if "all" in select else set(select)
    failures = enrich_database(db_path, categories=categories, parallel=parallel,
                               max_workers=max_workers, force=force)
    _warn_existing_exports(db_path)
    if failures:
        print(f"Enrichment failed for {failures} document(s).", file=sys.stderr)
        raise SystemExit(1)


def _status(db_path: str) -> None:
    _require_db(db_path)
    import duckdb

    from eurlex_builder.storage.duckdb import checkpoint_summary

    try:
        with duckdb.connect(db_path, read_only=True) as conn:
            summary = checkpoint_summary(conn)
    except duckdb.Error as exc:
        raise SystemExit(f"Cannot read checkpoints in {db_path}: {exc}") from exc
    print(f"Processed: {summary['processed']}")
    print(f"Failed:    {summary['failed']}")
    if summary["failed_details"]:
        print("\nFailed documents:")
        for celex_id, error in summary["failed_details"].items():
            print(f"  {celex_id}: {error}")


def _validate(db_path: str) -> None:
    _require_db(db_path)
    from eurlex_builder.validate import validate_database

    issues = validate_database(db_path)
    if not issues:
        print("Validation passed: no integrity issues found.")
        return

    for issue in issues:
        detail = f" ({issue['detail']})" if issue.get("detail") else ""
        print(
            f"{str(issue['severity']).upper()}: {issue['code']} "
            f"[{issue['count']}]{detail}"
        )
    if any(issue["severity"] == "error" for issue in issues):
        raise SystemExit(1)
