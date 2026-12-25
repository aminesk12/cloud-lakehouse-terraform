"""Code that talks to AWS, against a simulator."""
from datetime import datetime, timezone

import boto3

from lakehouse import feeds
from lakehouse.config import Lake
from lakehouse.ingest import get_catalog, ingest
from lakehouse.submit import submit_emr

T0 = datetime(2026, 12, 25, 10, tzinfo=timezone.utc)
LAKE = Lake("test", "lake-test")


def test_ingest_twice_lands_once(aws):
    boto3.client("s3").create_bucket(Bucket=LAKE.bucket, CreateBucketConfiguration={"LocationConstraint": "eu-west-3"})
    boto3.client("glue").create_database(DatabaseInput={"Name": "velib_test_bronze"})
    ingest(LAKE, T0, feeds.synthetic(T0))
    ingest(LAKE, T0, feeds.synthetic(T0))
    ingest(LAKE, T0.replace(minute=15), feeds.synthetic(T0))
    rows = get_catalog(LAKE).load_table("velib_test_bronze.raw_feeds").scan().to_arrow()
    assert rows.num_rows == 4
    assert rows["payload"][0].as_py() in feeds.synthetic(T0).values()


def test_emr_submission(aws, monkeypatch):
    emr = boto3.client("emr-serverless")
    application = emr.create_application(name="a", releaseLabel="emr-7.14.0", type="SPARK")["applicationId"]
    for key, value in {"EMR_APPLICATION_ID": application, "ARTIFACTS_BUCKET": "art", "CODE_VERSION": "abc123",
                       "EMR_JOB_ROLE_ARN": "arn:aws:iam::123456789012:role/job", "LAKE_ENV": "test",
                       "LAKE_BUCKET": "lake-test"}.items():
        monkeypatch.setenv(key, value)
    run_id = submit_emr(["gold", "--start", "x", "--end", "y"], poll_seconds=0)
    spark = emr.get_job_run(applicationId=application, jobRunId=run_id)["jobRun"]["jobDriver"]["sparkSubmit"]
    assert spark["entryPoint"] == "s3://art/abc123/main.py"
    assert spark["entryPointArguments"][:1] + spark["entryPointArguments"][-4:] == \
        ["gold", "--env", "test", "--bucket", "lake-test"]
