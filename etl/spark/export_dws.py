#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把 HDFS 上的 dws parquet 表导出为单文件 CSV（带表头），供 MySQL LOAD DATA 使用

用法：
    spark-submit --master "local[*]" export_dws.py [DWS路径] [本地输出目录]
默认：
    DWS  = hdfs://localhost:9000/user/hadoop/bikeshare/dws
    OUT  = /home/hadoop/export
"""
import sys

from pyspark.sql import SparkSession

DWS_DEFAULT = "hdfs://localhost:9000/user/hadoop/bikeshare/dws"
OUT_DEFAULT = "/home/hadoop/export"

# 表名 -> 导出列（顺序与建表 / LOAD DATA 一致）
# station_hour_dense 仅存 HDFS 供成员2 特征工程，不进 MySQL（小时级接口未约定）
TABLES = {
    "station_hour": ["station_id", "dt_hour", "rentals", "returns", "net_flow"],
    "station_info": ["station_id", "lat", "lng", "total_trips"],
    "hotspot_stations": ["station_id", "trips"],
    "calendar": ["date", "weekday", "is_weekend", "is_holiday", "season"],
    "od_flow": ["from_station", "to_station", "trip_count", "distance_km"],
}


def main():
    dws = sys.argv[1] if len(sys.argv) > 1 else DWS_DEFAULT
    out = sys.argv[2] if len(sys.argv) > 2 else OUT_DEFAULT
    # 本地路径必须显式带 file:// ，否则会被当成 HDFS 路径
    if "://" not in out:
        out = "file://" + out

    spark = (SparkSession.builder
             .appName("bikeshare-export-csv")
             .master("local[*]")
             .getOrCreate())
    spark.sparkContext.setLogLevel("WARN")

    for name, cols in TABLES.items():
        df = spark.read.parquet("%s/%s" % (dws, name)).select(*cols)
        n = df.count()
        # coalesce(1) 保证只产出一个 part 文件，方便直接 cp 成单文件
        (df.coalesce(1)
         .write.mode("overwrite")
         .option("header", "true")
         .option("emptyValue", "")
         .csv("%s/%s" % (out, name)))
        print(">> %s 导出 %d 行" % (name, n))

    spark.stop()
    print(">> 导出完成")


if __name__ == "__main__":
    main()
