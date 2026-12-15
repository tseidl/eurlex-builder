"""Export DuckDB tables in bounded Arrow batches."""

from __future__ import annotations

import logging
from collections.abc import Sequence
from contextlib import ExitStack
from pathlib import Path
from tempfile import TemporaryDirectory

logger = logging.getLogger("eurlex_builder")

TABLES = ["works", "text_units", "relations", "eurovoc"]
_BATCH_ROWS = 2048


def export_tables(
    conn, output_dir: str, formats: Sequence[str], *, tables: Sequence[str] = TABLES,
) -> None:
    """Stage complete tables before replacing any existing export."""
    import polars as pl
    import pyarrow.parquet as pq

    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)
    conn.execute("SET arrow_large_buffer_size = true")

    with TemporaryDirectory(dir=out) as folder:
        stage = Path(folder)
        for table in tables:
            # DuckDB 2 copies rows when converting a DB-API result to Arrow.
            result = conn.sql(f"SELECT * FROM {table}")
            if hasattr(result, "to_arrow_reader"):
                reader = result.to_arrow_reader(_BATCH_ROWS)
            else:  # DuckDB before 1.5
                reader = result.record_batch(_BATCH_ROWS)

            with ExitStack() as stack:
                stack.enter_context(reader)
                parquet = csv = None
                if "parquet" in formats:
                    parquet = stack.enter_context(pq.ParquetWriter(
                        stage / f"{table}.parquet", reader.schema, compression="zstd",
                    ))
                if "csv" in formats:
                    csv = stack.enter_context((stage / f"{table}.csv").open("wb"))
                    pl.DataFrame(reader.schema.empty_table()).write_csv(csv)
                count = 0
                for batch in reader:
                    if parquet is not None:
                        parquet.write_batch(batch)
                    if csv is not None:
                        pl.DataFrame(batch).write_csv(csv, include_header=False)
                    count += batch.num_rows
                logger.info("Exported %s (%d rows)", table, count)

        for path in stage.iterdir():
            path.replace(out / path.name)
