#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""OD 流向小时聚合（W6 F2 增强，成员1）：Top500 站对 × 小时的行程数。

用途：检索页"OD 流向"支持时间词（早高峰/晚高峰/工作日/周末/日期）。
口径：站对范围与 dws/od_flow 完全一致（全窗口 Top500 有向对），dt_hour 取
      出发小时（DWD 的 start_hour 本身就是小时粒度），行程数 = 该对在该小时的
      行程合计；distance_km 从 dws/od_flow 带出，不在本作业重算。

输出：/home/hadoop/export/od_flow_hour.csv（单文件平铺，带表头）
      from_station, to_station, dt_hour, trip_count
入库：mysql bikesched < sql/add_od_flow_hour.sql
同步：python3 etl/es/sync_to_es.py --index od_hour（详见 es_deploy.md）

用法（VM 上）：
    spark-submit --master "local[*]" --driver-memory 2g etl/spark/agg_od_hour.py [DWD路径] [DWS路径] [导出目录]
默认：
    DWD = hdfs://localhost:9000/user/hadoop/bikeshare/dwd
    DWS = hdfs://localhost:9000/user/hadoop/bikeshare/dws
    OUT = /home/hadoop/export
"""
import glob
import os
import shutil
import sys

from pyspark.sql import SparkSession, functions as F

DWD_DEFAULT = "hdfs://localhost:9000/user/hadoop/bikeshare/dwd"
DWS_DEFAULT = "hdfs://localhost:9000/user/hadoop/bikeshare/dws"
OUT_DEFAULT = "/home/hadoop/export"


def flatten_part_file(out_dir, name):
    """把 Spark 输出目录的 part-*.csv 拼成单个平铺 CSV（同 export_dws.py 的做法）。"""
    parts = glob.glob(os.path.join(out_dir, name, "part-*.csv"))
    if not parts:
        raise RuntimeError("❌ 未找到 %s 的 part 文件" % name)
    dest = os.path.join(out_dir, "%s.csv" % name)
    if os.path.exists(dest):
        os.remove(dest)
    with open(dest, "wb") as out_f:
        for p in sorted(parts):
            with open(p, "rb") as in_f:
                shutil.copyfileobj(in_f, out_f)
    print(">> ✔ 平铺 CSV:", dest, "(%d 字节)" % os.path.getsize(dest))


def main():
    dwd_path = sys.argv[1] if len(sys.argv) > 1 else DWD_DEFAULT
    dws_path = sys.argv[2] if len(sys.argv) > 2 else DWS_DEFAULT
    out_dir = sys.argv[3] if len(sys.argv) > 3 else OUT_DEFAULT

    spark = (SparkSession.builder
             .appName("bikeshare-agg-od-hour")
             .master("local[*]")
             .getOrCreate())
    spark.sparkContext.setLogLevel("WARN")

    # ---- 1) Top500 站对（复用 agg_od_flow.py 的产物，含 distance_km）----
    od_top = (spark.read.parquet("%s/od_flow" % dws_path)
              .select("from_station", "to_station", "distance_km"))
    n_top = od_top.count()
    print(">> Top500 站对（来自 dws/od_flow）:", n_top)

    # ---- 2) DWD 行程明细（只取需要的列）----
    df = (spark.read.option("delimiter", "\t").option("mode", "PERMISSIVE")
          .schema("start_gh string, end_gh string, start_hour string, end_hour string, duration_sec string")
          .csv(dwd_path)
          .select("start_gh", "end_gh", "start_hour")
          .filter((F.col("start_gh").isNotNull()) & (F.col("end_gh").isNotNull())))

    # ---- 3) broadcast join 先把行程裁剪到 Top500 对，再按 站对×小时 聚合 ----
    od_b = F.broadcast(od_top)
    trips = (df.join(od_b,
                     (df["start_gh"] == od_b["from_station"])
                     & (df["end_gh"] == od_b["to_station"]),
                     how="inner")
             .select("from_station", "to_station",
                     F.concat(F.substring("start_hour", 1, 13),
                              F.lit(":00:00")).alias("dt_hour")))
    n_matched = trips.count()
    print(">> 落在 Top500 对内的行程:", n_matched)

    od_hour = (trips.groupBy("from_station", "to_station", "dt_hour")
               .agg(F.count("*").alias("trip_count"))
               .join(od_b.select("from_station", "to_station", "distance_km"),
                     ["from_station", "to_station"], how="inner")
               .select("from_station", "to_station", "dt_hour", "trip_count", "distance_km"))
    od_hour.cache()
    n_rows = od_hour.count()
    print(">> 站对×小时聚合行数:", n_rows)
    od_hour.orderBy(F.desc("trip_count")).show(5, truncate=False)

    # ---- 4) 写 CSV（先写目录再平铺）----
    tmp = os.path.join(out_dir, "od_flow_hour")
    (od_hour.coalesce(1).write.mode("overwrite")
            .option("header", True).option("delimiter", ",")
            .csv(tmp))
    flatten_part_file(out_dir, "od_flow_hour")

    spark.stop()
    print(">> ✅ od_flow_hour 完成：%d 行（Top%d 对 × 活跃小时）"
          % (n_rows, n_top))


if __name__ == "__main__":
    main()
