"""Print the gold tables. Reads Iceberg without Spark, as any other engine could."""
from lakehouse.config import lake_from_env
from lakehouse.ingest import get_catalog


def main() -> None:
    lake = lake_from_env()
    catalog = get_catalog(lake)
    network = catalog.load_table(lake.table("gold", "network_hourly")).scan().to_arrow().sort_by("hour_at")
    print(f"{'hour (UTC)':<18}{'stations':>9}{'bikes':>8}{'% empty':>9}{'% full':>8}")
    for r in network.to_pylist()[-24:]:
        print(f"{r['hour_at']:%Y-%m-%d %H:%M}  {r['stations']:>9}{r['bikes_available']:>8}"
              f"{r['pct_time_empty']:>9}{r['pct_time_full']:>8}")
    if network.num_rows:
        last = network["hour_at"][-1].as_py()
        hourly = catalog.load_table(lake.table("gold", "station_hourly")).scan().to_arrow().to_pylist()
        worst = sorted((r for r in hourly if r["hour_at"] == last),
                       key=lambda r: (-r["pct_time_empty"], r["station_id"]))
        print("\nStations most often without a bike in the last hour")
        for r in worst[:5]:
            print(f"  {r['pct_time_empty']:>5} %  {r['name']}")


if __name__ == "__main__":
    main()
