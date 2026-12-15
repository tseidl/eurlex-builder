"""Bounded export and in-database extraction statistics."""

from __future__ import annotations

import logging

import duckdb
import polars as pl
import pytest

from eurlex_builder.pipeline import Pipeline
from eurlex_builder.storage import export


def test_batched_export_preserves_schema_values_and_empty_tables(store, tmp_path, monkeypatch):
    monkeypatch.setattr(export, "_BATCH_ROWS", 2)
    for i, text in enumerate(['quoted "text",\nline two', "é漢字", "", None, "A" * 10000]):
        store.save_work({"celex_id": str(i), "full_text": text, "date_adopted": "1997-02-26"})
    store.conn.execute("UPDATE works SET enriched_at = '2020-05-01 01:02:03.456789', is_in_force = true")
    store.export(str(tmp_path), ["parquet", "csv"])
    for table in export.TABLES:
        expected = store.conn.execute(f"SELECT * FROM {table}").pl()
        actual = pl.read_parquet(tmp_path / f"{table}.parquet")
        assert expected.equals(actual)
        assert expected.schema == actual.schema
        assert (tmp_path / f"{table}.csv").read_bytes() == expected.write_csv().encode()


def test_export_failure_before_completion_keeps_previous_files(store, tmp_path):
    path = tmp_path / "works.parquet"
    path.write_bytes(b"previous")
    with pytest.raises(duckdb.Error):
        export.export_tables(
            store.conn, str(tmp_path), ["parquet", "csv"], tables=["works", "missing"],
        )
    assert path.read_bytes() == b"previous"
    assert not (tmp_path / "works.csv").exists()


def test_extraction_statistics_count_empty_structured_and_body_only(store, caplog):
    for celex, text, units in [
        ("A", "Article", ["article"]), ("B", "Body", ["body"]),
        ("C", "None", []), ("D", "", []), ("E", None, ["body"]),
        ("F", "Both", ["article", "body"]), ("G", "Declaration", []),
    ]:
        doc_type = "unknown" if celex == "G" else "directive"
        store.save_work({"celex_id": celex, "document_type": doc_type, "full_text": text})
        store.save_text_units(celex, [{"type": kind, "text": "test"} for kind in units])
    pipeline = Pipeline(None, None, [], store, store)
    with caplog.at_level(logging.INFO, logger="eurlex_builder"):
        pipeline._report_extraction_stats()
    assert "Total documents: 7" in caplog.text
    assert "Documents with full text but zero units: 2" in caplog.text
    assert "Documents with no full text: 2" in caplog.text
    assert "R/L/D with full text but no structured units: 2" in caplog.text
    assert "R/L/D with body-only fallback: 2" in caplog.text
    assert "NULL: 2" in caplog.text
