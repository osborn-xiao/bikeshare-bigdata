#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""站点×小时稠密化：将稀疏的 station_hour 与 站点×全窗口小时网格 左连接，缺失行补 0。

为什么要稠密化？
    稀疏表（8,685,665 行）约缺 12% 的站点×小时，Spark ML 的 lag_24h / lag_168h
    特征计算依赖严格等间隔时间轴，缺行会导致错位。稠密表用于成员2 的特征工程。

为什么只写 HDFS 不写 MySQL？
    MySQL 端无小时级接口需求（api_contract 未约定），保留稀疏表给成员3 足够。

满格规模：5000 站点 × 完整观测窗口 ≈ 1976 小时 × 5000 ≈ 9,880,000 行

时间窗口语义（GPT 审查 P0-2）：
    原始数据实际观测范围 = 2021-04-10 00:00:00 → 2021-07-01 07:00:00
    末日 2021-07-01 的 08:00~23:00 不是"零需求"，而是数据窗口没覆盖。
    因此 dense 表的小时**只展开到 07:00 为止**，不盲目补 0 到 23:00。
    这样得到的是「完整观测窗口的严格等间隔稠密时间轴」，不会把未观测时段
    误判为零需求去污染成员2 的 lag 特征和标签训练。

用法：
    spark-submit --master "local[*]" densify_station_hour.py [DWS路径]
默认：
    DWS  = hdfs://localhost:9000/user/hadoop/bikeshare/dws
"""
import sys

from pyspark.sql import SparkSession, functions as F
from datetime import datetime, timedelta

DWS_DEFAULT = "hdfs://localhost:9000/user/hadoop/bikeshare/dws"

# 硬边界：来自原始数据实际观测范围（data_quality_report §4 已核验）
# 这是最终截断边界，确保 dense 与稀疏表观测窗口严格对齐
WINDOW_START = datetime(2021, 4, 10, 0, 0, 0)
WINDOW_END   = datetime(2021, 7, 1, 7, 0, 0)  # 含 07:00，不含 08:00
# 验证：(WINDOW_END - WINDOW_START).total_seconds() / 3600 = 1976 ✓


def main():
    dws = sys.argv[1] if len(sys.argv) > 1 else DWS_DEFAULT

    spark = (SparkSession.builder
             .appName("bikeshare-densify-station-hour")
             .master("local[*]")
             .getOrCreate())
    spark.sparkContext.setLogLevel("WARN")

    print(">> 读取 DWS:", dws)
    sparse = spark.read.parquet("%s/station_hour" % dws)
    stations = spark.read.parquet("%s/station_info" % dws).select("station_id").distinct()

    # ---- 1) 先用稀疏表的实际 min/max 做 sanity check ----
    bounds = sparse.agg(
        F.min("dt_hour").alias("min_dt"),
        F.max("dt_hour").alias("max_dt"),
    ).collect()[0]
    print(">> 稀疏表观测范围:", bounds["min_dt"], "→", bounds["max_dt"])
    print(">> 使用硬边界:", WINDOW_START, "→", WINDOW_END)

    # ---- 2) 从硬边界构造小时序列（不再用 calendar 全网格）----
    # 以小时为步长，从 WINDOW_START 到 WINDOW_END（含）
    total_hours = int((WINDOW_END - WINDOW_START).total_seconds() / 3600) + 1
    print(">> 小时序列长度（含首尾）:", total_hours)
    hour_list = [WINDOW_START + timedelta(hours=i) for i in range(total_hours)]

    hours_df = spark.createDataFrame([(h.strftime("%Y-%m-%d %H:%M:%S"),) for h in hour_list], ["dt_hour"])

    # ---- 3) 站点 × 小时 cross join ----
    grid = stations.crossJoin(hours_df)
    n_grid = grid.count()
    print(">> 站点 × 小时 满格:", n_grid, "(理论 %d × %d = %d)" % (
        stations.count(), total_hours, stations.count() * total_hours))

    # ---- 4) 左连接稀疏表，缺失补 0 ----
    dense = (grid.join(sparse, on=["station_id", "dt_hour"], how="left")
             .fillna({"rentals": 0, "returns": 0})
             .withColumn("net_flow", F.col("rentals") - F.col("returns"))
             .select("station_id", "dt_hour", "rentals", "returns", "net_flow"))
    n_dense = dense.count()
    print(">> 稠密表行数:", n_dense)
    print(">> 校验差值 (应为 0):", n_dense - n_grid)

    # ---- 5) 抽样验证 ----
    print(">> dense 时间边界:")
    dense.agg(F.min("dt_hour"), F.max("dt_hour")).show(truncate=False)

    # ---- 6) 写 HDFS ----
    out = dws + "/station_hour_dense"
    # repartition 控制输出文件数；80 个分区兼顾下游并行度与 namenode 压力
    print(">> 写入:", out, "(repartition 80)")
    (dense.repartition(80)
         .write.mode("overwrite")
         .parquet(out))

    print(">> ✅ 稠密化完成（完整观测窗口截断到 07:00）")
    spark.stop()


if __name__ == "__main__":
    main()
