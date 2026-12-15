"""CLI argument validation tests."""

from __future__ import annotations

import pytest

from eurlex_builder import cli


def test_run_limit_is_forwarded(monkeypatch):
    received = {}

    def fake_run(config_path, *, resume, retry_failed, limit):
        received.update({
            "config_path": config_path,
            "resume": resume,
            "retry_failed": retry_failed,
            "limit": limit,
        })

    monkeypatch.setattr(cli, "_run", fake_run)
    cli.main(["run", "config.yaml", "--limit", "500"])

    assert received == {
        "config_path": "config.yaml",
        "resume": True,
        "retry_failed": False,
        "limit": 500,
    }


def test_run_limit_rejects_fresh(monkeypatch):
    monkeypatch.setattr(cli, "_run", lambda *args, **kwargs: None)

    with pytest.raises(SystemExit) as exc_info:
        cli.main(["run", "config.yaml", "--fresh", "--limit", "1"])

    assert exc_info.value.code == 2


@pytest.mark.parametrize("value", ["0", "-1"])
def test_run_limit_must_be_positive(value):
    with pytest.raises(SystemExit) as exc_info:
        cli.main(["run", "config.yaml", "--limit", value])

    assert exc_info.value.code == 2


def test_fresh_rejects_retry_before_opening_config():
    with pytest.raises(SystemExit) as exc_info:
        cli.main(["run", "missing.yaml", "--fresh", "--retry-failed"])
    assert exc_info.value.code == 2


def test_status_read_only_no_schema_creation_or_migration(tmp_path, capsys):
    import duckdb

    db = tmp_path / "legacy.duckdb"
    with duckdb.connect(str(db)) as conn:
        conn.execute("CREATE TABLE _checkpoint (celex_id VARCHAR, status VARCHAR, error VARCHAR)")
        conn.execute("INSERT INTO _checkpoint VALUES ('X', 'failed', 'offline')")
    before = db.read_bytes()
    cli.main(["status", str(db)])
    assert db.read_bytes() == before
    assert "X: offline" in capsys.readouterr().out

    other = tmp_path / "other.duckdb"
    duckdb.connect(str(other)).close()
    before = other.read_bytes()
    with pytest.raises(SystemExit, match="Cannot read checkpoints"):
        cli.main(["status", str(other)])
    assert other.read_bytes() == before


@pytest.mark.parametrize("parallel", [False, True])
@pytest.mark.parametrize("all_failed", [False, True])
def test_enrichment_failures_exit_one_and_remain_resumable(
    store, tmp_path, monkeypatch, capsys, parallel, all_failed,
):
    from eurlex_builder import enrich

    for celex in ("A", "B"):
        store.save_work({"celex_id": celex})
    export = tmp_path / "works.parquet"
    export.write_bytes(b"existing")
    calls = []

    def fetch(celex_id, query, categories):
        calls.append(celex_id)
        if all_failed or celex_id == "A":
            raise RuntimeError("offline")
        return {"celex_id": celex_id, "metadata": {"author": "COM"}, "relations": [], "eurovoc": []}

    monkeypatch.setattr(enrich, "_enrich_one", fetch)
    cmd = ["enrich", store.db_path, "--select", "metadata"]
    if parallel:
        cmd.append("--parallel")
    with pytest.raises(SystemExit) as exc:
        cli.main(cmd)
    assert exc.value.code == 1
    assert "not refreshed" in capsys.readouterr().err
    assert export.read_bytes() == b"existing"
    assert store.conn.execute(
        "SELECT celex_id FROM _enrichment_checkpoint"
    ).fetchall() == ([] if all_failed else [("B",)])
    calls.clear()

    def retry(celex_id, query, categories):
        calls.append(celex_id)
        return {"celex_id": celex_id, "metadata": {}, "relations": [], "eurovoc": []}

    monkeypatch.setattr(enrich, "_enrich_one", retry)
    cli.main(cmd)
    assert sorted(calls) == (["A", "B"] if all_failed else ["A"])


def test_standalone_translation_warns_about_existing_exports(store, tmp_path, monkeypatch, capsys):
    monkeypatch.setattr("eurlex_builder.translate.translate_database", lambda *a, **k: None)
    (tmp_path / "text_units.csv").write_text("prior export")
    cli.main(["translate", store.db_path])
    assert "not refreshed" in capsys.readouterr().err
