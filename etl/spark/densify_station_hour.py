#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""站点×小时稠密化：将稀疏的 station_hour 与 站点×全窗口小时网格 左连接，缺失行补 0。

为什么要稠密化？
    稀疏表（8,685,665 行）约缺 12% 的站点×小时，Spark ML 的 lag_24h / lag_168h
    特征计算依赖严格等间隔时间轴，缺行会导致错位。稠密表用于成员2 的特征工程。

为什么只写 HDFS 不写 MySQL？
    MySQL 端无小时级接口需求（api_contract 未约定），保留稀疏表给成员3 足够。

满格规模：5000 站点 × 83 天 × 24 小时 = 9,960,000 行（calendar 全网格；末日 2021-07-01 的 08:00~23:00 补 0）

用法：
    spark-submit --master "local[*]" densify_station_hour.py [DWS路径]
默认：
    DWS  = hdfs://localhost:9000/user/hadoop/bikeshare/dws
"""
import sys
from datetime import timedelta

from pyspark.sql import SparkSession, functions as F

DWS_DEFAULT = "hdfs://localhost:9000/user/hadoop/bikeshare/dws"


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
    cal = spark.read.parquet("%s/calendar" % dws)

    # ---- 1) 由 calendar 展开每小时 dt_hour ----
    # calendar 共 83 天（2021-04-10 ~ 2021-07-01），每天 24 小时 → 1992 个小时网格
    date_strs = [r[0] for r in cal.select(F.col("date").cast("string")).collect()]
    print(">> 日历天数:", len(date_strs))

    # Spark 生成小时序列（用 explode + sequence 更高效）
    dates_df = spark.createDataFrame([(d,) for d in date_strs], ["date"])
    hours_df = (dates_df
                .withColumn("hours_arr", F.explode(F.sequence(F.lit(0), F.lit(23))))
                .withColumn("dt_hour", F.concat(F.col("date"), F.lit(" "),
                                                F.lpad(F.col("hours_arr").cast("string"), 2, "0"),
                                                F.lit(":00:00")))
                .select("dt_hour"))

    # 末日 2021-07-01 只到 07:00（数据采到 07:00 即有值，但 08:00 起均无）
    # 保留 07:00 是因为稀疏表里可能有它；08:00~23:00 会补成 0，语义正确（那天确实没有数据）
    n_hours = hours_df.count()
    print(">> 小时网格行数:", n_hours)

    # ---- 2) 站点 × 小时 cross join ----
    grid = stations.crossJoin(hours_df)
    n_grid = grid.count()
    print(">> 站点 × 小时 满格:", n_grid)

    # ---- 3) 左连接稀疏表，缺失补 0 ----
    dense = (grid.join(sparse, on=["station_id", "dt_hour"], how="left")
             .fillna({"rentals": 0, "returns": 0})
             .withColumn("net_flow", F.col("rentals") - F.col("returns"))
             .select("station_id", "dt_hour", "rentals", "returns", "net_flow"))
    n_dense = dense.count()
    print(">> 稠密表行数:", n_dense)
    print(">> 校验差值 (应为 0):", n_dense - n_grid)

    # ---- 4) 写 HDFS ----
    out = dws + "/station_hour_dense"
    # repartition 控制输出文件数：5000 个站点 × 1992 小时 = 9,960,000 行
    # 单分区 ~12 万行（约 15MB），80 个分区兼顾下游并行度与 namenode 压力
    print(">> 写入:", out, "(repartition 80)")
    (dense.repartition(80)
         .write.mode("overwrite")
         .parquet(out))

    print(">> 稠密化完成")
    spark.stop()


if __name__ == "__main__":
    main()
