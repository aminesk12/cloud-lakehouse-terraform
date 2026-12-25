"""Pure DataFrame transformations: no I/O, so they are tested without a lake."""
from pyspark.sql import Column, DataFrame, Window
from pyspark.sql import functions as F

_STATUS = (
    "struct<data:struct<stations:array<struct<station_id:string,num_bikes_available:int,"
    "num_bikes_available_types:array<map<string,int>>,num_docks_available:int,"
    "is_installed:int,is_renting:int,last_reported:bigint>>>>"
)
_INFO = (
    "struct<data:struct<stations:array<struct<station_id:string,stationCode:string,name:string,"
    "lat:double,lon:double,capacity:int>>>>"
)


def _stations(bronze: DataFrame, feed: str, schema: str) -> DataFrame:
    parsed = bronze.where(F.col("feed") == feed).withColumn("p", F.from_json("payload", schema))
    return parsed.select("run_at", F.explode("p.data.stations").alias("s")).where("s.station_id is not null")


def _latest(df: DataFrame, keys: list, order: str) -> DataFrame:
    w = Window.partitionBy(*keys).orderBy(F.col(order).desc())
    return df.withColumn("_rn", F.row_number().over(w)).where("_rn = 1").drop("_rn")


def _bikes_of_type(kind: str) -> Column:
    # [{"mechanical": 6}, {"ebike": 4}] -> 4
    return F.coalesce(F.expr(
        f"aggregate(s.num_bikes_available_types, 0, (total, t) -> total + coalesce(t['{kind}'], 0))"), F.lit(0))


def station_status(bronze: DataFrame) -> DataFrame:
    """One row per station and snapshot."""
    rows = _stations(bronze, "station_status", _STATUS).select(
        "s.station_id",
        F.col("run_at").alias("snapshot_at"),
        F.timestamp_seconds("s.last_reported").alias("last_reported_at"),
        F.col("s.num_bikes_available").alias("bikes"),
        _bikes_of_type("ebike").alias("ebikes"),
        F.col("s.num_docks_available").alias("docks"),
        ((F.col("s.is_installed") == 1) & (F.col("s.is_renting") == 1)).alias("is_open"),
    )
    return _latest(rows, ["station_id", "snapshot_at"], "last_reported_at")


def stations(bronze: DataFrame) -> DataFrame:
    """The newest description of each station."""
    rows = _stations(bronze, "station_information", _INFO).select(
        "s.station_id", F.col("s.stationCode").alias("station_code"), "s.name", "s.lat", "s.lon", "s.capacity",
        F.col("run_at").alias("updated_at"),
    )
    return _latest(rows, ["station_id"], "updated_at")


def station_hourly(status: DataFrame, stations_df: DataFrame) -> DataFrame:
    """Share of the time each open station had no bike, or no free dock."""
    def pct(condition):
        return F.round(100 * F.avg(F.when(condition, 1).otherwise(0)), 1)

    hourly = (
        status.where("is_open")
        .groupBy("station_id", F.date_trunc("hour", "snapshot_at").alias("hour_at"))
        .agg(F.count("*").alias("snapshots"), F.round(F.avg("bikes"), 1).alias("avg_bikes"),
             F.round(F.avg("ebikes"), 1).alias("avg_ebikes"),
             pct(F.col("bikes") == 0).alias("pct_time_empty"), pct(F.col("docks") == 0).alias("pct_time_full"))
    )
    return hourly.join(stations_df.select("station_id", "name", "capacity"), "station_id", "left").select(
        "station_id", "name", "capacity", "hour_at", "snapshots", "avg_bikes", "avg_ebikes",
        "pct_time_empty", "pct_time_full")


def network_hourly(hourly: DataFrame) -> DataFrame:
    return hourly.groupBy("hour_at").agg(
        F.count("*").alias("stations"),
        F.round(F.sum("avg_bikes")).cast("bigint").alias("bikes_available"),
        F.round(F.avg("pct_time_empty"), 1).alias("pct_time_empty"),
        F.round(F.avg("pct_time_full"), 1).alias("pct_time_full"),
    )


def quality_problems(candidate: DataFrame, usual_stations: int) -> list:
    """Reasons not to publish these rows. Empty list = good to go."""
    snapshots = candidate.groupBy("snapshot_at").agg(F.countDistinct("station_id").alias("n"))
    smallest = snapshots.agg(F.min("n")).first()[0]
    if smallest is None:
        return ["no rows"]
    problems = []
    if smallest < 0.5 * usual_stations:
        problems.append(f"a snapshot has {smallest} stations, usually {usual_stations}")
    duplicates = candidate.groupBy("station_id", "snapshot_at").count().where("count > 1").count()
    if duplicates:
        problems.append(f"{duplicates} duplicated station snapshots")
    impossible = candidate.where(
        "bikes is null or docks is null or bikes < 0 or docks < 0 or ebikes > bikes").count()
    # A few stations always misreport; many at once means the feed changed.
    if impossible > 0.02 * candidate.count():
        problems.append(f"{impossible} rows with impossible counts")
    return problems
