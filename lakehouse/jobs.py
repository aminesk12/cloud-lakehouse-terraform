"""Spark jobs. Every one can be run again for the same window without side effects.

    python -m lakehouse.jobs silver --start 2026-12-25T10:00Z --end 2026-12-25T11:00Z
"""
import argparse
import os
from datetime import datetime, timedelta

from pyspark.sql import SparkSession

from lakehouse import transform
from lakehouse.config import Lake, utc


class QualityError(Exception):
    """Bad data: it stays on the audit branch and readers never see it."""


def get_spark() -> SparkSession:
    catalog = "spark.sql.catalog.lake"
    builder = (
        SparkSession.builder.appName("velib-lakehouse")
        .config("spark.sql.extensions", "org.apache.iceberg.spark.extensions.IcebergSparkSessionExtensions")
        .config(catalog, "org.apache.iceberg.spark.SparkCatalog")
        .config(f"{catalog}.type", "glue")
        .config(f"{catalog}.io-impl", "org.apache.iceberg.aws.s3.S3FileIO")
        .config("spark.sql.session.timeZone", "UTC")
    )
    endpoint = os.getenv("AWS_ENDPOINT_URL")
    if endpoint:  # local AWS simulator
        builder = (
            builder.master("local[2]")
            .config(f"{catalog}.glue.endpoint", endpoint)
            .config(f"{catalog}.s3.endpoint", endpoint)
            .config(f"{catalog}.s3.path-style-access", "true")
            .config("spark.sql.shuffle.partitions", "4")
            .config("spark.ui.enabled", "false")
        )
    return builder.getOrCreate()


def _merge(spark: SparkSession, source, target: str, keys: list, extra: str = "") -> None:
    source.createOrReplaceTempView("source")
    condition = " AND ".join(f"t.{k} = s.{k}" for k in keys) + extra
    spark.sql(f"MERGE INTO {target} t USING source s ON {condition} "
              "WHEN MATCHED THEN UPDATE SET * WHEN NOT MATCHED THEN INSERT *")


def _create(spark: SparkSession, table: str, like, partition: str = "") -> None:
    columns = ", ".join(f"{f.name} {f.dataType.simpleString()}" for f in like.schema.fields)
    by = f"PARTITIONED BY ({partition})" if partition else ""
    spark.sql(f"CREATE TABLE IF NOT EXISTS {table} ({columns}) USING iceberg {by}")


def _between(column: str, start: datetime, end: datetime) -> str:
    return f"{column} >= timestamp '{start.isoformat()}' AND {column} < timestamp '{end.isoformat()}'"


def silver(spark: SparkSession, lake: Lake, start: datetime, end: datetime) -> str:
    """Write - audit - publish: check the rows on a branch, then move main to it."""
    bronze = spark.table(f"lake.{lake.table('bronze', 'raw_feeds')}").where(_between("run_at", start, end))
    if bronze.isEmpty():
        return "no bronze data in this window"
    bronze = bronze.cache()
    status, info = transform.station_status(bronze), transform.stations(bronze)
    status_table = f"lake.{lake.table('silver', 'station_status')}"
    stations_table = f"lake.{lake.table('silver', 'stations')}"
    _create(spark, status_table, status, "days(snapshot_at)")
    _create(spark, stations_table, info)

    spark.sql(f"ALTER TABLE {status_table} DROP BRANCH IF EXISTS audit")
    spark.sql(f"ALTER TABLE {status_table} CREATE BRANCH audit")
    _merge(spark, status, f"{status_table}.branch_audit", ["station_id", "snapshot_at"],
           " AND " + _between("t.snapshot_at", start, end))   # read only the partitions concerned

    candidate = spark.read.option("branch", "audit").table(status_table).where(_between("snapshot_at", start, end))
    usual = spark.sql(
        f"SELECT count(DISTINCT station_id) FROM {status_table} WHERE snapshot_at = "
        f"(SELECT max(snapshot_at) FROM {status_table} WHERE snapshot_at < timestamp '{start.isoformat()}')"
    ).first()[0]
    problems = transform.quality_problems(candidate, usual)
    if problems:
        raise QualityError("not published: " + "; ".join(problems))

    name = lake.table("silver", "station_status")
    spark.sql(f"CALL lake.system.fast_forward('{name}', 'main', 'audit')")
    # A late re-run must not replace a newer description with an older one.
    info.createOrReplaceTempView("source")
    spark.sql(f"MERGE INTO {stations_table} t USING source s ON t.station_id = s.station_id "
              "WHEN MATCHED AND s.updated_at >= t.updated_at THEN UPDATE SET * WHEN NOT MATCHED THEN INSERT *")
    return f"published {candidate.count()} station snapshots"


def gold(spark: SparkSession, lake: Lake, start: datetime, end: datetime) -> str:
    """Rebuild every hour touched by the window."""
    first = start.replace(minute=0, second=0, microsecond=0)
    last = (end + timedelta(hours=1, microseconds=-1)).replace(minute=0, second=0, microsecond=0)
    status = spark.table(f"lake.{lake.table('silver', 'station_status')}").where(
        _between("snapshot_at", first, last))
    hourly = transform.station_hourly(status, spark.table(f"lake.{lake.table('silver', 'stations')}")).cache()
    network = transform.network_hourly(hourly)
    for name, df, keys in (("station_hourly", hourly, ["station_id", "hour_at"]),
                           ("network_hourly", network, ["hour_at"])):
        table = f"lake.{lake.table('gold', name)}"
        _create(spark, table, df, "days(hour_at)" if name == "station_hourly" else "")
        _merge(spark, df, table, keys)
    return f"rebuilt {hourly.count()} station hours"


def maintenance(spark: SparkSession, lake: Lake, start: datetime, end: datetime) -> str:
    """Merge the small files that frequent writes leave, and drop old snapshots."""
    keep_from = (end - timedelta(days=7)).strftime("%Y-%m-%d %H:%M:%S")
    for layer, name in (("bronze", "raw_feeds"), ("silver", "station_status"), ("silver", "stations"),
                        ("gold", "station_hourly"), ("gold", "network_hourly")):
        table = lake.table(layer, name)
        spark.sql(f"CALL lake.system.rewrite_data_files(table => '{table}', options => map('min-input-files', '4'))")
        spark.sql(f"CALL lake.system.expire_snapshots(table => '{table}', "
                  f"older_than => TIMESTAMP '{keep_from}', retain_last => 10)")
    return "maintained 5 tables"


JOBS = {"silver": silver, "gold": gold, "maintenance": maintenance}


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("job", choices=JOBS)
    p.add_argument("--start", type=utc, required=True)
    p.add_argument("--end", type=utc, required=True)
    p.add_argument("--env", default=os.getenv("LAKE_ENV"))
    p.add_argument("--bucket", default=os.getenv("LAKE_BUCKET"))
    a = p.parse_args()
    spark = get_spark()
    spark.sparkContext.setLogLevel("ERROR")
    print(f"{a.job}: {JOBS[a.job](spark, Lake(a.env, a.bucket), a.start, a.end)}")


if __name__ == "__main__":
    main()
