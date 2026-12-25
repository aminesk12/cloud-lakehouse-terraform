"""Three schedules: land every 15 minutes, transform every hour, tidy up every night."""
import os
from datetime import datetime, timedelta, timezone

from airflow.providers.standard.operators.bash import BashOperator
from airflow.sdk import DAG
from airflow.timetables.interval import CronDataIntervalTimetable

HOME = os.getenv("LAKE_HOME", "/opt/lake")
PYTHON = os.getenv("LAKE_PYTHON", f"{HOME}/.venv/bin/python")
WINDOW = "--start '{{ data_interval_start.isoformat() }}' --end '{{ data_interval_end.isoformat() }}'"


def lake_dag(dag_id: str, cron: str, retries: int) -> DAG:
    return DAG(
        dag_id=dag_id,
        schedule=CronDataIntervalTimetable(cron, timezone="UTC"),
        start_date=datetime(2026, 1, 1, tzinfo=timezone.utc),
        catchup=False,  # the live feed only knows the present
        max_active_runs=1,
        default_args={"retries": retries, "retry_delay": timedelta(minutes=1),
                      "execution_timeout": timedelta(minutes=35)},
        tags=["velib"],
    )


def task(name: str, command: str) -> BashOperator:
    return BashOperator(task_id=name, bash_command=f"{PYTHON} -m {command}", cwd=HOME, append_env=True)


with lake_dag("velib_ingest", "*/15 * * * *", retries=3):
    task("land_raw_feeds", "lakehouse.ingest --run-at '{{ data_interval_end.isoformat() }}'")

with lake_dag("velib_transform", "0 * * * *", retries=1):
    (task("silver_write_audit_publish", f"lakehouse.submit silver {WINDOW}")
     >> task("gold", f"lakehouse.submit gold {WINDOW}"))

with lake_dag("velib_maintenance", "30 3 * * *", retries=1):
    task("compact_and_expire", f"lakehouse.submit maintenance {WINDOW}")
