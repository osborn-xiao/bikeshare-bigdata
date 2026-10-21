#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Spark SQL 聚合：从清洗后的行程明细（DWD）生成
    1. station_hour  站点×小时租还量表
    2. hotspot_stations  热点站点列表（geohash 7 + 热点过滤）
    3. station_info  站点信息表（含由 geohash 反解出的中心经纬度）
    4. calendar      日历表

用法：
    spark-submit --master local[*] agg_station_hour.py <DWD路径> <DWS输出路径>
例如：
    spark-submit --master local[*] agg_station_hour.py \
        hdfs://localhost:9000/user/hadoop/bikeshare/dwd_pilot \
        hdfs://localhost:9000/user/hadoop/bikeshare/dws_pilot
"""
import sys

from pyspark.sql import SparkSession, functions as F
from pyspark.sql.types import StructType, StructField, StringType, DoubleType

# ---------------- 参数 ----------------
DWD_DEFAULT = "hdfs://localhost:9000/user/hadoop/bikeshare/dwd"
DWS_DEFAULT = "hdfs://localhost:9000/user/hadoop/bikeshare/dws"

TOP_N = 5000          # 热点站点最多保留数量
MIN_TRIPS = 200       # 进入热点名单的最低总行程数（整个窗口累计）

# 2021 年窗口内的法定节假日（劳动节、端午节）
HOLIDAYS = [
    "2021-05-01", "2021-05-02", "2021-05-03", "2021-05-04", "2021-05-05",
    "2021-06-12", "2021-06-13", "2021-06-14",
]

# ---------------- geohash 反解（取网格中心点） ----------------
_B32 = "0123456789bcdefghjkmnpqrstuvwxyz"
_B32_INDEX = {c: i for i, c in enumerate(_B32)}


def geohash_decode_center(gh):
    """由 geohash 字符串反解出网格中心的 (lat, lng)"""
    lat_i = [-90.0, 90.0]
    lng_i = [-180.0, 180.0]
    even = True
    for ch in gh:
        cd = _B32_INDEX[ch]
        for mask in (16, 8, 4, 2, 1):
            if even:
                mid = (lng_i[0] + lng_i[1]) / 2.0
                if cd & mask:
                    lng_i[0] = mid
                else:
                    lng_i[1] = mid
            else:
                mid = (lat_i[0] + lat_i[1]) / 2.0
                if cd & mask:
                    lat_i[0] = mid
                else:
                    lat_i[1] = mid
            even = not even
    return (lat_i[0] + lat_i[1]) / 2.0, (lng_i[0] + lng_i[1]) / 2.0


_gh_center_udf = F.udf(
    lambda gh: geohash_decode_center(gh) if gh else (None, None),
    StructType([StructField("lat", DoubleType()), StructField("lng", DoubleType())]),
)


def main():
    dwd_path = sys.argv[1] if len(sys.argv) > 1 else DWD_DEFAULT
    dws_path = sys.argv[2] if len(sys.argv) > 2 else DWS_DEFAULT

    spark = (SparkSession.builder
             .appName("bikeshare-agg-station-hour")
             .master("local[*]")
             .getOrCreate())
    spark.sparkContext.setLogLevel("WARN")

    schema = StructType([
        StructField("start_gh", StringType()),
        StructField("end_gh", StringType()),
        StructField("start_hour", StringType()),
        StructField("end_hour", StringType()),
        StructField("duration_sec", StringType()),
    ])

    print(">> 读取 DWD:", dwd_path)
    df = (spark.read.option("delimiter", "\t").option("mode", "PERMISSIVE")
          .schema(schema).csv(dwd_path).cache())
    dwd_rows = df.count()
    print(">> DWD 行程数:", dwd_rows)

    # ---- 1) 租车/还车长表 -> 站点×小时聚合 ----
    rentals = (df.select(F.col("start_gh").alias("station_id"),
                         F.col("start_hour").alias("dt_hour"))
               .withColumn("rentals", F.lit(1)).withColumn("returns", F.lit(0)))
    returns = (df.select(F.col("end_gh").alias("station_id"),
                         F.col("end_hour").alias("dt_hour"))
               .withColumn("rentals", F.lit(0)).withColumn("returns", F.lit(1)))

    station_hour_all = (rentals.union(returns)
                        .groupBy("station_id", "dt_hour")
                        .agg(F.sum("rentals").alias("rentals"),
                             F.sum("returns").alias("returns"))
                        .withColumn("net_flow", F.col("rentals") - F.col("returns")))
    station_hour_all.cache()
    print(">> 全部站点×小时行数:", station_hour_all.count())

    # ---- 2) 热点站点过滤 ----
    station_total = (station_hour_all
                     .groupBy("station_id")
                     .agg((F.sum("rentals") + F.sum("returns")).alias("trips")))
    hotspot = (station_total
               .filter(F.col("trips") >= MIN_TRIPS)
               .orderBy(F.desc("trips"))
               .limit(TOP_N)
               .cache())
    n_hot = hotspot.count()
    print(">> 热点站点数:", n_hot, "(阈值 >= %d 行程, 上限 %d)" % (MIN_TRIPS, TOP_N))

    station_hour = (station_hour_all
                    .join(F.broadcast(hotspot.select("station_id")), "station_id")
                    .select("station_id", "dt_hour", "rentals", "returns", "net_flow"))
    station_hour.cache()
    print(">> 热点站点×小时行数:", station_hour.count())

    # ---- 3) 站点信息表：geohash 反解中心坐标 ----
    station_info = (hotspot.select("station_id", "trips")
                    .withColumn("center", _gh_center_udf(F.col("station_id")))
                    .select("station_id",
                            F.col("center.lat").alias("lat"),
                            F.col("center.lng").alias("lng"),
                            F.col("trips").alias("total_trips"))
                    .orderBy(F.desc("total_trips")))

    # ---- 4) 日历表 ----
    cal = (station_hour.select(F.substring("dt_hour", 1, 10).alias("date_str"))
           .distinct()
           .withColumn("date", F.to_date("date_str")))
    holiday_col = F.when(F.col("date_str").isin(HOLIDAYS), F.lit(1)).otherwise(F.lit(0))
    cal = (cal
           .withColumn("weekday", F.dayofweek("date"))          # 1=周日 ... 7=周六
           .withColumn("is_weekend", F.when(F.col("weekday").isin(1, 7), 1).otherwise(0))
           .withColumn("is_holiday", holiday_col)
           .withColumn("month", F.month("date"))
           .withColumn("season",
                       F.when(F.col("month").between(3, 5), "春")
                        .when(F.col("month").between(6, 8), "夏")
                        .when(F.col("month").between(9, 11), "秋")
                        .otherwise("冬"))
           .select("date", "weekday", "is_weekend", "is_holiday", "season")
           .orderBy("date"))

    # ---- 5) 落盘 ----
    print(">> 写出到:", dws_path)
    (station_hour.write.mode("overwrite")
     .parquet(dws_path + "/station_hour"))
    (hotspot.select("station_id", "trips").write.mode("overwrite")
     .parquet(dws_path + "/hotspot_stations"))
    (station_info.write.mode("overwrite")
     .parquet(dws_path + "/station_info"))
    (cal.write.mode("overwrite")
     .parquet(dws_path + "/calendar"))

    print(">> station_hour 预览:")
    station_hour.orderBy(F.desc("rentals")).show(5, truncate=False)
    print(">> station_info 预览:")
    station_info.show(5, truncate=False)
    print(">> calendar 预览:")
    cal.show(5, truncate=False)

    spark.stop()
    print(">> 聚合完成")


if __name__ == "__main__":
    main()
