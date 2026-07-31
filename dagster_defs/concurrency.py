"""Phase 0 decision 4.2: DuckDB is single-writer, so serialise the writers.

DuckDB takes an exclusive lock on the database file. If Dagster materialises two
DuckDB-writing assets in parallel they will contend for that lock and the run
fails with an IO error. This is configured here, in Phase 0, so it is enforced
from the very first asset rather than discovered at Phase 6.

Approach: a tag-based concurrency limit on the multiprocess executor. Assets that
write to DuckDB carry the DUCKDB_WRITER tag; the executor allows at most one
tagged op in flight at a time. Everything untagged (simulation replicates, plot
rendering, report building) still parallelises freely, which the alternative
fix -- forcing a single-threaded executor for the whole job -- would have thrown
away.

Usage in Phase 6:

    from dagster import asset
    from dagster_defs.concurrency import DUCKDB_WRITER_TAGS, ENDOGENEITY_EXECUTOR

    @asset(op_tags=DUCKDB_WRITER_TAGS)
    def sessionized_events(): ...

    defs = Definitions(assets=[...], executor=ENDOGENEITY_EXECUTOR)
"""

from __future__ import annotations

from dagster import multiprocess_executor

# Tag key/value marking an asset as a DuckDB writer.
DUCKDB_WRITER_TAG_KEY = "endogeneity/duckdb_writer"
DUCKDB_WRITER_TAG_VALUE = "true"

# Spread onto any asset that opens the DuckDB file for writing.
DUCKDB_WRITER_TAGS = {DUCKDB_WRITER_TAG_KEY: DUCKDB_WRITER_TAG_VALUE}

# Overall parallelism for work that does NOT touch DuckDB.
MAX_CONCURRENT = 4

ENDOGENEITY_EXECUTOR = multiprocess_executor.configured(
    {
        "max_concurrent": MAX_CONCURRENT,
        "tag_concurrency_limits": [
            {
                "key": DUCKDB_WRITER_TAG_KEY,
                "value": DUCKDB_WRITER_TAG_VALUE,
                "limit": 1,  # <-- the whole point: one DuckDB writer at a time
            }
        ],
    }
)
