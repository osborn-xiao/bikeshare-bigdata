#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把 HDFS 上的 dws parquet 表导出为**平铺单文件 CSV**（带表头），供 MySQL LOAD DATA 使用

Spark 的 write.csv 会生成一个目录（含 part-*.csv + _SUCCESS）。
load_data.sql / add_od_flow.sql 的 LOAD DATA 语句期望直接读 `/home/hadoop/export/<表名>.csv`。
本脚本在 Spark 写完目录后，额外把 part 文件复制为平铺的 `<表名>.csv`。

用法：
    spark-submit --master "local[*]" export_dws.py [DWS路径] [本地输出目录]
默认：
    DWS  = hdfs://localhost:9000/user/hadoop/bikeshare/dws
    OUT  = /home/hadoop/export
"""
import glob
import os
import shutil
import sys

from pyspark.sql import SparkSession

DWS_DEFAULT = "hdfs://localhost:9000/user/hadoop/bikeshare/dws"
OUT_DEFAULT = "/home/hadoop/export"

# 表名 -> 导出列（顺序与建表 / LOAD DATA 一致）
# station_hour_dense 仅存 HDFS 供成员2 特征工程，不进 MySQL
# weather_hour 的平铺 CSV 通常由 agg_weather_hour.py 直接产出；
# 此处注册是为了全量重建链路可一次导全（若 Parquet 不存在会跳过并告警）
TABLES = {
    "station_hour": ["station_id", "dt_hour", "rentals", "returns", "net_flow"],
    "station_info": ["station_id", "lat", "lng", "total_trips"],
    "hotspot_stations": ["station_id", "trips"],
    "calendar": ["date", "weekday", "is_weekend", "is_holiday", "season"],
    "od_flow": ["from_station", "to_station", "trip_count", "distance_km"],
    "weather_hour": ["dt_hour", "temp", "humidity", "precipitation", "wind", "weather_code", "weather_level"],
}


def _flatten_part_file(out_dir: str, name: str) -> str:
    """将 Spark 输出目录中的 part-*.csv 复制为 `<name>.csv` 平铺文件。

    Spark 每次 write 会先 overwrite 整个目录；coalesce(1) 保证只有一个 part 文件。
    如果目录中没有 part 文件（导出失败），抛出异常。
    """
    part_glob = os.path.join(out_dir, name, "part-*.csv")
    parts = glob.glob(part_glob)
    if not parts:
        raise RuntimeError("❌ 未找到 %s 导出的 part 文件，glob=%s" % (name, part_glob))
    if len(parts) > 1:
        print("⚠️ 警告：%s 输出 %d 个 part 文件（coalesce 未生效），按字典序拼接到平铺文件"
              % (name, len(parts)))
    dest = os.path.join(out_dir, "%s.csv" % name)
    # 如果平铺文件已存在（上次导出残留），先删
    if os.path.exists(dest):
        os.remove(dest)
    with open(dest, "wb") as out_f:
        for p in sorted(parts):
            with open(p, "rb") as in_f:
                shutil.copyfileobj(in_f, out_f)
    print("  ✔ 平铺 CSV:", dest, "(%d 字节)" % os.path.getsize(dest))
    return dest


def main():
    dws = sys.argv[1] if len(sys.argv) > 1 else DWS_DEFAULT
    out = sys.argv[2] if len(sys.argv) > 2 else OUT_DEFAULT

    spark = (SparkSession.builder
             .appName("bikeshare-export-csv")
             .master("local[*]")
             .getOrCreate())
    spark.sparkContext.setLogLevel("WARN")

    # 先把 file:// 前缀去掉让 Python os.path 能操作本地路径
    out_local = out.replace("file://", "")
    os.makedirs(out_local, exist_ok=True)

    for name, cols in TABLES.items():
        path = "%s/%s" % (dws, name)
        try:
            df = spark.read.parquet(path).select(*cols)
        except Exception as exc:
            if "exist" not in str(exc).lower():
                raise
            print("⚠️ 跳过 %s：Parquet 不存在（%s），请先运行对应的 agg 作业" % (name, path))
            continue
        n = df.count()
        print(">> 导出 %s (%d 行) ..." % (name, n))
        (df.coalesce(1)
         .write.mode("overwrite")
         .option("header", "true")
         .option("emptyValue", "")
         .csv("%s/%s" % (out, name)))
        # 补一步：把 Spark 生成的 part 文件复制为平铺 CSV
        _flatten_part_file(out_local, name)

    spark.stop()
    print(">> ✅ 导出完成。MySQL LOAD DATA 路径：")
    for name in TABLES:
        print("   %s.csv" % os.path.join(out_local, name))


if __name__ == "__main__":
    main()
