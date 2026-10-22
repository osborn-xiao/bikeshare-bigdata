#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""天气小时表聚合：HDFS 天气 CSV → dws/weather_hour (Parquet) + 本地平铺 CSV

数据来源：open-meteo 历史气象 API（collector/fetch_weather.py 在 Windows 端采集）
窗口：2021-04-10 00:00 ~ 2021-07-01 07:00（Asia/Shanghai 本地时间），共 1976 小时，
      与 station_hour_dense 观测窗口严格对齐，供成员2 按 dt_hour join 补天气特征
      （temp / humidity / precipitation / wind / weather_level，见 plan.md §4.5）。
注意：这是全市单点天气，同一时刻所有站点取值相同，只能作全局控制变量，非站点级特征。

用法：
    spark-submit --master "local[*]" agg_weather_hour.py [输入CSV] [DWS路径] [本地导出目录]
默认：
    IN  = hdfs://localhost:9000/user/hadoop/bikeshare/input/weather/shenzhen_weather.csv
    DWS = hdfs://localhost:9000/user/hadoop/bikeshare/dws
    OUT = /home/hadoop/export
"""
import csv
import os
import sys

from pyspark.sql import SparkSession
from pyspark.sql import functions as F

IN_DEFAULT = "hdfs://localhost:9000/user/hadoop/bikeshare/input/weather/shenzhen_weather.csv"
DWS_DEFAULT = "hdfs://localhost:9000/user/hadoop/bikeshare/dws"
OUT_DEFAULT = "/home/hadoop/export"

# 观测窗口（与 densify_station_hour.py 的硬边界一致）：82 个完整自然日 × 24 + 末日 8 小时
WINDOW_START = "2021-04-10 00:00:00"
WINDOW_END = "2021-07-01 07:00:00"
EXPECTED_HOURS = 1976

# WMO weather_code → weather_level（plan.md §4.5 口径）
#   0=晴/少云  1=多云/阴/雾  2=雨  3=大雨/雷暴
# 深圳观测窗口内不下雪，雪类代码（71/73/75/77/85/86）防御性归入"雨"
LEVEL_CLEAR = [0, 1]
LEVEL_CLOUDY = [2, 3, 45, 48]
LEVEL_RAIN = [51, 53, 55, 56, 57, 61, 63, 65, 66, 67, 80, 81]
LEVEL_STORM = [82, 95, 96, 99]
LEVEL_SNOW_FALLBACK = [71, 73, 75, 77, 85, 86]

CSV_COLUMNS = ["dt_hour", "temp", "humidity", "precipitation", "wind", "weather_code", "weather_level"]


def main():
    inp = sys.argv[1] if len(sys.argv) > 1 else IN_DEFAULT
    dws = sys.argv[2] if len(sys.argv) > 2 else DWS_DEFAULT
    out = sys.argv[3] if len(sys.argv) > 3 else OUT_DEFAULT

    spark = (SparkSession.builder
             .appName("bikeshare-agg-weather")
             .master("local[*]")
             .getOrCreate())
    spark.sparkContext.setLogLevel("WARN")

    raw = (spark.read
           .option("header", True)
           .option("inferSchema", True)
           .csv(inp))

    df = (raw
          .withColumn("dt_hour", F.to_timestamp("time", "yyyy-MM-dd'T'HH:mm"))
          .withColumnRenamed("temperature_2m", "temp")
          .withColumnRenamed("relative_humidity_2m", "humidity")
          .withColumnRenamed("wind_speed_10m", "wind")
          .withColumn("humidity", F.col("humidity").cast("int"))
          .withColumn("weather_code", F.col("weather_code").cast("int"))
          .filter(F.col("dt_hour").isNotNull())
          # 末日 07:00 之后为未观测时段，防御性截断（fetch_weather.py 已截断，双保险）
          .filter(F.col("dt_hour") <= F.lit(WINDOW_END))
          .withColumn("weather_level",
                      F.when(F.col("weather_code").isin(LEVEL_CLEAR), F.lit(0))
                       .when(F.col("weather_code").isin(LEVEL_CLOUDY), F.lit(1))
                       .when(F.col("weather_code").isin(LEVEL_RAIN), F.lit(2))
                       .when(F.col("weather_code").isin(LEVEL_STORM), F.lit(3))
                       .when(F.col("weather_code").isin(LEVEL_SNOW_FALLBACK), F.lit(2))
                       .otherwise(F.lit(None).cast("int")))
          .select(*CSV_COLUMNS))

    # ---- 硬校验：任一不过直接退出，不写表（避免脏数据流入成员2 特征工程）----
    n = df.count()
    n_distinct = df.select("dt_hour").distinct().count()
    lo, hi = df.agg(F.min("dt_hour").alias("lo"), F.max("dt_hour").alias("hi")).first()
    n_null_core = df.filter(F.col("temp").isNull() | F.col("humidity").isNull()).count()

    problems = []
    if n != EXPECTED_HOURS:
        problems.append("行数 %d != 预期 %d" % (n, EXPECTED_HOURS))
    if n_distinct != n:
        problems.append("dt_hour 存在重复")
    if lo is None or str(lo) != WINDOW_START:
        problems.append("窗口起点 %s != %s" % (lo, WINDOW_START))
    if hi is None or str(hi) != WINDOW_END:
        problems.append("窗口终点 %s != %s" % (hi, WINDOW_END))
    if n_null_core:
        problems.append("%d 行 temp/humidity 为空" % n_null_core)
    if problems:
        for p in problems:
            print("❌ " + p)
        spark.stop()
        sys.exit(1)

    # ---- 概要统计（实测值，供 data_dictionary / data_quality_report 文档引用）----
    tmin, tmax, hmin, hmax, rain_hours = df.agg(
        F.min("temp"), F.max("temp"), F.min("humidity"), F.max("humidity"),
        F.sum(F.when(F.col("precipitation") > 0, 1).otherwise(0)).alias("rain_hours")).first()
    print(">> 观测窗口：%s ~ %s，共 %d 小时" % (lo, hi, n))
    print(">> 气温 %.1f ~ %.1f ℃，湿度 %d%% ~ %d%%，降水小时数 %s"
          % (tmin, tmax, hmin, hmax, rain_hours))
    for row in df.groupBy("weather_level").count().orderBy("weather_level").collect():
        print(">> weather_level=%s：%d 小时" % (row["weather_level"], row["count"]))

    # ---- 1) Parquet 入 dws（供成员2 Spark join 特征工程）----
    (df.coalesce(1)
     .write.mode("overwrite")
     .parquet(dws + "/weather_hour"))
    print(">> ✔ Parquet → %s/weather_hour" % dws)

    # ---- 2) 平铺 CSV → 本地（仅 1976 行，collect 后直接写单文件，免 part 拼接）----
    out_local = out.replace("file://", "")
    os.makedirs(out_local, exist_ok=True)
    rows = df.orderBy("dt_hour").collect()
    dest = os.path.join(out_local, "weather_hour.csv")
    with open(dest, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(CSV_COLUMNS)
        for r in rows:
            w.writerow(["" if v is None else v for v in r])
    print(">> ✔ 平铺 CSV → %s（%d 字节）" % (dest, os.path.getsize(dest)))

    spark.stop()
    print(">> ✅ 完成。入库：mysql -u bike -pbike123456 --local-infile=1 "
          "--default-character-set=utf8mb4 bikesched < sql/add_weather.sql")


if __name__ == "__main__":
    main()
