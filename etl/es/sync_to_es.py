#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把 /home/hadoop/export 的平铺 CSV 同步进 Elasticsearch（W6 F2，成员1）。

索引与契约（docs/api_contract.md §12）：
    bikesched_station_hour  station_hour 全量 8,685,665 行（无行程小时不同步）
    bikesched_od            od_flow Top500

数据源（etl/spark/export_dws.py 产出，同步在 VM 本地执行，ES 也在 VM）：
    station_hour.csv  station_id, dt_hour, rentals, returns, net_flow
    station_info.csv  station_id, lat, lng, total_trips   → 展示名排名
    calendar.csv      date, weekday, is_weekend, ...      → 补 weekday / is_weekend
    od_flow.csv       from_station, to_station, trip_count, distance_km

展示名与后端 §展示名约定逐字一致：station_info 按 total_trips DESC, station_id ASC
排名 → "热点站点 0001"。

用法（VM 上，ES 已启动）：
    python3 etl/es/sync_to_es.py --index od                  # 先同步小表（500 行）
    python3 etl/es/sync_to_es.py --index hour --limit 100000 # 冒烟：前 10 万行
    python3 etl/es/sync_to_es.py --index hour                # 全量（约 30~60 分钟）
    python3 etl/es/sync_to_es.py --index hour --since 2021-06-15   # 增量
    python3 etl/es/sync_to_es.py --recreate --index all      # 重建索引并全量同步
    python3 etl/es/sync_to_es.py --check                     # 行数核对 + 样例查询

依赖：python3 -m pip install --user "elasticsearch>=8.12,<9" pandas
幂等：_id = station_id|dt_hour（ISO），重复执行覆盖写不产生重复文档。
"""
import argparse
import json
import os
import sys
import time

CSV_DIR_DEFAULT = "/home/hadoop/export"
ES_URL_DEFAULT = "http://127.0.0.1:9200"
HERE = os.path.dirname(os.path.abspath(__file__))

INDEX_HOUR = "bikesched_station_hour"
INDEX_OD = "bikesched_od"
INDEX_OD_HOUR = "bikesched_od_hour"


def log(msg):
    print(time.strftime("[%H:%M:%S] ") + msg, flush=True)


def make_client(url):
    from elasticsearch import Elasticsearch
    return Elasticsearch(url, request_timeout=120)


def ik_available(es):
    """IK 插件在 → 用 ik_max_word/ik_smart；不在 → 退回 standard（功能仍可用）。"""
    try:
        comps = [p.get("component", "") for p in es.cat.plugins(format="json")]
        if any("analysis-ik" in c for c in comps):
            return True
    except Exception as e:  # noqa: BLE001
        log(f"⚠️ 探测 IK 插件失败（{e}），按未安装处理")
    return False


def load_template(es, index, ik):
    """按 index_template.json 建索引；IK 缺失时把 analyzer 替换为 standard。"""
    with open(os.path.join(HERE, "index_template.json"), encoding="utf-8") as f:
        tpl = json.load(f)
    cfg = json.loads(json.dumps(tpl[index]))  # deep copy
    if not ik:
        props = cfg["mappings"]["properties"]
        for p in props.values():
            if p.get("type") == "text":
                p["analyzer"] = "standard"
                p.pop("search_analyzer", None)
        log("⚠️ 未检测到 IK 插件，分词器退回 standard")
    if es.indices.exists(index=index):
        log(f"索引 {index} 已存在（保留，幂等覆盖写）")
    else:
        es.indices.create(index=index, **cfg)
        log(f"✔ 索引已创建：{index}")


def load_display_names(csv_dir):
    """station_info.csv → {station_id: 热点站点 NNNN}，排序口径与后端 _stations_rows 一致。"""
    import pandas as pd
    info = pd.read_csv(
        os.path.join(csv_dir, "station_info.csv"),
        usecols=["station_id", "total_trips"], dtype={"station_id": str})
    info["total_trips"] = info["total_trips"].fillna(0).astype("int64")
    info = info.sort_values(["total_trips", "station_id"],
                            ascending=[False, True], kind="mergesort")
    return {r.station_id: f"热点站点 {i:04d}"
            for i, r in enumerate(info.itertuples(index=False), 1)}


def load_calendar(csv_dir):
    """calendar.csv → {date_str: (weekday, is_weekend)}。"""
    import pandas as pd
    cal = pd.read_csv(
        os.path.join(csv_dir, "calendar.csv"),
        usecols=["date", "weekday", "is_weekend"], dtype={"date": str})
    return {r.date: (int(r.weekday), int(r.is_weekend))
            for r in cal.itertuples(index=False)}


def iso_hour(v):
    """'2021-04-10 01:00:00'（或已带 T）→ '2021-04-10T01:00:00'（ES date 默认格式）。"""
    s = str(v).strip().replace(" ", "T")
    return s[:19]


def sync_od(es, csv_dir, ik):
    import pandas as pd
    load_template(es, INDEX_OD, ik)
    disp = load_display_names(csv_dir)
    od = pd.read_csv(os.path.join(csv_dir, "od_flow.csv"),
                     dtype={"from_station": str, "to_station": str})
    actions = [{
        "_index": INDEX_OD,
        "_id": f"{r.from_station}->{r.to_station}",
        "_source": {
            "from_station": r.from_station, "to_station": r.to_station,
            "from_name": disp.get(r.from_station, r.from_station),
            "to_name": disp.get(r.to_station, r.to_station),
            "trip_count": int(r.trip_count), "distance_km": float(r.distance_km),
        },
    } for r in od.itertuples(index=False)]
    ok_count, errors = bulk_push(es, actions)
    log(f"✔ bikesched_od 同步完成：{ok_count} 行，错误 {len(errors)}")
    if errors:
        log(f"  错误样例：{errors[0]}")


def sync_hour(es, csv_dir, ik, since=None, limit=None):
    import pandas as pd
    load_template(es, INDEX_HOUR, ik)
    disp = load_display_names(csv_dir)
    cal = load_calendar(csv_dir)
    path = os.path.join(csv_dir, "station_hour.csv")

    speedup = since is None  # 全量时临时关刷新加速写入，结束恢复
    if speedup:
        es.indices.put_settings(index=INDEX_HOUR,
                                body={"index": {"refresh_interval": "-1"}})
        log("refresh_interval=-1（全量写入加速，结束后恢复 30s）")

    reader = pd.read_csv(path, chunksize=50000, dtype={"station_id": str})
    total_pushed, total_err, seen = 0, [], 0
    t0 = time.time()
    for chunk in reader:
        if since:
            chunk = chunk[chunk["dt_hour"].str[:10] >= since]
        if chunk.empty:
            continue
        if limit and seen >= limit:
            break
        if limit:
            chunk = chunk.head(limit - seen)
        dates = chunk["dt_hour"].str[:10]
        wd = dates.map(lambda d: cal.get(d, (None, None))[0])
        we = dates.map(lambda d: cal.get(d, (None, None))[1])
        actions = [{
            "_index": INDEX_HOUR,
            "_id": f"{r.station_id}|{iso_hour(r.dt_hour)}",
            "_source": {
                "station_id": r.station_id,
                "display_name": disp.get(r.station_id, r.station_id),
                "dt_hour": iso_hour(r.dt_hour),
                "hour": int(str(r.dt_hour)[11:13]),
                "rentals": int(r.rentals), "returns": int(r.returns),
                "net_flow": int(r.net_flow),
                "weekday": wd.iloc[i], "is_weekend": we.iloc[i],
            },
        } for i, r in enumerate(chunk.itertuples(index=False))]
        ok_count, errors = bulk_push(es, actions)
        total_pushed += ok_count
        total_err += errors
        seen += len(chunk)
        log(f"  已推送 {total_pushed:>9} 行（本批 {ok_count}，累计读取 {seen}，"
            f"{time.time()-t0:.0f}s）")

    # 恢复刷新间隔并强制可见
    if speedup:
        es.indices.put_settings(index=INDEX_HOUR,
                                body={"index": {"refresh_interval": "30s"}})
    es.indices.refresh(index=INDEX_HOUR)
    n = es.count(index=INDEX_HOUR)["count"]
    log(f"✔ bikesched_station_hour 同步完成：本次推送 {total_pushed}，"
        f"错误 {len(total_err)}，索引现 {n} 行")
    if total_err:
        log(f"  错误样例：{total_err[0]}")


def sync_od_hour(es, csv_dir, ik):
    """OD 流向小时聚合（Top500 站对 × 小时）：支持检索页 OD 分支的时间词。"""
    import pandas as pd
    load_template(es, INDEX_OD_HOUR, ik)
    disp = load_display_names(csv_dir)
    cal = load_calendar(csv_dir)
    # 距离从 od_flow.csv 带出（od_flow_hour.csv 的 @distance 列未入库）
    dist = pd.read_csv(os.path.join(csv_dir, "od_flow.csv"),
                       usecols=["from_station", "to_station", "distance_km"],
                       dtype={"from_station": str, "to_station": str})
    dist_map = {(r.from_station, r.to_station): float(r.distance_km)
                for r in dist.itertuples(index=False)}

    oh = pd.read_csv(os.path.join(csv_dir, "od_flow_hour.csv"),
                     dtype={"from_station": str, "to_station": str},
                     parse_dates=["dt_hour"])
    actions = []
    for r in oh.itertuples(index=False):
        dt_iso = str(r.dt_hour).replace(" ", "T")[:19]
        date = dt_iso[:10]
        wd, we = cal.get(date, (None, None))
        actions.append({
            "_index": INDEX_OD_HOUR,
            "_id": f"{r.from_station}|{r.to_station}|{dt_iso}",
            "_source": {
                "from_station": r.from_station, "to_station": r.to_station,
                "pair_key": f"{r.from_station}|{r.to_station}",
                "from_name": disp.get(r.from_station, r.from_station),
                "to_name": disp.get(r.to_station, r.to_station),
                "dt_hour": dt_iso, "hour": int(dt_iso[11:13]),
                "weekday": wd, "is_weekend": we,
                "trip_count": int(r.trip_count),
                "distance_km": dist_map.get((r.from_station, r.to_station)),
            },
        })
    ok_count, errors = bulk_push(es, actions)
    log(f"✔ {INDEX_OD_HOUR} 同步完成：{ok_count} 行，错误 {len(errors)}")
    if errors:
        log(f"  错误样例：{errors[0]}")


def bulk_push(es, actions):
    from elasticsearch import helpers
    ok_count, errors = 0, []
    for ok, item in helpers.streaming_bulk(
            es, actions, chunk_size=5000, request_timeout=120,
            raise_on_error=False, raise_on_exception=False):
        if ok:
            ok_count += 1
        else:
            errors.append(item)
    return ok_count, errors


def check(es):
    for idx in (INDEX_HOUR, INDEX_OD, INDEX_OD_HOUR):
        if not es.indices.exists(index=idx):
            log(f"{idx}: 尚未创建")
            continue
        n = es.count(index=idx)["count"]
        log(f"{idx}: {n} 行")
    r = es.search(index=INDEX_OD, size=2, query={"match_all": {}})
    for h in r["hits"]["hits"]:
        log(f"  od 样例: {h['_source']}")
    r = es.search(index=INDEX_HOUR, size=1,
                  query={"match": {"display_name": "热点站点"}})
    for h in r["hits"]["hits"]:
        log(f"  hour 样例: {h['_source']}")


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--es", default=ES_URL_DEFAULT)
    ap.add_argument("--csv-dir", default=CSV_DIR_DEFAULT)
    ap.add_argument("--index", choices=["all", "hour", "od", "od_hour"], default="all")
    ap.add_argument("--recreate", action="store_true", help="先删后建所选索引")
    ap.add_argument("--since", help="增量：只同步 dt_hour >= 该日期（YYYY-MM-DD）")
    ap.add_argument("--limit", type=int, help="冒烟测试：hour 表只同步前 N 行")
    ap.add_argument("--check", action="store_true", help="只核对行数与样例")
    args = ap.parse_args()

    es = make_client(args.es)
    info = es.info()
    log(f"已连接 ES {info['version']['number']} @ {args.es}")
    if args.check:
        check(es)
        return

    ik = ik_available(es)
    log(f"IK 分词器：{'已安装' if ik else '未安装（standard 兜底）'}")

    if args.recreate:
        targets = {"all": (INDEX_HOUR, INDEX_OD, INDEX_OD_HOUR),
                   "hour": (INDEX_HOUR,), "od": (INDEX_OD,),
                   "od_hour": (INDEX_OD_HOUR,)}[args.index]
        for idx in targets:
            if es.indices.exists(index=idx):
                es.indices.delete(index=idx)
                log(f"已删除索引 {idx}")

    if args.index in ("all", "od"):
        sync_od(es, args.csv_dir, ik)
    if args.index in ("all", "hour"):
        sync_hour(es, args.csv_dir, ik, since=args.since, limit=args.limit)
    if args.index in ("all", "od_hour"):
        sync_od_hour(es, args.csv_dir, ik)
    check(es)


if __name__ == "__main__":
    sys.exit(main())
