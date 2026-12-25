from datetime import datetime, timedelta, timezone

import pytest

from lakehouse import feeds, transform

T0 = datetime(2026, 12, 25, 10, tzinfo=timezone.utc)
STATUS = "station_id string, snapshot_at timestamp, bikes int, ebikes int, docks int, is_open boolean"


@pytest.fixture
def bronze(spark):
    rows = [(T0 + timedelta(minutes=m), feed, payload)
            for m in (0, 15, 30, 45, 45)   # the last one is a duplicate
            for feed, payload in feeds.synthetic(T0 + timedelta(minutes=m)).items()]
    return spark.createDataFrame(rows, "run_at timestamp, feed string, payload string")


def test_status_is_typed_and_deduplicated(bronze):
    status = transform.station_status(bronze)
    assert status.count() == 40 * 4
    row = status.where("station_id = 'SIM-2'").orderBy("snapshot_at").first()
    assert (row.bikes, row.ebikes, row.docks, row.is_open) == (10, 4, 10, True)


def test_hourly_metrics(bronze):
    hourly = transform.station_hourly(transform.station_status(bronze), transform.stations(bronze))
    rows = {r.station_id: r for r in hourly.collect()}
    assert len(rows) == 40
    assert (rows["SIM-0"].pct_time_empty, rows["SIM-1"].pct_time_full) == (100.0, 100.0)
    assert (rows["SIM-2"].avg_bikes, rows["SIM-2"].snapshots, rows["SIM-2"].name) == (11.0, 4, "Simulated 2")
    network = transform.network_hourly(hourly).first()
    assert (network.stations, network.bikes_available) == (40, 4 * 20 + 32 * 11)
    assert (network.pct_time_empty, network.pct_time_full) == (10.0, 10.0)


def test_closed_stations_are_not_counted_as_empty(spark):
    status = spark.createDataFrame([("a", T0, 0, 0, 0, False), ("b", T0, 5, 1, 5, True)], STATUS)
    names = spark.createDataFrame([("b", "B", 10)], "station_id string, name string, capacity int")
    assert [r.station_id for r in transform.station_hourly(status, names).collect()] == ["b"]


def test_real_feed_shape_with_numeric_ids(spark):
    payload = ('{"lastUpdatedOther":1,"ttl":3600,"data":{"stations":[{"stationCode":"16107","station_id":213688169,'
               '"num_bikes_available":3,"numBikesAvailable":3,"num_bikes_available_types":[{"mechanical":1},{"ebike":2}],'
               '"num_docks_available":30,"is_installed":1,"is_returning":1,"is_renting":1,"last_reported":1766656800}]}}')
    df = spark.createDataFrame([(T0, "station_status", payload)], "run_at timestamp, feed string, payload string")
    row = transform.station_status(df).first()
    assert (row.station_id, row.bikes, row.ebikes, row.docks) == ("213688169", 3, 2, 30)


@pytest.mark.parametrize("rows, usual, expected", [
    ([("a", T0, 1, 0, 1, True), ("b", T0, 1, 0, 1, True)], 2, None),
    ([("a", T0, 1, 0, 1, True)], 40, "usually 40"),
    ([("a", T0, 1, 0, 1, True)] * 2, 1, "duplicated"),
    ([("a", T0, -1, 0, 1, True)], 1, "impossible"),
    ([("a", T0, 1, 5, 1, True)], 1, "impossible"),
    ([], 40, "no rows"),
])
def test_quality_checks(spark, rows, usual, expected):
    problems = transform.quality_problems(spark.createDataFrame(rows, STATUS), usual)
    assert (problems == []) if expected is None else (len(problems) == 1 and expected in problems[0])
