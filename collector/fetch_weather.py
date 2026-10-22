# -*- coding: utf-8 -*-
"""采集深圳逐小时历史天气（open-meteo archive API，免费无密钥）

- 单点（市中心 22.5431, 114.0579）代表全市天气；深圳幅员小，小时级课程用途足够
- timezone=Asia/Shanghai，与骑行数据 START_TIME 的本地时间口径一致
- 请求窗口 2021-04-10 ~ 2021-07-01，返回后截断到 07-01T07:00（骑行观测窗口终点）
- 预期 1976 小时（82 完整日 × 24 + 末日 8 小时），与 station_hour_dense 对齐
- 输出：collector/weather_csv/shenzhen_weather.csv（UTF-8，带表头）

运行（Windows 本机）：
    python fetch_weather.py
"""
import csv
import time
from datetime import datetime
from pathlib import Path

import requests

URL = "https://archive-api.open-meteo.com/v1/archive"
LAT, LNG = 22.5431, 114.0579
START_DATE = "2021-04-10"
END_DATE = "2021-07-01"
CUTOFF = "2021-07-01T07:00"          # 骑行观测窗口终点（末日仅采到 07:00）
EXPECTED_HOURS = 1976                # 82 完整日 × 24 + 末日 8 小时
OUT = Path("weather_csv") / "shenzhen_weather.csv"
FIELDS = ["time", "temperature_2m", "relative_humidity_2m",
          "precipitation", "wind_speed_10m", "weather_code"]


def fetch_hourly():
    """请求整段历史天气，失败重试 3 次"""
    params = {
        "latitude": LAT,
        "longitude": LNG,
        "start_date": START_DATE,
        "end_date": END_DATE,
        "hourly": ",".join(FIELDS[1:]),
        "timezone": "Asia/Shanghai",
    }
    last_err = None
    for attempt in range(1, 4):
        try:
            resp = requests.get(URL, params=params, timeout=60)
            resp.raise_for_status()
            hourly = resp.json().get("hourly")
            if not hourly or not hourly.get("time"):
                raise ValueError("返回缺少 hourly 数据")
            return hourly
        except Exception as exc:
            last_err = exc
            print(f"  第{attempt}次请求失败: {exc}")
            if attempt < 3:
                time.sleep(5 * attempt)
    raise SystemExit(f"❌ 3 次请求均失败：{last_err}")


def main():
    print(f"采集窗口：{START_DATE} ~ {END_DATE}（截断到 {CUTOFF}），单点({LAT}, {LNG})\n")
    hourly = fetch_hourly()

    # ---- 截断到观测窗口终点，拼行 ----
    rows = []
    for i, t in enumerate(hourly["time"]):
        if t > CUTOFF:  # ISO 格式字符串可直接按字典序比较
            break
        rows.append([hourly[f][i] for f in FIELDS])

    # ---- 校验：条数 / 逐小时连续 / 关键字段非空 ----
    if len(rows) != EXPECTED_HOURS:
        raise SystemExit(f"❌ 截断后 {len(rows)} 小时 != 预期 {EXPECTED_HOURS}，请检查 API 返回")
    times = [r[0] for r in rows]
    for a, b in zip(times, times[1:]):
        gap = (datetime.fromisoformat(b) - datetime.fromisoformat(a)).total_seconds()
        if gap != 3600:
            raise SystemExit(f"❌ 时间序列不连续：{a} -> {b}")
    n_null = sum(1 for r in rows if r[1] is None or r[2] is None)
    if n_null:
        raise SystemExit(f"❌ {n_null} 行温度/湿度为空，请检查")

    OUT.parent.mkdir(exist_ok=True)
    with OUT.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(FIELDS)
        w.writerows(rows)

    temps = [r[1] for r in rows]
    rain_hours = sum(1 for r in rows if (r[3] or 0) > 0)
    print(f"✅ {len(rows)} 小时天气已写入 {OUT}")
    print(f"   覆盖 {times[0]} ~ {times[-1]}；气温 {min(temps)}~{max(temps)} ℃；降水小时数 {rain_hours}")


if __name__ == "__main__":
    main()
