#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""MapReduce 清洗作业 —— Mapper

输入：stdin 逐行读取原始 CSV（每文件首行为表头）
输出：制表符分隔的 "key\tvalue"
      key   = USER_ID|START_TIME（去重键）
      value = start_gh, end_gh, start_hour, end_hour, duration_sec

清洗规则：
  1. 跳过表头
  2. 字段数必须为 8
  3. 起点/终点坐标须落在深圳市范围内
  4. 骑行时长须在 [60s, 24h] 内
  5. USER_ID 不能为空
各规则的命中次数通过 Hadoop 计数器（组名 BikeClean）上报，供数据质量报告使用。
"""
import sys
from datetime import datetime

# ---------- geohash 编码 ----------
_B32 = "0123456789bcdefghjkmnpqrstuvwxyz"


def geohash(lat: float, lng: float, prec: int = 7) -> str:
    lat_i = [-90.0, 90.0]
    lng_i = [-180.0, 180.0]
    out = []
    bit = 0
    ch = 0
    even = True
    while len(out) < prec:
        if even:
            mid = (lng_i[0] + lng_i[1]) / 2.0
            if lng > mid:
                ch = ch * 2 + 1
                lng_i[0] = mid
            else:
                ch = ch * 2
                lng_i[1] = mid
        else:
            mid = (lat_i[0] + lat_i[1]) / 2.0
            if lat > mid:
                ch = ch * 2 + 1
                lat_i[0] = mid
            else:
                ch = ch * 2
                lat_i[1] = mid
        even = not even
        bit += 1
        if bit == 5:
            out.append(_B32[ch])
            bit = 0
            ch = 0
    return "".join(out)


# ---------- 参数 ----------
GH_PREC = 7                       # geohash 位数（约 150m 网格）
LAT_MIN, LAT_MAX = 22.40, 22.90   # 深圳市纬度范围
LNG_MIN, LNG_MAX = 113.70, 114.65  # 深圳市经度范围
MIN_DUR, MAX_DUR = 60, 86400      # 骑行时长区间（秒）


def counter(name: str) -> None:
    """通过 stderr 上报 Hadoop 计数器"""
    sys.stderr.write("reporter:counter:BikeClean,%s,1\n" % name)


def main() -> None:
    for line in sys.stdin:
        line = line.rstrip("\r\n")
        if not line or line.startswith("START_TIME"):
            counter("skip_header")
            continue

        p = line.split(",")
        if len(p) != 8:
            counter("malformed_field_count")
            continue

        start_time, s_lat, s_lng, end_time, e_lat, e_lng, user_id, _com_id = p

        if not user_id:
            counter("missing_user_id")
            continue

        try:
            s_lat = float(s_lat)
            s_lng = float(s_lng)
            e_lat = float(e_lat)
            e_lng = float(e_lng)
        except ValueError:
            counter("coord_parse_error")
            continue

        if not (LAT_MIN <= s_lat <= LAT_MAX and LNG_MIN <= s_lng <= LNG_MAX
                and LAT_MIN <= e_lat <= LAT_MAX and LNG_MIN <= e_lng <= LNG_MAX):
            counter("coord_out_of_range")
            continue

        try:
            s_dt = datetime.strptime(start_time[:19], "%Y-%m-%d %H:%M:%S")
            e_dt = datetime.strptime(end_time[:19], "%Y-%m-%d %H:%M:%S")
        except ValueError:
            counter("time_parse_error")
            continue

        dur = (e_dt - s_dt).total_seconds()
        if dur < MIN_DUR or dur > MAX_DUR:
            counter("duration_out_of_range")
            continue

        start_gh = geohash(s_lat, s_lng, GH_PREC)
        end_gh = geohash(e_lat, e_lng, GH_PREC)

        key = "%s|%s" % (user_id, start_time)
        val = "%s\t%s\t%s\t%s\t%d" % (
            start_gh, end_gh,
            start_time[:13] + ":00:00",
            end_time[:13] + ":00:00",
            int(dur),
        )
        sys.stdout.write("%s\t%s\n" % (key, val))


if __name__ == "__main__":
    main()
