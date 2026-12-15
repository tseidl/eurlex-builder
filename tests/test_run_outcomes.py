"""Check selection and invocation outcomes through real storage and exports."""

from __future__ import annotations

from unittest.mock import Mock

import duckdb
import polars as pl
import pytest

from eurlex_builder.cli import main
from eurlex_builder.config import Config
from eurlex_builder.errors import SelectionError, TransientSourceError
from eurlex_builder.extractors.html import HtmlExtractor
from eurlex_builder.pipeline import Pipeline, RunResult
from eurlex_builder.storage.duckdb import DuckDBStore


class _Source:
    """Serve two documents without HTTP or optional model dependencies."""

    def __init__(self, failed_ids=()):
        self.failed_ids = set(failed_ids)
        self.session = Mock()

    def fetch_metadata(self, celex_id):
        if celex_id in self.failed_ids:
            raise TransientSourceError("Temporary metadata failure")
        return {"celex_id": celex_id, "document_type": "regulation"}

    def fetch_content(self, celex_id):
        return b'<html><body><div id="art_1"><p>Operative text.</p></div></body></html>', "html", "eng"

    def fetch_pdf(self, celex_id):
        return None


def _make_pipeline(tmp_path, monkeypatch, *, parallel=False, failed_ids=()):
    """Use real DuckDB writes and exports with deterministic source responses."""
    config = Config.model_validate({
        "data": {"mode": "fixed", "celex_ids": ["32020R0001", "32020R0002"]},
        "processing": {
            "parallel": parallel,
            "include_relations": False,
            "include_eurovoc": False,
            "translation": {"translate_full_text": False, "translate_text_units": False},
        },
        "output": {"output_directory": str(tmp_path)},
    })
    store = DuckDBStore(str(tmp_path / "eurlex_builder.duckdb"))
    pipeline = Pipeline(config, _Source(failed_ids), [HtmlExtractor()], store, store)
    monkeypatch.setattr(pipeline, "_setup_logging", lambda: None)
    monkeypatch.setattr("eurlex_builder.sources.cellar.CellarSource", lambda: _Source(failed_ids))
    return pipeline


@pytest.mark.parametrize("parallel", [False, True])
@pytest.mark.parametrize("failed_ids", [[], ["32020R0002"], ["32020R0001", "32020R0002"]])
def test_cli_reports_invocation_failures_after_persisting_results(tmp_path, monkeypatch, parallel, failed_ids):
    pipeline = _make_pipeline(tmp_path, monkeypatch, parallel=parallel, failed_ids=failed_ids)
    # An unrelated historical failure must not change this invocation's outcome.
    pipeline.checkpoint.mark_failed("31999R0001", "Historical failure")
    monkeypatch.setattr(Pipeline, "from_config_file", lambda path: pipeline)

    if failed_ids:
        with pytest.raises(SystemExit) as error:
            main(["run", "unused.yaml"])
        assert error.value.code == 1
    else:
        main(["run", "unused.yaml"])

    expected_status = "complete_with_failures" if failed_ids else "complete"
    with duckdb.connect(str(tmp_path / "eurlex_builder.duckdb"), read_only=True) as conn:
        assert conn.execute("SELECT status FROM dataset_runs").fetchone()[0] == expected_status
        assert conn.execute("SELECT count(*) FROM works").fetchone()[0] == 2 - len(failed_ids)
        assert conn.execute("SELECT count(*) FROM _checkpoint WHERE status='failed'").fetchone()[0] == 1 + len(failed_ids)
    assert pl.read_parquet(tmp_path / "works.parquet").height == 2 - len(failed_ids)


def test_api_result_counts_only_documents_attempted_with_limit(tmp_path, monkeypatch):
    pipeline = _make_pipeline(tmp_path, monkeypatch, failed_ids=["32020R0002"])
    pipeline.checkpoint.mark_failed("32020R0002", "Previous failure")

    assert pipeline.run(resume=True, limit=1) == RunResult(processed=1)

    pipeline = _make_pipeline(tmp_path, monkeypatch)
    pipeline.checkpoint.mark_processed("32020R0002")
    assert pipeline.run(resume=True) == RunResult()


@pytest.mark.parametrize("parallel", [False, True])
def test_document_and_processed_checkpoint_rollback_together(tmp_path, monkeypatch, parallel):
    pipeline = _make_pipeline(tmp_path, monkeypatch, parallel=parallel)
    store = pipeline.store
    celex_id = "32020R0001"
    store.save_work({"celex_id": celex_id, "full_text": "previous work"})
    store.save_text_units(celex_id, [{"type": "body", "text": "previous units"}])
    store.mark_processed(celex_id)
    mark_processed = store.mark_processed

    def fail_after_checkpoint(cid):
        mark_processed(cid)
        if cid == celex_id:
            raise RuntimeError("interrupted save")

    monkeypatch.setattr(store, "mark_processed", fail_after_checkpoint)
    assert pipeline.run(resume=False) == RunResult(processed=1, failed=1)
    with duckdb.connect(store.db_path, read_only=True) as conn:
        assert conn.execute(
            """SELECT full_text, text, status, error, settings_json
               FROM works JOIN text_units USING (celex_id) JOIN _checkpoint USING (celex_id)
               LEFT JOIN _extraction_settings USING (celex_id) WHERE celex_id = ?""",
            [celex_id],
        ).fetchone() == ("previous work", "previous units", "failed", "interrupted save", None)
    assert pl.read_parquet(tmp_path / "works.parquet").filter(
        pl.col("celex_id") == celex_id
    )["full_text"].to_list() == ["previous work"]


def test_document_interrupt_rolls_back_first_insert(tmp_path, monkeypatch):
    pipeline = _make_pipeline(tmp_path, monkeypatch)
    store = pipeline.store
    monkeypatch.setattr(store, "mark_processed", Mock(side_effect=KeyboardInterrupt))
    with pytest.raises(KeyboardInterrupt):
        pipeline.run(resume=True)
    with duckdb.connect(store.db_path, read_only=True) as conn:
        for table in ("works", "text_units", "_checkpoint", "_extraction_settings"):
            assert conn.execute(f"SELECT count(*) FROM {table}").fetchone()[0] == 0
        assert conn.execute("SELECT status FROM dataset_runs").fetchone()[0] == "failed"


def test_retry_retains_unattempted_failures_and_disallows_fresh(tmp_path, monkeypatch):
    pipeline = _make_pipeline(tmp_path, monkeypatch)
    store = pipeline.store
    for celex_id in ("32020R0001", "32020R0002", "31999R0001"):
        store.mark_failed(celex_id, "outage")
    with pytest.raises(ValueError, match="fresh"):
        pipeline.run(resume=False, retry_failed=True)
    assert pipeline.run(retry_failed=True, limit=1) == RunResult(processed=1)
    with duckdb.connect(store.db_path, read_only=True) as conn:
        assert dict(conn.execute("SELECT celex_id, status FROM _checkpoint").fetchall()) == {
            "32020R0001": "processed", "32020R0002": "failed", "31999R0001": "failed",
        }


def test_resume_checks_settings_before_skipping_or_adding_works(tmp_path, monkeypatch):
    pipeline = _make_pipeline(tmp_path, monkeypatch)
    assert pipeline.run(resume=True, limit=1) == RunResult(processed=1)

    for ids in (["32020R0001", "32020R0002"], ["32020R0002"]):
        pipeline = _make_pipeline(tmp_path, monkeypatch)
        pipeline.config.data.celex_ids = ids
        pipeline.config.processing.text_extraction.article_granularity = "point"
        with pytest.raises(SelectionError, match="32020R0001"):
            pipeline.run(resume=True)

    pipeline = _make_pipeline(tmp_path, monkeypatch, parallel=True)
    pipeline.config.metadata.project_name = "Extended dataset"
    pipeline.config.data.celex_ids.append("32020R0003")
    assert pipeline.run(resume=True) == RunResult(processed=2)


def test_fresh_unavailable_refetch_preserves_old_settings_until_success(tmp_path, monkeypatch):
    from eurlex_builder.validate import _validate_connection

    pipeline = _make_pipeline(tmp_path, monkeypatch)
    assert pipeline.run(resume=True) == RunResult(processed=2)

    pipeline = _make_pipeline(tmp_path, monkeypatch)
    export = Mock(wraps=pipeline.store.export)
    monkeypatch.setattr(pipeline.store, "export", export)
    pipeline.config.processing.text_extraction.article_granularity = "point"
    original = pipeline.source.fetch_content
    monkeypatch.setattr(
        pipeline.source, "fetch_content",
        lambda cid: None if cid == "32020R0002" else original(cid),
    )
    assert pipeline.run(resume=False) == RunResult(processed=1, failed=1)
    export.assert_not_called()
    with duckdb.connect(pipeline.store.db_path, read_only=True) as conn:
        assert "mixed_extraction_settings" in {i["code"] for i in _validate_connection(conn)}
        assert conn.execute(
            """SELECT status, settings_json::JSON->>'article_granularity', text
               FROM _checkpoint JOIN _extraction_settings USING (celex_id)
               JOIN text_units USING (celex_id) WHERE celex_id = '32020R0002'"""
        ).fetchone() == ("failed", "article", "Operative text.")

    pipeline = _make_pipeline(tmp_path, monkeypatch)
    pipeline.config.processing.text_extraction.article_granularity = "point"
    pipeline.config.data.celex_ids = ["32020R0001"]
    with pytest.raises(SelectionError, match="32020R0002"):
        pipeline.run(resume=True)

    pipeline = _make_pipeline(tmp_path, monkeypatch)
    pipeline.config.processing.text_extraction.article_granularity = "point"
    assert pipeline.run(resume=True) == RunResult(processed=1)
    with duckdb.connect(pipeline.store.db_path, read_only=True) as conn:
        assert "mixed_extraction_settings" not in {i["code"] for i in _validate_connection(conn)}


def test_legacy_rows_warn_without_inventing_settings(tmp_path, monkeypatch, caplog):
    pipeline = _make_pipeline(tmp_path, monkeypatch)
    store = pipeline.store
    store.save_work({"celex_id": "32020R0001", "full_text": "legacy"})
    store.mark_processed("32020R0001")
    assert pipeline.run(resume=True) == RunResult(processed=1)
    assert "Cannot verify extraction settings for 1 existing work" in caplog.text
    with duckdb.connect(store.db_path, read_only=True) as conn:
        assert conn.execute("SELECT celex_id FROM _extraction_settings").fetchall() == [
            ("32020R0002",),
        ]


def test_interrupted_fresh_run_can_resume_with_new_extraction_settings(tmp_path, monkeypatch):
    pipeline = _make_pipeline(tmp_path, monkeypatch)
    assert pipeline.run(resume=True) == RunResult(processed=2)
    pipeline = _make_pipeline(tmp_path, monkeypatch)
    pipeline.config.processing.text_extraction.include_recitals = False
    original = pipeline.source.fetch_content

    def interrupt_second_fetch(celex_id):
        if celex_id == "32020R0002":
            raise KeyboardInterrupt
        return original(celex_id)

    monkeypatch.setattr(pipeline.source, "fetch_content", interrupt_second_fetch)
    with pytest.raises(KeyboardInterrupt):
        pipeline.run(resume=False)

    pipeline = _make_pipeline(tmp_path, monkeypatch)
    pipeline.config.processing.text_extraction.include_recitals = False
    assert pipeline.run(resume=True) == RunResult(processed=1)
    with duckdb.connect(pipeline.store.db_path, read_only=True) as conn:
        assert conn.execute(
            """SELECT count(*), count(DISTINCT settings_json) FROM _extraction_settings
               JOIN _checkpoint USING (celex_id) WHERE status = 'processed'"""
        ).fetchone() == (2, 1)


@pytest.mark.parametrize("review", ["no_matches", "reject_all", "accept", "no_filter"])
def test_eurovoc_selection_never_silently_broadens_query(tmp_path, monkeypatch, review):
    source = Mock()
    matches = {} if review == "no_matches" else {"http://eurovoc.europa.eu/1": {"privacy"}}
    source.resolve_eurovoc_keywords.return_value = {"privacy": matches}
    source.resolve_celex_ids.return_value = ["32020R0001"]
    monkeypatch.setattr("eurlex_builder.eurovoc_review.review_eurovoc_matches", lambda *args: [])
    config = Config.model_validate({
        "data": {
            "mode": "descriptive", "document_types": ["regulation"],
            "start_date": "2020-01-01", "end_date": "2020-12-31",
            "filter_keywords": [] if review == "no_filter" else ["privacy"],
        },
        "processing": {"automated_mode": review != "reject_all"},
        "output": {"output_directory": str(tmp_path)},
    })
    store = DuckDBStore(str(tmp_path / "eurlex_builder.duckdb"))
    pipeline = Pipeline(config, source, [], store, store)
    monkeypatch.setattr(pipeline, "_setup_logging", lambda: None)
    store.mark_failed("32020R0001", "Keep checkpoint on failed selection")

    if review in {"no_matches", "reject_all"}:
        with pytest.raises(SelectionError, match="filter_keywords"):
            pipeline.run(retry_failed=True)
        source.resolve_celex_ids.assert_not_called()
        with duckdb.connect(store.db_path, read_only=True) as conn:
            assert conn.execute("SELECT status FROM _checkpoint").fetchone()[0] == "failed"
            assert conn.execute("SELECT status FROM dataset_runs").fetchone()[0] == "failed"
    else:
        try:
            assert pipeline._resolve_ids() == ["32020R0001"]
            expected = None if review == "no_filter" else ["http://eurovoc.europa.eu/1"]
            assert source.resolve_celex_ids.call_args.kwargs["eurovoc_uris"] == expected
        finally:
            store.close()
