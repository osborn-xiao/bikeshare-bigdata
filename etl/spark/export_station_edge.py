#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""导出全量有向 OD 边 station_edge 为单文件 CSV（发给成员2 做 F1 GNN 建图用）。

输入：HDFS /dws/station_edge（etl/spark/agg_od_flow.py 产出的 Parquet）
输出：/home/hadoop/export/station_edge_csv/part-*.csv（单文件，含表头）
      列：from_station, to_station, trip_count

用法（VM 上）：
    spark-submit --master "local[*]" --driver-memory 2g etl/spark/export_station_edge.py [EDGE路径] [输出目录]
默认：
    EDGE = hdfs://localhost:9000/user/hadoop/bikeshare/dws/station_edge
    OUT  = /home/hadoop/export/station_edge_csv

导出后校验：
    cat /home/hadoop/export/station_edge_csv/part-*.csv | wc -l   # 应为 1,854,917（含表头）
"""
import sys
from pyspark.sql import SparkSession

EDGE_DEFAULT = "hdfs://localhost:9000/user/hadoop/bikeshare/dws/station_edge"
OUT_DEFAULT = "/home/hadoop/export/station_edge_csv"
EXPECTED_EDGES = 1854916  # W4 全量复跑实测值


def main():
    edge_path = sys.argv[1] if len(sys.argv) > 1 else EDGE_DEFAULT
    out_path = sys.argv[2] if len(sys.argv) > 2 else OUT_DEFAULT

    spark = (SparkSession.builder
             .appName("export_station_edge")
             .getOrCreate())
    spark.sparkContext.setLogLevel("WARN")

    raw = spark.read.parquet(edge_path)
    n = raw.count()
    print(">> 有向边数:", n)
    if n != EXPECTED_EDGES:
        print("⚠️ 行数 %d 与 W4 实测 %d 不一致，请确认是否复跑过 agg_od_flow.py" % (n, EXPECTED_EDGES))

    cols = raw.select("from_station", "to_station", "trip_count")
    null_cnt = cols.filter("from_station IS NULL OR to_station IS NULL OR trip_count IS NULL").count()
    if null_cnt:
        print("❌ 存在 %d 行空值，中止导出" % null_cnt)
        spark.stop()
        sys.exit(1)

    # 单文件导出（含表头），185 万行 coalesce(1) 无压力
    (cols.coalesce(1)
         .write.mode("overwrite")
         .option("header", True)
         .csv(out_path))

    print(">> 导出完成: %s/part-*.csv" % out_path)
    spark.stop()


if __name__ == "__main__":
    main()
