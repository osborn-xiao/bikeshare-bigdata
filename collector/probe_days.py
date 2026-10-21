# -*- coding: utf-8 -*-
"""
第一步：探测"入库日期 -> 数据条数"分布
用法：把你的 appKey 填到下面 KEY 里，然后在命令行运行：
    python probe_days.py
结果会打印到屏幕，并保存到 probe_result.csv
"""
import csv
import time

import requests

# ================== 需要你修改的地方 ==================
KEY = "b75bcac9724140058df43f94151408bd"
# =====================================================

URL = "https://opendata.sz.gov.cn/api/29200_00403627/1/service.xhtml"

# 伪装成浏览器，否则会被平台防火墙拦截（403）
HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                  "(KHTML, like Gecko) Chrome/119.0.0.0 Safari/537.36",
    "Accept": "application/json, text/javascript, */*; q=0.01",
}

# 要探测的日期（抽样即可，不必全查）
DAYS = [
    "20210101", "20210102", "20210103", "20210104", "20210106",
    "20210108", "20210111", "20210115", "20210118", "20210122",
    "20210125", "20210129", "20210201", "20210205", "20210208",
    "20210212", "20210215", "20210220", "20210226", "20210301",
    "20210305", "20210310", "20210315", "20210320", "20210325",
    "20210331", "20210410", "20210420", "20210430", "20210510",
    "20210520", "20210531", "20210610", "20210621", "20210630",
    "20210710", "20210720", "20210731", "20210810", "20210820",
    "20210830", "20210901", "20210902", "20210903", "20211001",
    "20211101", "20211201", "20220101", "20220601", "20230101",
]


def probe(day):
    """查询某一天入库的数据总条数"""
    resp = requests.get(
        URL,
        params={"appKey": KEY, "page": 1, "rows": 1, "startDate": day, "endDate": day},
        headers=HEADERS,
        timeout=30,
    )
    resp.raise_for_status()
    body = resp.json()
    return body.get("total", 0)


def main():
    rows = []
    for i, day in enumerate(DAYS, 1):
        try:
            total = probe(day)
            print(f"[{i}/{len(DAYS)}] {day}  入库条数 = {total:,}")
            rows.append([day, total])
        except Exception as exc:  # 网络/接口出错就记下来，不中断
            print(f"[{i}/{len(DAYS)}] {day}  查询失败: {exc}")
            rows.append([day, "ERROR"])
        time.sleep(0.6)  # 温和一点，别把接口打满

    with open("probe_result.csv", "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.writer(f)
        writer.writerow(["入库日期", "条数"])
        writer.writerows(rows)

    ok = [r for r in rows if r[1] not in ("ERROR", 0)]
    if ok:
        best = max(ok, key=lambda r: int(r[1]))
        print("\n探测完成，结果已保存到 probe_result.csv")
        print(f"样本里最多的一天：{best[0]}，{int(best[1]):,} 条")
    else:
        print("\n没有查到有效结果，请检查 appKey 是否填写正确")


if __name__ == "__main__":
    main()
