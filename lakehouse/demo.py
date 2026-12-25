"""Prove the pipeline on synthetic data with known answers, in tables of its own.

Two good hours are published. Then most stations stop answering, and the
quality gate must keep that hour away from readers.
"""
import os
from datetime import datetime, timedelta, timezone

import boto3

from lakehouse import feeds, jobs
from lakehouse.config import Lake
from lakehouse.ingest import get_catalog, ingest

START = datetime(2026, 12, 25, 8, tzinfo=timezone.utc)
HOUR = timedelta(hours=1)


def check(label: str, actual, expected) -> None:
    print(f"{'ok  ' if actual == expected else 'FAIL'} {label}: {actual}")
    if actual != expected:
        raise SystemExit(f"expected {expected}")


def main() -> None:
    lake = Lake("demo", os.environ["LAKE_BUCKET"])
    glue = boto3.client("glue")
    for layer in ("bronze", "silver", "gold"):
        try:
            glue.create_database(DatabaseInput={"Name": f"velib_demo_{layer}",
                                                "LocationUri": f"{lake.warehouse}/demo/{layer}"})
        except glue.exceptions.AlreadyExistsException:
            pass
    for quarter in range(12):
        run_at = START + quarter * HOUR / 4
        ingest(lake, run_at, feeds.synthetic(run_at, broken=quarter >= 8))

    spark = jobs.get_spark()
    spark.sparkContext.setLogLevel("ERROR")
    status = f"lake.{lake.table('silver', 'station_status')}"

    def run(job, hour):
        return job(spark, lake, START + hour * HOUR, START + (hour + 1) * HOUR)

    for hour in (0, 1, 0):  # the first hour twice: a re-run must change nothing
        print(run(jobs.silver, hour))
        run(jobs.gold, hour)
    check("silver rows after 2 hours", spark.table(status).count(), 40 * 8)

    try:
        run(jobs.silver, 2)
        rejected = ""
    except jobs.QualityError as e:
        rejected = str(e)
        print(rejected)
    check("bad hour rejected", "10 stations, usually 40" in rejected, True)
    check("rows readers see", spark.table(status).count(), 40 * 8)
    check("rows kept for investigation", spark.read.option("branch", "audit").table(status).count(), 40 * 8 + 10 * 4)

    run(jobs.maintenance, 2)
    network = get_catalog(lake).load_table(lake.table("gold", "network_hourly")).scan().to_arrow().to_pylist()
    check("gold, read without Spark",
          sorted((r["hour_at"].hour, r["stations"], r["bikes_available"], r["pct_time_empty"]) for r in network),
          [(8, 40, 432, 10.0), (9, 40, 432, 10.0)])
    print("All checks passed")


if __name__ == "__main__":
    main()
