#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""OD 流向聚合：从 DWD 行程明细按起点站×终点站聚合行程数，产出两张表。

1. `dws/od_flow`：Top 500 条带距离的线路，供 /api/od/top 接口使用
   输出字段：from_station, to_station, trip_count, distance_km
2. `dws/station_edge`：全量有向边表（约 185 万对），供 ml/community_detection.py
   构建站点关系网做社区发现
   输出字段：from_station, to_station, trip_count

用法：
    spark-submit --master "local[*]" agg_od_flow.py [DWD路径] [DWS路径]
默认：
    DWD = hdfs://localhost:9000/user/hadoop/bikeshare/dwd
    DWS = hdfs://localhost:9000/user/hadoop/bikeshare/dws
"""
import sys
from math import radians, sin, cos, sqrt, atan2

from pyspark.sql import SparkSession, functions as F

DWD_DEFAULT = "hdfs://localhost:9000/user/hadoop/bikeshare/dwd"
DWS_DEFAULT = "hdfs://localhost:9000/user/hadoop/bikeshare/dws"

TOP_N = 500
EARTH_KM = 6371.0

# geohash 反解（与 agg_station_hour.py 保持一致）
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


def haversine_km(lat1, lng1, lat2, lng2):
    """Haversine 球面距离（km）"""
    if lat1 is None or lat2 is None:
        return None
    rlat1, rlng1, rlat2, rlng2 = radians(lat1), radians(lng1), radians(lat2), radians(lng2)
    dlat = rlat2 - rlat1
    dlng = rlng2 - rlng1
    a = sin(dlat / 2) ** 2 + cos(rlat1) * cos(rlat2) * sin(dlng / 2) ** 2
    c = 2 * atan2(sqrt(a), sqrt(1 - a))
    return EARTH_KM * c


def main():
    dwd_path = sys.argv[1] if len(sys.argv) > 1 else DWD_DEFAULT
    dws_path = sys.argv[2] if len(sys.argv) > 2 else DWS_DEFAULT

    spark = (SparkSession.builder
             .appName("bikeshare-agg-od-flow")
             .master("local[*]")
             .getOrCreate())
    spark.sparkContext.setLogLevel("WARN")

    # UDF 必须在 SparkSession 创建之后定义
    _gh_center_udf = F.udf(
        lambda gh: geohash_decode_center(gh) if gh else (None, None),
        "struct<lat:double,lng:double>",
    )
    _haversine_udf = F.udf(haversine_km, "double")

    print(">> 读取 DWD:", dwd_path)
    df = (spark.read.option("delimiter", "\t").option("mode", "PERMISSIVE")
          .schema("start_gh string, end_gh string, start_hour string, end_hour string, duration_sec string")
          .csv(dwd_path)
          .select("start_gh", "end_gh")
          .filter((F.col("start_gh").isNotNull()) & (F.col("end_gh").isNotNull())))

    # ---- 0) 限制端点必须在 station_info（Top 5000 热点站点）中 ----
    # GPT P1-5 警告：不加此过滤，OD 端点可能落在非热点 geohash 里，
    # /api/od/top 接口的地图线路将缺少端点坐标无法渲染
    hot_stations = spark.read.parquet("%s/station_info" % dws_path).select("station_id").distinct()
    df = (df.join(hot_stations, df["start_gh"] == hot_stations["station_id"], how="inner")
            .drop("station_id")
            .join(hot_stations, df["end_gh"] == hot_stations["station_id"], how="inner")
            .drop("station_id"))
    print(">> 过滤后（两端点均在 Top 5000 热点中）剩余行程:", df.count())

    # ---- 1) OD 聚合 ----
    od_all = (df.groupBy(F.col("start_gh").alias("from_station"),
                         F.col("end_gh").alias("to_station"))
                .agg(F.count("*").alias("trip_count"))
                .cache())
    n_pairs = od_all.count()
    print(">> OD 唯一起终点对（两端点均在热点中）:", n_pairs)

    # ---- 2) Top N ----
    od_top = od_all.orderBy(F.desc("trip_count")).limit(TOP_N)

    # ---- 3) geohash 反解坐标 + 距离 ----
    from_center = od_top.withColumn("from_xy", _gh_center_udf("from_station"))
    od_with_center = (from_center
                      .withColumn("to_xy", _gh_center_udf("to_station"))
                      .withColumn("distance_km",
                                  _haversine_udf(
                                      F.col("from_xy.lat"), F.col("from_xy.lng"),
                                      F.col("to_xy.lat"), F.col("to_xy.lng")))
                      .select("from_station", "to_station", "trip_count", "distance_km"))

    od_with_center.cache()
    print(">> OD Top %d 样例:" % TOP_N)
    od_with_center.orderBy(F.desc("trip_count")).show(5, truncate=False)

    # ---- 4) 写 HDFS ----
    out = dws_path + "/od_flow"
    print(">> 写入:", out)
    (od_with_center.write.mode("overwrite")
                    .parquet(out))

    # ---- 5) 全量有向边表（社区发现的输入，od_all 已 cache 可直接复用）----
    edge_out = dws_path + "/station_edge"
    print(">> 写入:", edge_out)
    (od_all.select("from_station", "to_station", "trip_count")
           .write.mode("overwrite")
           .parquet(edge_out))

    spark.stop()
    print(">> OD 聚合完成（od_flow %d 条 / station_edge %d 条）" % (TOP_N, n_pairs))


if __name__ == "__main__":
    main()
