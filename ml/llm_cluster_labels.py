#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""W6 F3：LLM / 规则模板 自动生成簇画像标签（成员3 整项）。

用法：
    python ml/llm_cluster_labels.py --method geo    --provider template
    python ml/llm_cluster_labels.py --method flow   --provider template
    python ml/llm_cluster_labels.py --method geo    --provider llm      # 需自备 Key

环境变量（--provider llm 时）：
    LLM_BASE_URL  OpenAI 兼容接口，如 https://dashscope.aliyuncs.com/compatible-mode/v1
    LLM_API_KEY   你的 Key（成员3 自备，与成员1/2 无依赖）
    LLM_MODEL     模型名，如 qwen-plus / glm-4-flash / gpt-4o-mini

行为：
    1. 从 bikesched 库聚合每个簇的画像特征（24h 租还均值/站、站点数、
       经纬度包围盒、Top5 站点、工作日/周末差异）——全部现表直查，无需新算；
    2. --provider template：按早/晚峰值小时与净流出率匹配 6 个预置画像模板；
       --provider llm：逐簇调用 OpenAI 兼容接口，只收 JSON
       {label, description, tags[]}，重试 2 次，解析失败自动降级模板；
    3. 结果幂等写 cluster_ai_label（先删后写，schema 见 sql/add_ai_label.sql）。

口径与契约一致：24h 均值为「每站均值」（曲线合计 ÷ 簇内站点数），
method=geo 读 cluster_result、method=flow 读 station_community
（community_id=-1 为孤立站点，跳过不生成）。
"""
import argparse
import json
import math
import os
import sys
import urllib.request
from datetime import datetime

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")  # Windows GBK 控制台兼容

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "backend"))
from config import DB  # noqa: E402
import pymysql  # noqa: E402

GAP_THRESHOLD = 5  # 与 ml/rebalance_optimal.py 一致（此处仅用于描述文案口径统一）

# ---- 规则模板（降级预案：无 API Key 也能演示，答辩说明两版并存）----
TEMPLATES = [
    # (名称, 判定函数(早峰h, 晚峰h, 日净流出率, 早峰强), 一句话模板, 特征词)
    ("居住通勤型", lambda e, v, r, m: m and e <= 9 and v >= 16,
     "早高峰租出集中、晚高峰还车集中，呈典型潮汐通勤特征", "通勤,潮汐,居住区"),
    ("商务办公型", lambda e, v, r, m: (not m) and e <= 9 and v >= 16,
     "早高峰大量还车、晚间集中租出，为办公聚集区", "办公,通勤,商务区"),
    ("交通枢纽型", lambda e, v, r, mm: abs(r) < 0.08 and max(e, v) >= 1,
     "全天租还两旺且净流出接近零，交换量大，交通枢纽特征", "枢纽,全天均衡,换乘"),
    ("生活服务型", lambda e, v, r, m: r > 0.08,
     "白天持续净流出，车辆单向流向该片区，生活服务配套集中", "生活服务,白天活跃,净流入"),
    ("游憩型", lambda e, v, r, m: r < -0.08,
     "白天持续净流入后傍晚回流，周末差异明显，游憩休闲特征", "游憩,休闲,周末"),
    ("均衡型", True,
     "租还节奏平缓、无明显单峰，需求全天均衡分布", "均衡,平稳,日常"),
]


def q(conn, sql, args=None):
    with conn.cursor() as cur:
        cur.execute(sql, args or ())
        return cur.fetchall()


def assign_table(method):
    return "cluster_result" if method == "geo" else "station_community"


def id_col(method):
    return "cluster_id" if method == "geo" else "community_id"


def fetch_profiles(conn, method):
    """聚合每个簇的画像特征（SQL 端聚合，避免拉 869 万行明细）。
    返回 {cluster_id: profile_dict}，孤立站(-1)跳过。"""
    tab, cid = assign_table(method), id_col(method)
    stations = q(conn, f"""
        SELECT a.{cid} AS cid, a.station_id, si.lat, si.lng, si.total_trips
        FROM {tab} a JOIN station_info si ON si.station_id = a.station_id""")
    # 小时曲线（含周末拆分）：GROUP BY cid,h,weekend —— 每簇最多 48 行
    curves = q(conn, f"""
        SELECT a.{cid} AS cid, HOUR(sh.dt_hour) AS h, (c.is_weekend = 1) AS is_weekend,
               SUM(sh.rentals) AS rentals, SUM(sh.returns) AS returns,
               SUM(sh.net_flow) AS net_flow
        FROM {tab} a
        JOIN station_hour sh ON sh.station_id = a.station_id
        LEFT JOIN calendar c ON c.date = DATE(sh.dt_hour)
        GROUP BY cid, h, is_weekend""")
    prof = {}
    for r in stations:
        if r["cid"] is None or r["cid"] == -1:
            continue
        p = prof.setdefault(r["cid"], {
            "cluster_id": r["cid"], "stations": [],
            "hours": [[0, 0] for _ in range(24)],
            "weekend_hours": [[0, 0] for _ in range(24)],
            "weekday_hours": [[0, 0] for _ in range(24)],
            "net_flow_sum": 0,
        })
        p["stations"].append((r["station_id"], float(r["lat"] or 0), float(r["lng"] or 0),
                              int(r["total_trips"] or 0)))
    for r in curves:
        p = prof.get(r["cid"])
        if not p:
            continue
        bucket = p["weekend_hours"] if r["is_weekend"] else p["weekday_hours"]
        bucket[r["h"]][0] += int(r["rentals"]); bucket[r["h"]][1] += int(r["returns"])
        p["hours"][r["h"]][0] += int(r["rentals"]); p["hours"][r["h"]][1] += int(r["returns"])
        p["net_flow_sum"] += int(r["net_flow"] or 0)
    # 每站均值曲线 + 峰值特征
    for p in prof.values():
        n = max(1, len(p["stations"]))
        p["n"] = len(p["stations"])
        p["per_station_hours"] = [[round(a / n, 1), round(b / n, 1)] for a, b in p["hours"]]
        rents = [x[0] for x in p["per_station_hours"]]
        rets = [x[1] for x in p["per_station_hours"]]
        p["morning_peak_h"] = max(range(5, 11), key=lambda h: rents[h])
        p["evening_peak_h"] = max(range(16, 22), key=lambda h: rets[h])
        trips_sum = sum(a + b for a, b in p["hours"])
        p["net_rate"] = round(p["net_flow_sum"] / max(1, trips_sum), 3)
        # 早峰租出 vs 晚峰还车 谁更强 → 通勤方向
        p["morning_strong"] = rents[p["morning_peak_h"]] >= rets[p["evening_peak_h"]]
        wd = sum(a + b for a, b in p["weekday_hours"])
        we = sum(a + b for a, b in p["weekend_hours"])
        p["weekend_diff"] = round(we / max(1, wd), 3)
        p["bbox"] = {
            "min_lat": min(x[1] for x in p["stations"]), "max_lat": max(x[1] for x in p["stations"]),
            "min_lng": min(x[2] for x in p["stations"]), "max_lng": max(x[2] for x in p["stations"]),
        }
        p["top5"] = sorted(p["stations"], key=lambda x: -x[3])[:5]
    return prof


def template_label(p):
    """单簇绝对阈值版（LLM 单簇降级用）。"""
    for name, cond, desc, tags in TEMPLATES:
        try:
            if cond(p["morning_peak_h"], p["evening_peak_h"], p["net_rate"], p["morning_strong"]) is True:
                return {"label": name, "description": desc, "tags": tags.split(",")}
        except Exception:
            continue
    name, desc, tags = TEMPLATES[-1][0], TEMPLATES[-1][2], TEMPLATES[-1][3].split(",")
    return {"label": name, "description": desc, "tags": tags}


def template_assign_all(prof):
    """簇间相对排名分配（template provider 主路径）：
    绝对阈值会把几乎所有簇判成同一类；改为按净流出率、潮汐方向、
    峰值集中度在全部簇之间排序分配 6 类画像。"""
    cids = sorted(prof)
    if len(cids) <= 1:
        return {c: template_label(prof[c]) for c in cids}
    out = {}

    def set_label(cid, tpl):
        name, desc, tags = tpl[0], tpl[2], tpl[3]  # TEMPLATES 元组含判定函数，跳过
        out[cid] = {"label": name, "description": desc, "tags": tags.split(",")}

    by_tpl = {t[0]: t for t in TEMPLATES}
    rest = list(cids)
    rest.sort(key=lambda c: prof[c]["net_rate"])
    k = max(1, len(rest) // 4)
    for c in rest[:k]:            # 净流入最强 → 生活服务型
        set_label(c, by_tpl["生活服务型"])
    for c in rest[-k:]:           # 净流出最强 → 游憩型
        set_label(c, by_tpl["游憩型"])
    rest = rest[k:len(rest) - k] if len(rest) > 2 * k else []
    if rest:
        # 潮汐方向指数：早峰租出高出日均值越多为正，晚峰还车高出越多为负
        def tide(c):
            p = prof[c]
            avg = sum(x[0] for x in p["per_station_hours"]) / 24 or 1
            avg_r = sum(x[1] for x in p["per_station_hours"]) / 24 or 1
            return (p["per_station_hours"][p["morning_peak_h"]][0] / avg
                    - p["per_station_hours"][p["evening_peak_h"]][1] / avg_r)
        rest.sort(key=tide)
        set_label(rest[0], by_tpl["商务办公型"])     # 早还晚取，办公区
        if len(rest) > 1:
            set_label(rest[-1], by_tpl["居住通勤型"])  # 早取晚还，居住区
        mid = rest[1:len(rest) - 1] if len(rest) > 2 else []
        # 中间簇按峰值集中度分枢纽/均衡
        def peakiness(c):
            p = prof[c]
            vals = [a + b for a, b in p["per_station_hours"]]
            avg = sum(vals) / 24 or 1
            return max(vals) / avg
        mid.sort(key=peakiness, reverse=True)
        if mid:
            set_label(mid[0], by_tpl["交通枢纽型"])
        for c in mid[1:]:
            set_label(c, by_tpl["均衡型"])
    return out


def llm_label(p, cfg):
    """OpenAI 兼容 chat/completions；返回 None 表示失败（调用方降级模板）。"""
    summary = {
        "cluster_id": p["cluster_id"], "station_count": p["n"],
        "per_station_hourly_rentals": [x[0] for x in p["per_station_hours"]],
        "per_station_hourly_returns": [x[1] for x in p["per_station_hours"]],
        "morning_peak_hour": p["morning_peak_h"], "evening_peak_hour": p["evening_peak_h"],
        "net_outflow_rate": p["net_rate"], "weekend_to_weekday_ratio": p["weekend_diff"],
        "bbox": p["bbox"], "top5_stations": [s[0] for s in p["top5"]],
    }
    body = json.dumps({
        "model": cfg["model"],
        "messages": [
            {"role": "system", "content":
             "你是共享单车运营分析师。根据簇的 24 小时租还画像输出中文画像标签。"
             "只输出 JSON：{\"label\":\"四~八字短标签\",\"description\":\"一句话画像（含关键数字），"
             "不超过60字\",\"tags\":[\"特征词\",\"特征词\",\"特征词\"]}，不要输出其他内容。"},
            {"role": "user", "content": json.dumps(summary, ensure_ascii=False)},
        ],
        "temperature": 0.3,
    }).encode()
    req = urllib.request.Request(
        cfg["base_url"].rstrip("/") + "/chat/completions", data=body,
        headers={"Content-Type": "application/json",
                 "Authorization": f"Bearer {cfg['api_key']}"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        text = json.load(resp)["choices"][0]["message"]["content"]
    text = text[text.find("{"): text.rfind("}") + 1]  # 剥掉可能的 ```json 围栏
    out = json.loads(text)
    assert out.get("label") and out.get("description")
    out["tags"] = [str(t) for t in (out.get("tags") or [])][:6]
    return {"label": str(out["label"])[:64], "description": str(out["description"])[:255],
            "tags": out["tags"]}


def save(conn, method, rows):
    with conn.cursor() as cur:
        cur.execute("DELETE FROM cluster_ai_label WHERE method = %s", (method,))
        cur.executemany(
            "INSERT INTO cluster_ai_label (method, cluster_id, label, description, tags, model) "
            "VALUES (%s,%s,%s,%s,%s,%s)",
            [(method, r["cluster_id"], r["label"], r["description"], ",".join(r["tags"]), r["model"])
             for r in rows])
    conn.commit()


def main():
    ap = argparse.ArgumentParser(description="W6 F3 簇画像标签生成（LLM / 规则模板）")
    ap.add_argument("--method", required=True, choices=["geo", "flow"])
    ap.add_argument("--provider", default="template", choices=["llm", "template"])
    args = ap.parse_args()

    conn = pymysql.connect(autocommit=True,
                           cursorclass=pymysql.cursors.DictCursor, **DB)
    with conn.cursor() as cur:
        cur.execute(
            "CREATE TABLE IF NOT EXISTS cluster_ai_label ("
            "method VARCHAR(8) NOT NULL, cluster_id INT NOT NULL, "
            "label VARCHAR(64) NOT NULL, description VARCHAR(255) NOT NULL, "
            "tags VARCHAR(255) DEFAULT NULL, model VARCHAR(64) DEFAULT NULL, "
            "generated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP, "
            "PRIMARY KEY (method, cluster_id)) ENGINE=InnoDB")
    prof = fetch_profiles(conn, args.method)
    if not prof:
        print(f"❌ method={args.method} 没有可用的簇数据（检查 {assign_table(args.method)} 表）")
        sys.exit(1)

    cfg = {"base_url": os.getenv("LLM_BASE_URL", ""), "api_key": os.getenv("LLM_API_KEY", ""),
           "model": os.getenv("LLM_MODEL", "")}
    use_llm = args.provider == "llm" and all(cfg.values())
    if args.provider == "llm" and not use_llm:
        print("⚠️ LLM_BASE_URL / LLM_API_KEY / LLM_MODEL 未配齐，自动降级 template")
    if use_llm:
        rows = []
        for cid in sorted(prof):
            p = prof[cid]
            got, model_tag = None, "template:v1"
            for attempt in (1, 2):
                try:
                    got = llm_label(p, cfg)
                    model_tag = f"llm:{cfg['model']}"
                    break
                except Exception as exc:
                    print(f"  簇{cid} LLM 第{attempt}次失败：{exc}")
            if got is None:
                print(f"  簇{cid} 降级模板")
                got = template_label(p)
            rows.append({**got, "cluster_id": cid, "model": model_tag})
            print(f"  簇{cid}（{p['n']}站）→ {got['label']} | {got['description']}")
    else:
        assigned = template_assign_all(prof)
        rows = [{**assigned[cid], "cluster_id": cid, "model": "template:v1"}
                for cid in sorted(assigned)]
        for r in rows:
            print(f"  簇{r['cluster_id']}（{prof[r['cluster_id']]['n']}站）→ {r['label']} | {r['description']}")

    save(conn, args.method, rows)
    print(f">> ✅ 已写入 cluster_ai_label：method={args.method}，{len(rows)} 簇"
          f"（provider={'llm' if use_llm and rows and rows[0]['model'].startswith('llm') else 'template'}）")
    conn.close()


if __name__ == "__main__":
    main()
