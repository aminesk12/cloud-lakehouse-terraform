"""Run a Spark job where it belongs: in this container, or on EMR Serverless.

    python -m lakehouse.submit silver --start ... --end ...
"""
import os
import subprocess
import sys
import time

import boto3

ICEBERG_JAR = "/usr/share/aws/iceberg/lib/iceberg-spark3-runtime.jar"  # ships with EMR
DONE = {"SUCCESS", "FAILED", "CANCELLED"}


def submit_emr(arguments: list[str], poll_seconds: int = 15) -> str:
    client = boto3.client("emr-serverless")
    application = os.environ["EMR_APPLICATION_ID"]
    code = f"s3://{os.environ['ARTIFACTS_BUCKET']}/{os.environ['CODE_VERSION']}"
    run = client.start_job_run(
        applicationId=application,
        executionRoleArn=os.environ["EMR_JOB_ROLE_ARN"],
        name=f"{arguments[0]}-{os.environ['LAKE_ENV']}",
        executionTimeoutMinutes=30,  # a stuck job must not run up a bill
        jobDriver={"sparkSubmit": {
            "entryPoint": f"{code}/main.py",
            "entryPointArguments": [*arguments, "--env", os.environ["LAKE_ENV"], "--bucket", os.environ["LAKE_BUCKET"]],
            "sparkSubmitParameters": f"--py-files {code}/lakehouse.zip --conf spark.jars={ICEBERG_JAR}",
        }},
        configurationOverrides={"monitoringConfiguration": {
            "s3MonitoringConfiguration": {"logUri": f"s3://{os.environ['ARTIFACTS_BUCKET']}/logs/"}}},
    )["jobRunId"]
    print(f"EMR Serverless job {run}", flush=True)
    while True:
        job = client.get_job_run(applicationId=application, jobRunId=run)["jobRun"]
        if job["state"] in DONE:
            if job["state"] != "SUCCESS":
                raise SystemExit(f"{job['state']}: {job.get('stateDetails', '')}")
            return run
        time.sleep(poll_seconds)


def main() -> None:
    arguments = sys.argv[1:]
    if os.getenv("EMR_APPLICATION_ID"):
        submit_emr(arguments)
    else:
        raise SystemExit(subprocess.call([sys.executable, "-m", "lakehouse.jobs", *arguments]))


if __name__ == "__main__":
    main()
