# -*- coding: utf-8 -*-
"""
第二步：批量下载深圳共享单车订单数据
- 按入库日期逐天抓取，每天存一个 CSV 文件
- 支持断点续跑：已完成的文件自动跳过，中断后重新运行即可继续
运行：
    python fetch_orders.py
"""
import csv
import math
import time
from datetime import date, timedelta
from pathlib import Path

import os

import requests

# ================== 需要你确认的地方 ==================
# 请在本机设置环境变量 SZ_APP_KEY，或直接把下方 "" 替换为你的真实 appKey
KEY = os.environ.get("SZ_APP_KEY", "")
START_DATE = "20210410"                     # 采集窗口起始（入库日期）
END_DATE = "20210630"                       # 采集窗口结束（入库日期）
OUT_DIR = "raw_csv"                         # CSV 输出文件夹
ROWS_PER_PAGE = 10000                       # 平台单页上限
SLEEP = 1.0                                 # 每次请求间隔（秒），放慢防限流
# =====================================================

URL = "https://opendata.sz.gov.cn/api/29200_00403627/1/service.xhtml"
FIELDS = ["START_TIME", "START_LAT", "START_LNG", "END_TIME", "END_LAT", "END_LNG", "USER_ID", "COM_ID"]

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                  "(KHTML, like Gecko) Chrome/119.0.0.0 Safari/537.36",
    "Accept": "application/json, text/javascript, */*; q=0.01",
}


def daterange(d1: str, d2: str):
    """生成 [d1, d2] 之间的所有日期字符串 yyyymmdd"""
    a = date(int(d1[:4]), int(d1[4:6]), int(d1[6:]))
    b = date(int(d2[:4]), int(d2[4:6]), int(d2[6:]))
    cur = a
    while cur <= b:
        yield cur.strftime("%Y%m%d")
        cur += timedelta(days=1)


def fetch_page(day: str, page: int):
    """请求一页数据，失败自动重试 3 次；返回 (records, total)"""
    for attempt in range(1, 4):
        try:
            resp = requests.get(
                URL,
                params={
                    "appKey": KEY,
                    "page": page,
                    "rows": ROWS_PER_PAGE,
                    "startDate": day,
                    "endDate": day,
                },
                headers=HEADERS,
                timeout=60,
            )
            resp.raise_for_status()
            body = resp.json()
            return body.get("data") or [], body.get("total", 0)
        except requests.exceptions.HTTPError as exc:
            # 403 = 被平台限流/拉黑，等久一点再试
            wait = 60 * attempt if "403" in str(exc) else 2 * attempt
            print(f"    第{page}页第{attempt}次请求失败: {exc}（等 {wait} 秒后重试）")
            if attempt < 3:
                time.sleep(wait)
        except Exception as exc:
            print(f"    第{page}页第{attempt}次请求失败: {exc}")
            if attempt < 3:
                time.sleep(2 * attempt)
    return None, None  # 重试全失败


def fetch_day(day: str):
    """抓取某一天的全部数据，写入 raw_csv/orders_<day>.csv"""
    out = Path(OUT_DIR)
    out.mkdir(exist_ok=True)
    final = out / f"orders_{day}.csv"
    if final.exists() and final.stat().st_size > 0:
        print(f"{day}  已完成，跳过")
        return

    part = out / f"orders_{day}.csv.part"
    with part.open("w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(FIELDS)

        page, collected, total = 1, 0, None
        while True:
            records, t = fetch_page(day, page)
            if records is None:
                print(f"{day}  连续请求失败，今天先放弃（删掉 .part 文件可重试）")
                return
            if total is None:
                total = t
                if total == 0:
                    print(f"{day}  该日无数据")
                    part.unlink()
                    return
                print(f"{day}  共 {total:,} 条，约 {math.ceil(total / ROWS_PER_PAGE)} 页")

            if not records:
                break
            for rec in records:
                writer.writerow([rec.get(k, "") for k in FIELDS])
            collected += len(records)
            print(f"    第{page}页 完成，累计 {collected:,}/{total:,}", end="\r")

            if collected >= total:
                break
            page += 1
            time.sleep(SLEEP)

    if total is not None and collected >= total:
        part.rename(final)
        print(f"{day}  完成！共 {collected:,} 条 -> {final}")
    else:
        print(f"{day}  条数不符（收到 {collected:,}/预期 {total:,}），.part 文件保留供检查")


def main():
    print(f"采集窗口：{START_DATE} ~ {END_DATE}，输出到 ./{OUT_DIR}/\n")
    for day in daterange(START_DATE, END_DATE):
        fetch_day(day)
        final = Path(OUT_DIR) / f"orders_{day}.csv"
        if not final.exists():
            # 某天没抓完（限流/断网），等 2 分钟再继续，给平台降温
            print("    等待 120 秒后继续……")
            time.sleep(120)
    print("\n全部结束。检查 raw_csv 文件夹：文件大小正常、没有 .part 残留即成功。")


if __name__ == "__main__":
    main()
