"""Land one snapshot of the feeds in the bronze Iceberg table.

Uses PyIceberg: two small files every 15 minutes do not justify starting Spark.

    python -m lakehouse.ingest [--run-at 2026-12-25T10:00Z] [--synthetic] [--broken]
"""
import argparse
import os
from datetime import datetime, timezone

import pyarrow as pa
from pyiceberg.catalog import Catalog, load_catalog
from pyiceberg.expressions import EqualTo
from pyiceberg.partitioning import PartitionField, PartitionSpec
from pyiceberg.schema import Schema
from pyiceberg.transforms import DayTransform
from pyiceberg.types import NestedField, StringType, TimestamptzType

from lakehouse import feeds
from lakehouse.config import Lake, lake_from_env, utc

SCHEMA = Schema(
    NestedField(1, "run_at", TimestamptzType(), required=False),
    NestedField(2, "fetched_at", TimestamptzType(), required=False),
    NestedField(3, "feed", StringType(), required=False),
    NestedField(4, "payload", StringType(), required=False),
)
BY_DAY = PartitionSpec(PartitionField(1, 1000, DayTransform(), "run_day"))


def get_catalog(lake: Lake) -> Catalog:
    options = {"type": "glue", "warehouse": lake.warehouse}
    if endpoint := os.getenv("AWS_ENDPOINT_URL"):
        options |= {"glue.endpoint": endpoint, "s3.endpoint": endpoint}
    return load_catalog("lake", **options)


def ingest(lake: Lake, run_at: datetime, payloads: dict[str, str]) -> int:
    table = get_catalog(lake).create_table_if_not_exists(
        lake.table("bronze", "raw_feeds"), schema=SCHEMA, partition_spec=BY_DAY)
    now = datetime.now(timezone.utc)
    rows = [{"run_at": run_at, "fetched_at": now, "feed": f, "payload": p} for f, p in payloads.items()]
    # Replace this run's rows, so an Airflow retry never lands a snapshot twice.
    table.overwrite(pa.Table.from_pylist(rows, schema=table.schema().as_arrow()),
                    overwrite_filter=EqualTo("run_at", run_at.isoformat()))
    return len(rows)


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--run-at", type=utc, default=datetime.now(timezone.utc).replace(second=0, microsecond=0))
    p.add_argument("--synthetic", action="store_true")
    p.add_argument("--broken", action="store_true", help="synthetic feed with most stations missing")
    args = p.parse_args()
    synthetic = args.synthetic or args.broken
    payloads = feeds.synthetic(args.run_at, args.broken) if synthetic else feeds.live()
    print(f"{args.run_at.isoformat()}: {ingest(lake_from_env(), args.run_at, payloads)} payloads landed")


if __name__ == "__main__":
    main()
