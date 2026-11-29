"""Flask REST API —— 契约见 docs/api_contract.md，字段/口径与其严格一致。

数据源：本地 MariaDB/MySQL `bikesched` 库（成员1 分发包导入）。
真实结果（predict/model_eval/cluster/rebalance）已入库；若换到空库，上述接口
在对应表为空时自动降级为 mocks.py 的确定性 mock，出数后无需改代码自动切换。
默认模型为 lr（测试集 RMSE/R² 最优）。
"""
import datetime as dt
import math
import time

from flask import Flask, jsonify, request
from flask_cors import CORS

import config
import mocks
from db import query, table_exists

app = Flask(__name__)
CORS(app)

_cache = {}


def cached(key, ttl, fn):
    now = time.time()
    if key not in _cache or now - _cache[key][0] > ttl:
        _cache[key] = (now, fn())
    return _cache[key][1]


def ok(data):
    return jsonify({"code": 0, "msg": "ok", "data": data})


def err(msg, code=1):
    return jsonify({"code": code, "msg": msg, "data": None}), 400


def clean(s):
    """CSV 载入的字符串可能带 \\r 尾巴。"""
    return s.strip() if isinstance(s, str) else s


def iso(v):
    if isinstance(v, (dt.datetime, dt.date)):
        return v.isoformat(sep="T") if isinstance(v, dt.datetime) else v.isoformat()
    return v


# ---------- 1. 站点列表 ----------
def _stations_rows():
    """展示名契约（api_contract §展示名约定）：按 total_trips 全站降序 4 位补零，
    实时生成不落库。中文前缀在 Python 拼，避免 SQL 字面量的字符集坑。"""
    def load():
        rows = query(
            "SELECT station_id, lat, lng, cluster_id, cluster_label, capacity, total_trips "
            "FROM station_info ORDER BY total_trips DESC, station_id ASC")
        return [{**r, "display_name": f"热点站点 {i:04d}",
                 "cluster_label": clean(r["cluster_label"]),
                 "lat": float(r["lat"]), "lng": float(r["lng"])}
                for i, r in enumerate(rows, 1)]
    return cached("stations", 300, load)


@app.get("/api/stations")
def stations():
    return ok(_stations_rows())


# ---------- 2. 运营总览 ----------
@app.get("/api/overview")
def overview():
    def calc():
        # 全表 8.6M 行聚合，实测 ~27s，结果缓存放长（数据静态不会变）
        peak = query(
            "SELECT dt_hour, SUM(rentals + returns) s FROM station_hour "
            "GROUP BY dt_hour ORDER BY s DESC LIMIT 1")
        rng = query("SELECT MIN(dt_hour) a, MAX(dt_hour) b FROM station_hour")
        cnt = query("SELECT COUNT(*) c FROM station_info")[0]["c"]
        p = peak[0]
        return {
            "total_trips": config.TOTAL_TRIPS,
            "active_stations": cnt,
            "peak_hour": int(p["dt_hour"].strftime("%H")),
            "peak_trips": int(p["s"]),
            "date_range": [rng[0]["a"].date().isoformat(),
                           rng[0]["b"].date().isoformat()],
        }
    return ok(cached("overview", 24 * 3600, calc))


# ---------- 3. 热力图 ----------
@app.get("/api/heatmap")
def heatmap():
    hour = request.args.get("hour", type=int)
    if hour is None or not 0 <= hour <= 23:
        return err("hour 必填且需在 0-23")
    date = request.args.get("date")
    if date:
        rows = query(
            "SELECT sh.station_id, si.lat, si.lng, sh.rentals + sh.returns AS demand "
            "FROM station_hour sh JOIN station_info si USING(station_id) "
            "WHERE DATE(sh.dt_hour) = %s AND HOUR(sh.dt_hour) = %s", (date, hour))
        disp = {s["station_id"]: s["display_name"] for s in _stations_rows()}
        return ok([{"station_id": r["station_id"],
                    "display_name": disp.get(r["station_id"]),
                    "lat": float(r["lat"]), "lng": float(r["lng"]),
                    "demand": round(float(r["demand"]))}
                   for r in rows])
    # 窗口日均：一次聚合出 hour×station 全矩阵并缓存 24h（首查 ~35s，
    # 之后 24 个小时滑块/播放全部瞬时响应，不重复扫 8.6M 行）
    def matrix():
        pos = {r["station_id"]: (r["lat"], r["lng"], r["display_name"])
               for r in cached("stations", 300, _stations_rows)}
        by_hour = {h: [] for h in range(24)}
        for r in query("SELECT station_id, HOUR(dt_hour) h, "
                       "AVG(rentals + returns) d FROM station_hour "
                       "FORCE INDEX (idx_station_dt_rh) "
                       "GROUP BY station_id, h"):
            p = pos.get(r["station_id"])
            if p:
                by_hour[int(r["h"])].append(
                    {"station_id": r["station_id"], "display_name": p[2],
                     "lat": p[0], "lng": p[1],
                     "demand": round(float(r["d"]))})
        return by_hour
    m = cached("heatmap_matrix", 24 * 3600, matrix)
    return ok(m.get(hour, []))


# ---------- 4. 趋势分析 ----------
@app.get("/api/trend")
def trend():
    g = request.args.get("granularity", "day")
    fmt = {"day": "%Y-%m-%d", "week": "%x-W%v", "month": "%Y-%m"}.get(g)
    if not fmt:
        return err("granularity 仅支持 day|week|month")
    def calc():
        rows = query(
            f"SELECT DATE_FORMAT(dt_hour, '{fmt}') label, SUM(rentals) rentals, "
            "SUM(returns) returns, SUM(rentals - returns) net_flow "
            "FROM station_hour GROUP BY label ORDER BY label")
        return [{"label": r["label"], "rentals": int(r["rentals"]),
                 "returns": int(r["returns"]), "net_flow": int(r["net_flow"])}
                for r in rows]
    # 9.1M 行聚合在低速虚拟磁盘上要 1~2 分钟，结果静态，按粒度缓存 24h
    return ok(cached(f"trend:{g}", 24 * 3600, calc))


# ---------- 5. 需求预测曲线 ----------
def _predict_station(station_id, model):
    """真实表有数据则读长表 pivot；否则用站点真实量级做确定性 mock。"""
    rows = query(
        "SELECT dt_hour, target, pred_value, actual_value FROM predict_result "
        "WHERE station_id = %s AND model = %s ORDER BY dt_hour", (station_id, model))
    if rows:
        wide = {}
        for r in rows:
            k = r["dt_hour"]
            d = wide.setdefault(k, {"dt_hour": iso(k)})
            p = int(r["pred_value"]) if r["pred_value"] is not None else None
            a = int(r["actual_value"]) if r["actual_value"] is not None else None
            if r["target"] == "rentals":
                d["pred_rentals"], d["actual_rentals"] = p, a
            else:
                d["pred_returns"], d["actual_returns"] = p, a
        return sorted(wide.values(), key=lambda x: x["dt_hour"]), False
    st = query("SELECT AVG(rentals) r, AVG(returns) t FROM station_hour "
               "WHERE station_id = %s", (station_id,))
    lv_r = max(1, int(float(st[0]["r"] or 50) * 24 * 0.35))
    lv_t = max(1, int(float(st[0]["t"] or 50) * 24 * 0.35))
    return mocks.predict_rows(station_id, model, lv_r, lv_t), True


@app.get("/api/predict")
def predict():
    sid = request.args.get("station_id")
    if not sid:
        return err("station_id 必填")
    model = request.args.get("model", "lr")
    if model not in ("lr", "rf", "gbt"):
        return err("model 仅支持 lr|rf|gbt")
    preds, mocked = _predict_station(sid, model)
    return ok({"station_id": sid, "model": model, "predictions": preds,
               "source": "mock" if mocked else "db"})


# ---------- 6. 模型评估对比 ----------
@app.get("/api/model/eval")
def model_eval():
    rows = query("SELECT model, target, rmse, mae, r2, train_seconds FROM model_eval")
    if rows:
        return ok([{**r, "rmse": float(r["rmse"]), "mae": float(r["mae"]),
                    "r2": float(r["r2"]),
                    "train_seconds": float(r["train_seconds"]) if r["train_seconds"] is not None else None}
                   for r in rows])
    return ok([*mocks.MODEL_EVAL_MOCK])


# ---------- 7. 聚类结果 ----------
def _mock_geo(pts):
    """cluster_result 为空时的地理簇 mock：坐标 k-means（确定性初始化）。"""
    k = 6
    xs = [float(p["lng"]) for p in pts]
    ys = [float(p["lat"]) for p in pts]
    cx, cy = sorted(xs), sorted(ys)
    cents = [(cx[int((i + 0.5) * len(cx) / k)], cy[int((i + 0.5) * len(cy) / k)])
             for i in range(k)]
    labels = [f"地理簇_{i}" for i in range(k)]
    asg = [0] * len(pts)
    for _ in range(15):
        asg = [min(range(k), key=lambda i: (x - cents[i][0]) ** 2
                   + (y - cents[i][1]) ** 2) for x, y in zip(xs, ys)]
        new = []
        for i in range(k):
            sel = [(x, y) for x, y, a in zip(xs, ys, asg) if a == i]
            new.append((sum(p[0] for p in sel) / len(sel),
                        sum(p[1] for p in sel) / len(sel)) if sel else cents[i])
        if new == cents:
            break
        cents = new
    return [{"station_id": p["station_id"], "cluster_id": a, "label": labels[a],
             "lat": p["lat"], "lng": p["lng"], "total_trips": p["total_trips"]}
            for p, a in zip(pts, asg)]


def _cluster_pack(rows, method):
    """rows: [{station_id, cluster_id, label, lat, lng, total_trips}]
    → clusters 汇总 + 站点 display_name（§展示名约定：簇标签-簇内热度序号 2 位，
    community_id=-1 → 孤立站点不编号，标签为空 → 未聚类-XX）"""
    by = {}
    for r in rows:
        by.setdefault(r["cluster_id"], []).append(r)
    disp, clusters = {}, []
    for cid in sorted(by):
        lst = sorted(by[cid],
                     key=lambda r: (-(int(r["total_trips"] or 0)), r["station_id"]))
        label = clean(lst[0]["label"]) or "未聚类"
        for i, r in enumerate(lst, 1):
            disp[r["station_id"]] = "孤立站点" if cid == -1 else f"{label}-{i:02d}"
        n = len(lst)
        clusters.append({
            "cluster_id": cid, "label": label,
            "center_lat": round(sum(float(r["lat"]) for r in lst) / n, 4),
            "center_lng": round(sum(float(r["lng"]) for r in lst) / n, 4),
            "station_count": n})
    # W6 F3：AI/模板簇画像（cluster_ai_label 为空时三字段为 null，前端隐藏徽章）
    try:
        ai_map = {r["cluster_id"]: r for r in query(
            "SELECT cluster_id, label, description, tags FROM cluster_ai_label WHERE method = %s",
            (method,))}
    except Exception:
        ai_map = {}
    for c in clusters:
        ai = ai_map.get(c["cluster_id"])
        c["ai_label"] = ai["label"] if ai else None
        c["ai_description"] = ai["description"] if ai else None
        c["ai_tags"] = [t for t in (ai["tags"] or "").split(",") if t] if ai else None
    return disp, clusters


@app.get("/api/cluster")
def cluster():
    method = request.args.get("method", "geo")

    if method == "flow":
        def load_flow():
            rows = [{**r, "label": r.pop("community_label")} for r in query(
                "SELECT sc.station_id, sc.community_id cluster_id, sc.community_label, "
                "si.lat, si.lng, si.total_trips "
                "FROM station_community sc JOIN station_info si USING(station_id)")]
            disp, clusters = _cluster_pack(rows, "flow")
            ev = query("SELECT * FROM community_eval WHERE method = 'flow'")
            e = ev[0] if ev else None
            return {
                "method": "flow",
                "k": len([c for c in clusters if c["cluster_id"] != -1]),
                "modularity": float(e["modularity"]) if e else None,
                "intra_flow_ratio": float(e["intra_flow_ratio"]) if e else None,
                "clusters": clusters,
                "station_clusters": [{"station_id": r["station_id"],
                                      "cluster_id": r["cluster_id"],
                                      "display_name": disp[r["station_id"]]}
                                     for r in rows],
                "source": "db",
            }
        return ok(cached("cluster_flow", 600, load_flow))

    # method=geo：读成员2 的 cluster_result；空则基于真实坐标做确定性 mock
    def load_geo():
        real = query(
            "SELECT cr.station_id, cr.cluster_id, cr.cluster_label AS label, "
            "si.lat, si.lng, si.total_trips FROM cluster_result cr "
            "JOIN station_info si USING(station_id)")
        mocked = not real
        rows = real or _mock_geo(query(
            "SELECT station_id, lat, lng, total_trips FROM station_info"))
        disp, clusters = _cluster_pack(rows, "geo")
        ev = query("SELECT * FROM community_eval WHERE method = 'geo'")
        e = ev[0] if ev else None
        return {
            "method": "geo", "k": len(clusters),
            "modularity": float(e["modularity"]) if e and e["modularity"] is not None else None,
            "intra_flow_ratio": (float(e["intra_flow_ratio"])
                                 if e and e["intra_flow_ratio"] is not None else None),
            "clusters": clusters,
            "station_clusters": [{"station_id": r["station_id"],
                                  "cluster_id": r["cluster_id"],
                                  "display_name": disp[r["station_id"]]}
                                 for r in rows],
            "source": "mock" if mocked else "db",
        }
    return ok(cached("cluster_geo", 600, load_geo))


@app.get("/api/cluster/hourly")
def cluster_hourly():
    """簇画像雷达图数据（补充接口，契约外只供前端）：
    每簇 24 小时的日均租还总量。8.6M 行聚合，结果长期缓存。"""
    method = request.args.get("method", "geo")

    def calc():
        if method == "flow":
            sql = ("SELECT sc.community_id cid, HOUR(sh.dt_hour) h, "
                   "SUM(sh.rentals + sh.returns) s FROM station_hour sh "
                   "JOIN station_community sc USING(station_id) "
                   "GROUP BY cid, h")
            return _hourly_pack(query(sql), "flow")
        real = query("SELECT COUNT(*) c FROM cluster_result")[0]["c"]
        if real:
            sql = ("SELECT cr.cluster_id cid, HOUR(sh.dt_hour) h, "
                   "SUM(sh.rentals + sh.returns) s FROM station_hour sh "
                   "JOIN cluster_result cr USING(station_id) "
                   "GROUP BY cid, h")
            return _hourly_pack(query(sql), "geo")
        # geo mock 分簇与 /api/cluster 同源（同一确定性 k-means）
        assign = {r["station_id"]: r["cluster_id"] for r in
                  _mock_geo(query("SELECT station_id, lat, lng, total_trips "
                                  "FROM station_info"))}
        agg = {}
        for r in query("SELECT station_id, HOUR(dt_hour) h, "
                       "SUM(rentals + returns) s FROM station_hour "
                       "GROUP BY station_id, h"):
            cid = assign.get(r["station_id"])
            if cid is not None:
                agg.setdefault(cid, [0] * 24)[int(r["h"])] += int(r["s"])
        days = 83
        return {"method": "geo", "hours": list(range(24)),
                "profiles": {str(k): [round(v / days) for v in vs]
                             for k, vs in agg.items()},
                "source": "mock"}
    return ok(cached(f"hourly:{method}", 24 * 3600, calc))


def _hourly_pack(rows, method):
    prof = {}
    for r in rows:
        prof.setdefault(r["cid"], [0] * 24)[int(r["h"])] = int(r["s"])
    days = 83
    return {"method": method, "hours": list(range(24)),
            "profiles": {str(k): [round(v / days) for v in vs]
                         for k, vs in prof.items()},
            "source": "db"}


# ---------- 8. 调度清单 ----------
GAP_THRESHOLD = 5  # 与 ml/rebalance_optimal.py --threshold 默认值一致

def _gap_list(deficit, surplus, cov_in, cov_out):
    """站点级缺口清单（api_contract §8 gap_list）：
    缺口站在前按 gap 降序编 A001 起，富余站在后按 |gap| 降序编 B001 起。"""
    out = []
    for i, (sid, g) in enumerate(sorted(deficit, key=lambda x: (-x[1], x[0])), 1):
        out.append({"station_id": sid, "gap": int(g), "role": "shortage",
                    "role_label": f"缺口站 A{i:03d}",
                    "covered": int(cov_in.get(sid, 0))})
    for i, (sid, e) in enumerate(sorted(surplus, key=lambda x: (-x[1], x[0])), 1):
        out.append({"station_id": sid, "gap": -int(e), "role": "surplus",
                    "role_label": f"富余站 B{i:03d}",
                    "covered": int(cov_out.get(sid, 0))})
    return out


@app.get("/api/rebalance")
def rebalance():
    date = request.args.get("date", config.LAST_FULL_DAY)
    plan_type = request.args.get("plan_type", "optimal")
    model = request.args.get("model", "lr")
    if plan_type not in ("greedy", "optimal"):
        return err("plan_type 仅支持 greedy|optimal")
    if model not in ("lr", "rf", "gbt"):
        return err("model 仅支持 lr|rf|gbt")

    rows = query(
        "SELECT from_station, to_station, bike_num, gap, distance_km "
        "FROM rebalance_plan WHERE plan_date = %s AND plan_type = %s "
        "ORDER BY bike_num DESC", (date, plan_type))
    if rows:
        evals = query("SELECT * FROM rebalance_eval WHERE plan_date = %s", (date,))
        cur = next((e for e in evals if e["plan_type"] == plan_type), None)
        # 回测指标（ml/rebalance_backtest.py 产出；表未建时为空，前端不渲染该区）
        backtest = query(
            "SELECT plan_type, plan_bikes, actual_gap_total, precision_rate, "
            "recall_rate, direction_hit_rate, bikes_to_surplus "
            "FROM rebalance_backtest WHERE plan_date = %s", (date,)
        ) if table_exists("rebalance_backtest") else []
        comparison = [{
            "plan_type": e["plan_type"], "total_orders": e["total_orders"],
            "total_bikes": e["total_bikes"],
            "total_distance_km": float(e["total_distance_km"]),
            "gap_coverage": float(e["coverage_rate"]),
        } for e in evals]
        cov_in = {r["s"]: int(r["c"]) for r in query(
            "SELECT to_station s, SUM(bike_num) c FROM rebalance_plan "
            "WHERE plan_date = %s AND plan_type = %s GROUP BY to_station",
            (date, plan_type))}
        cov_out = {r["s"]: int(r["c"]) for r in query(
            "SELECT from_station s, SUM(bike_num) c FROM rebalance_plan "
            "WHERE plan_date = %s AND plan_type = %s GROUP BY from_station",
            (date, plan_type))}
        # gap 优先按契约从 predict_result 聚合（与调度脚本同口径）
        gaps = query(
            "SELECT station_id, SUM(CASE WHEN target = 'rentals' THEN pred_value "
            "ELSE -pred_value END) g FROM predict_result "
            "WHERE model = %s AND DATE(dt_hour) = %s GROUP BY station_id",
            (model, date))
        if gaps:
            deficit = [(r["station_id"], int(r["g"])) for r in gaps
                       if int(r["g"]) > GAP_THRESHOLD]
            surplus = [(r["station_id"], -int(r["g"])) for r in gaps
                       if int(r["g"]) < -GAP_THRESHOLD]
        else:
            # predict_result 无该日期/模型：退化为从调运单反推
            gap_of = {}
            for r in rows:
                if r["gap"] is not None:
                    gap_of[r["to_station"]] = int(r["gap"])
            deficit = [(s, g) for s, g in gap_of.items() if g > 0]
            surplus = [(s, cov_out.get(s, 0)) for s in cov_out]
        # 自检：gap_total 与 rebalance_eval 不一致时以表为准（已取 cur），仅告警
        if cur and cur["gap_total"] is not None and deficit:
            ours = sum(g for _, g in deficit)
            if ours != int(cur["gap_total"]):
                app.logger.warning(
                    "gap_list Σgap=%d 与 rebalance_eval.gap_total=%d 不一致（date=%s model=%s）",
                    ours, int(cur["gap_total"]), date, model)
        return ok({
            "plan_date": date, "plan_type": plan_type, "model": model,
            "total_orders": cur["total_orders"] if cur else len(rows),
            "total_bikes": cur["total_bikes"] if cur else sum(r["bike_num"] for r in rows),
            "total_distance_km": float(cur["total_distance_km"]) if cur else None,
            "gap_total": cur["gap_total"] if cur else None,
            "gap_covered": cur["gap_covered"] if cur else None,
            "gap_coverage": float(cur["coverage_rate"]) if cur else None,
            "rebalance_list": [{**r, "distance_km": float(r["distance_km"] or 0)}
                               for r in rows],
            "gap_list": _gap_list(deficit, surplus, cov_in, cov_out),
            "comparison": comparison, "backtest": backtest, "source": "db",
        })

    # mock：两套方案共用同一缺口/富余池
    both = cached(f"rebalance_mock:{date}", 600, lambda: mocks.rebalance_plan([
        (r["station_id"], float(r["lat"]), float(r["lng"]), int(r["total_trips"] or 0))
        for r in query("SELECT station_id, lat, lng, total_trips FROM station_info "
                       "ORDER BY total_trips DESC LIMIT 500")]))
    stat, orders = both[plan_type]
    comparison = [{"plan_type": t, **both[t][0]} for t in ("greedy", "optimal")]
    cov_in, cov_out = {}, {}
    for f, t, mv, _g, _d in orders:
        cov_out[f] = cov_out.get(f, 0) + mv
        cov_in[t] = cov_in.get(t, 0) + mv
    gap_list = _gap_list([(s[0], g) for s, g in both["deficit"]],
                         [(s[0], e) for s, e in both["surplus"]], cov_in, cov_out)
    return ok({
        "plan_date": date, "plan_type": plan_type, **stat,
        "rebalance_list": [{"from_station": o[0], "to_station": o[1],
                            "bike_num": o[2], "gap": o[3], "distance_km": o[4]}
                           for o in orders],
        "gap_list": gap_list,
        "comparison": comparison, "source": "mock",
    })


# ---------- 9. 单站详情 ----------
@app.get("/api/station/detail")
def station_detail():
    sid = request.args.get("station_id")
    if not sid:
        return err("station_id 必填")
    st = query("SELECT station_id, lat, lng, cluster_id, cluster_label, capacity "
               "FROM station_info WHERE station_id = %s", (sid,))
    if not st:
        return err(f"站点不存在: {sid}", 404)
    st = st[0]
    disp = next((s["display_name"] for s in _stations_rows()
                 if s["station_id"] == sid), None)
    hist = query(
        "SELECT DATE(dt_hour) d, SUM(rentals) rentals, SUM(returns) returns "
        "FROM station_hour WHERE station_id = %s GROUP BY d ORDER BY d DESC LIMIT 10",
        (sid,))
    preds, mocked = _predict_station(sid, "lr")
    curve = [{"dt_hour": p["dt_hour"], "pred_rentals": p["pred_rentals"],
              "pred_returns": p["pred_returns"]} for p in preds]
    # load 为估算值：基准库存取日均流量的一半，近 48h 按 net_flow 累计调整
    load = cached(f"load:{sid}", 300, lambda: _estimate_load(sid))
    return ok({
        "station": {**st, "display_name": disp, "cluster_label": clean(st["cluster_label"]),
                    "lat": float(st["lat"]), "lng": float(st["lng"])},
        "history_trend": [{"dt": iso(h["d"]), "rentals": int(h["rentals"]),
                           "returns": int(h["returns"])} for h in hist][::-1],
        "predict_curve": curve,
        "load": load,
        "predict_source": "mock" if mocked else "db",
    })


def _estimate_load(sid):
    """load 为估算值（原始数据无真实库存）：
    基准库存 = 站点日均租还量的一半，近 48h 按 net_flow（正=净流出）累计扣减，
    并限制在 [0, 3x基准] 区间，避免长窗口累计失真。"""
    agg = query("SELECT SUM(rentals + returns) tot, "
                "COUNT(DISTINCT DATE(dt_hour)) days FROM station_hour "
                "WHERE station_id = %s", (sid,))[0]
    daily = float(agg["tot"] or 0) / max(1, int(agg["days"] or 1))
    base = max(30, int(round(daily / 2)))
    net48 = query(
        "SELECT SUM(rentals - returns) n FROM station_hour "
        "WHERE station_id = %s AND dt_hour > "
        "(SELECT MAX(dt_hour) FROM station_hour) - INTERVAL 48 HOUR", (sid,))
    stock = max(0, min(base - int(net48[0]["n"] or 0), base * 3))
    return {"current_stock": stock,
            "safe_min": int(base * 0.4), "safe_max": int(base * 1.6)}


# ---------- 10. Top OD 流向 ----------
@app.get("/api/od/top")
def od_top():
    limit = min(request.args.get("limit", 10, type=int) or 10, 500)
    rows = query("SELECT from_station, to_station, trip_count, distance_km "
                 "FROM od_flow ORDER BY trip_count DESC LIMIT %s", (limit,))
    return ok([{**r, "trip_count": int(r["trip_count"]),
                "distance_km": float(r["distance_km"] or 0)} for r in rows])


# ---------- 11. 数据质量报告 ----------
@app.get("/api/data/quality")
def data_quality():
    """clean_stat 实测：total_input=129,003,055（含 82 表头）、final_kept
    的 remain_count=126,648,608；rules 返回契约中的 8 条清洗规则。"""
    def calc():
        rows = {r["rule_name"]: r for r in query(
            "SELECT rule_name, hit_count, remain_count FROM clean_stat")}
        raw_total = rows["total_input"]["hit_count"] if "total_input" in rows else config.RAW_TOTAL
        clean_total = (rows["final_kept"]["remain_count"]
                       if "final_kept" in rows and rows["final_kept"]["remain_count"]
                       else config.TOTAL_TRIPS)
        rule_names = [r["rule_name"] for r in sorted(
            (v for k, v in rows.items() if k not in ("total_input", "final_kept")),
            key=lambda x: x["rule_name"])]
        return {
            "raw_total": int(raw_total),
            "clean_total": int(clean_total),
            "keep_rate": round(clean_total / (raw_total - 82), 4),
            "rules": [{"rule": n, "hit_count": int(rows[n]["hit_count"])}
                      for n in rule_names],
        }
    return ok(cached("quality", 24 * 3600, calc))


# ---------- 13. 站点即时诊断（W6 增强 F4，契约 §13，成员3 整项）----------
# 口径与 ml/rebalance_optimal.py 逐字一致：gap = Σ预测租出 − Σ预测还入、
# 阈值 5、调运半径 3 km、haversine 同款公式（阈值常量沿用 §8 的 GAP_THRESHOLD）。
DIAG_MAX_KM = 3.0


def _haversine_km(a, b):
    (la1, lo1), (la2, lo2) = a, b
    dlat, dlon = math.radians(la2 - la1), math.radians(lo2 - lo1)
    x = (math.sin(dlat / 2) ** 2
         + math.cos(math.radians(la1)) * math.cos(math.radians(la2)) * math.sin(dlon / 2) ** 2)
    return 6371.0 * 2 * math.asin(math.sqrt(x))


@app.get("/api/station/diagnose")
def station_diagnose():
    sid = request.args.get("station_id", "")
    date = request.args.get("date", config.LAST_FULL_DAY)
    model = request.args.get("model", "lr")
    if not sid:
        return err("station_id 必填")
    if model not in ("lr", "rf", "gbt"):
        return err("model 仅支持 lr|rf|gbt")

    # 1) 该站当日 24h 预测曲线（PK 前缀命中，毫秒级）
    rows = query(
        "SELECT dt_hour, target, pred_value FROM predict_result "
        "WHERE station_id = %s AND model = %s AND dt_hour >= %s AND dt_hour < %s + INTERVAL 1 DAY "
        "ORDER BY dt_hour", (sid, model, date, date))
    if not rows:
        return err("该日期无预测")
    curve = {}
    for r in rows:
        c = curve.setdefault(iso(r["dt_hour"]), {"dt_hour": iso(r["dt_hour"])})
        v = int(r["pred_value"]) if r["pred_value"] is not None else 0
        if r["target"] == "rentals":
            c["pred_rentals"] = v
        else:
            c["pred_returns"] = v
    curve = [curve[k] for k in sorted(curve)]
    gap = sum(c["pred_rentals"] - c["pred_returns"] for c in curve)
    role = "shortage" if gap > GAP_THRESHOLD else ("surplus" if gap < -GAP_THRESHOLD else "balanced")

    # 2) 是否已被当日调度方案覆盖（plan 表无 model 列，按日期 + 站点角色判断）
    covered = bool(query(
        "SELECT 1 FROM rebalance_plan WHERE plan_date = %s "
        "AND (to_station = %s OR from_station = %s) LIMIT 1", (date, sid, sid)))

    # 3) 缺车时：3km 内当日富余站 Top3（当日全站 gap 聚合结果缓存 24h）
    donors = []
    if role == "shortage":
        def calc_gap_map():
            rows = query(
                "SELECT station_id, SUM(CASE WHEN target = 'rentals' THEN pred_value "
                "ELSE -pred_value END) g FROM predict_result "
                "WHERE model = %s AND dt_hour >= %s AND dt_hour < %s + INTERVAL 1 DAY "
                "GROUP BY station_id", (model, date, date))
            return {r["station_id"]: int(r["g"]) for r in rows}
        gap_map = cached(f"diag_gap:{model}:{date}", 24 * 3600, calc_gap_map)
        surplus = {s: -g for s, g in gap_map.items() if g < -GAP_THRESHOLD}
        station_rows = _stations_rows()
        coords = {s["station_id"]: (float(s["lat"]), float(s["lng"])) for s in station_rows}
        name_of = {s["station_id"]: s["display_name"] for s in station_rows}
        mine = coords.get(sid)
        if mine:
            near = []
            for s, sp in surplus.items():
                if s == sid or s not in coords:
                    continue
                d = _haversine_km(mine, coords[s])
                if d <= DIAG_MAX_KM:
                    near.append((round(d, 2), s, int(sp)))
            donors = [{"station_id": s, "display_name": name_of.get(s, s),
                       "distance_km": d, "surplus": sp}
                      for d, s, sp in sorted(near)[:3]]

    disp = next((s["display_name"] for s in _stations_rows() if s["station_id"] == sid), sid)
    return ok({
        "station_id": sid, "display_name": disp, "model": model, "date": date,
        "curve": curve,
        "gap_total": gap, "role": role, "covered": covered,
        "donors": donors,
    })


@app.get("/api/health")
def health():
    up = query("SELECT 1")
    return ok({"db": bool(up), "time": dt.datetime.now().isoformat()})


@app.get("/api/sources")
def sources():
    """数据来源实时状态（不缓存）：前端顶栏与页面徽标据此标注 mock/真实，
    也方便联调时直接 curl 检查哪些接口还在用 mock。"""
    def count(table):
        # COUNT(*) 对 5M 行表要十几秒，而前端会轮询本接口；缓存 10 分钟足够
        def one():
            try:
                return int(query(f"SELECT COUNT(*) n FROM {table}")[0]["n"])
            except Exception:
                return 0
        return cached(f"src_count:{table}", 600, one)
    n_pred, n_eval = count("predict_result"), count("model_eval")
    n_geo, n_flow = count("cluster_result"), count("station_community")
    n_plan, n_rbeval = count("rebalance_plan"), count("rebalance_eval")
    pages = [
        {"route": "/", "name": "运营总览大屏", "status": "db",
         "tables": {"station_hour": "成员1", "station_info": "成员1"}},
        {"route": "/heatmap", "name": "需求热力图", "status": "db",
         "tables": {"station_hour": "成员1"}},
        {"route": "/predict", "name": "需求预测分析",
         "status": "db" if n_pred else "mock",
         "tables": {"predict_result(长表)": f"{n_pred} 行 · 成员2"}},
        {"route": "/rebalance", "name": "调度推荐",
         "status": "db" if (n_plan and n_rbeval) else "mock",
         "tables": {"rebalance_plan": f"{n_plan} 行 · 成员1(依赖成员2预测)",
                    "rebalance_eval": f"{n_rbeval} 行 · 成员1"}},
        {"route": "/station", "name": "站点详情",
         "status": "db" if n_pred else "mock",
         "tables": {"station_info": "成员1", "station_hour": "成员1",
                    "predict_result(预测曲线)": f"{n_pred} 行 · 成员2"}},
        {"route": "/od", "name": "OD 流向分析", "status": "db",
         "tables": {"od_flow": "成员1"}},
        {"route": "/quality", "name": "数据质量报告", "status": "db",
         "tables": {"clean_stat": "成员1"}},
        {"route": "/cluster", "name": "聚类分析",
         "status": "db" if (n_geo and n_flow) else "mock",
         "tables": {"station_community(flow)": f"{n_flow} 行 · 成员1",
                    "cluster_result(geo)": f"{n_geo} 行 · 成员2"}},
        {"route": "/model", "name": "模型评估",
         "status": "db" if n_eval else "mock",
         "tables": {"model_eval": f"{n_eval} 行 · 成员2"}},
        {"route": "/search", "name": "数据检索",
         "status": "db" if _es_ping() else "mock",
         "tables": {"bikesched_station_hour(ES)": "成员1"}},
    ]
    return ok({
        "pages": pages,
        "mock_pages": [p["route"] for p in pages if p["status"] == "mock"],
        "mock_count": sum(1 for p in pages if p["status"] == "mock"),
        "enhancements": {
            "similar": {"status": "db" if count('station_similar') else "unavailable", "rows":count('station_similar')},
            "embedding": {"status":"db" if count('station_embedding_2d') else "unavailable", "rows":count('station_embedding_2d')},
            "model_analysis": {"status":"db" if count('model_importance') and count('model_error') else "unavailable"}
        },
        "row_counts": {"predict_result": n_pred, "model_eval": n_eval,
                       "cluster_result": n_geo, "station_community": n_flow,
                       "rebalance_plan": n_plan, "rebalance_eval": n_rbeval},
    })


# ---------- 12. 数据检索（W6 增强 F2，Elasticsearch，成员1）----------
# 契约 docs/api_contract.md §12：本接口不做 mock 兜底，ES 不可用 → code=1 + HTTP 503。
# ES 走 SSH 隧道 9200（etl/es/ 下有部署、同步脚本与 es_deploy.md）。

_SEARCH_INDEX = {"hour": "bikesched_station_hour", "od": "bikesched_od",
                  "od_hour": "bikesched_od_hour"}
_es_client = None


def _manual_hl(text, word):
    """聚合桶没有 ES highlight，命中文本手工包 <em>（大小写不敏感）。"""
    import re
    if not text or not word:
        return text
    return re.sub(re.escape(word), lambda m: f"<em>{m.group(0)}</em>",
                  str(text), flags=re.IGNORECASE)


def _es():
    """懒加载 ES 客户端：缺依赖/连不上都不影响其余接口。"""
    global _es_client
    if _es_client is None:
        import os
        from elasticsearch import Elasticsearch
        _es_client = Elasticsearch(
            os.getenv("BIKESCHED_ES_URL", "http://127.0.0.1:9200"),
            request_timeout=int(os.getenv("BIKESCHED_ES_TIMEOUT", "5")))
    return _es_client


def _es_ping():
    def ping():
        try:
            return bool(_es().info())
        except Exception:
            return False
    return cached("es_ping", 60, ping)


@app.get("/api/search")
def search():
    import os

    from search_dict import parse_query

    q = (request.args.get("q") or "").strip()
    if not q:
        return err("缺少关键词 q")
    typ = request.args.get("type", "hour")
    if typ not in _SEARCH_INDEX:
        return err("type 仅支持 hour | od")
    try:
        page = max(1, int(request.args.get("page", "1")))
        size = min(100, max(1, int(request.args.get("size", "20"))))
    except ValueError:
        return err("page/size 必须是整数")

    pq = parse_query(q)
    text_fields = (["display_name^3", "station_id^2"] if typ == "hour"
                   else ["from_name^3", "to_name^3",
                         "from_station^2", "to_station^2"])
    must = ({"query_string": {"query": pq["text"], "fields": text_fields,
                              "default_operator": "AND"}}
            if pq["text"] else {"match_all": {}})
    filters = []
    if pq["hours"]:
        filters.append({"terms": {"hour": pq["hours"]}})
    if pq["is_weekend"] is not None:
        filters.append({"term": {"is_weekend": pq["is_weekend"]}})
    if pq["date"]:
        filters.append({"range": {"dt_hour": {"gte": f'{pq["date"]}T00:00:00',
                                              "lte": f'{pq["date"]}T23:59:59'}}})
    hl_fields = (["display_name", "station_id"] if typ == "hour"
                 else ["from_name", "to_name", "from_station", "to_station"])

    # OD + 时间词 → 在 bikesched_od_hour（Top500 站对×小时）上按时段聚合：
    # hits 为站对级行，trip_count = 所选时段内的行程合计，total = 匹配站对数
    od_time = typ == "od" and (pq["hours"] or pq["is_weekend"] is not None
                               or pq["date"])
    if od_time:
        agg_size = min(page * size, 500)  # 站对全集只有 500
        try:
            resp = _es().search(
                index=_SEARCH_INDEX["od_hour"], size=0,
                query={"bool": {"must": must, "filter": filters}},
                aggs={
                    "total_pairs": {"cardinality": {"field": "pair_key"}},
                    "pairs": {
                        "terms": {"field": "pair_key", "size": agg_size,
                                  "order": {"in_window": "desc"}},
                        "aggs": {
                            "in_window": {"sum": {"field": "trip_count"}},
                            "distance": {"avg": {"field": "distance_km"}},
                            "docs": {"top_hits": {"size": 1, "_source": [
                                "from_station", "to_station",
                                "from_name", "to_name"]}},
                        },
                    },
                })
        except Exception as e:  # noqa: BLE001
            if getattr(e, "status_code", None) == 400:
                return err("关键词包含不支持的字符，请换一个试试")
            app.logger.exception("ES search failed")
            return jsonify({"code": 1, "msg": "ES 不可用", "data": None}), 503
        word = pq["text"]
        hits = []
        for b in resp["aggregations"]["pairs"]["buckets"][
                (page - 1) * size: page * size]:
            docs = b["docs"]["hits"]["hits"]
            src = docs[0]["_source"] if docs else {}
            from_id = src.get("from_station") or b["key"].split("|")[0]
            to_id = src.get("to_station") or b["key"].split("|")[-1]
            from_nm = src.get("from_name") or from_id
            to_nm = src.get("to_name") or to_id
            dist = b["distance"]["value"]
            hits.append({
                "type": "od", "from_station": from_id, "to_station": to_id,
                "from_name": _manual_hl(from_nm, word),
                "to_name": _manual_hl(to_nm, word),
                "trip_count": int(b["in_window"]["value"]),
                "distance_km": round(dist, 2) if dist is not None else None,
                "highlight": {"from_name": [_manual_hl(from_nm, word)],
                              "to_name": [_manual_hl(to_nm, word)]}
                if word else {},
            })
        return ok({"total": resp["aggregations"]["total_pairs"]["value"],
                   "took_ms": int(resp.get("took", 0)), "hits": hits})

    try:
        resp = _es().search(
            index=_SEARCH_INDEX[typ], from_=(page - 1) * size, size=size,
            query={"bool": {"must": must, "filter": filters}},
            track_total_hits=True,
            highlight={"pre_tags": ["<em>"], "post_tags": ["</em>"],
                       "fields": {f: {} for f in hl_fields}})
    except Exception as e:  # noqa: BLE001
        if getattr(e, "status_code", None) == 400:
            return err("关键词包含不支持的字符，请换一个试试")
        app.logger.exception("ES search failed")
        return jsonify({"code": 1, "msg": "ES 不可用", "data": None}), 503

    hits = []
    for h in resp["hits"]["hits"]:
        src, hl = h["_source"], h.get("highlight", {})
        if typ == "hour":
            hits.append({
                "type": "hour", "station_id": src.get("station_id"),
                "display_name": src.get("display_name"),
                "dt_hour": src.get("dt_hour"), "rentals": src.get("rentals"),
                "returns": src.get("returns"), "net_flow": src.get("net_flow"),
                "highlight": hl})
        else:
            hits.append({
                "type": "od", "from_station": src.get("from_station"),
                "to_station": src.get("to_station"),
                "from_name": src.get("from_name"), "to_name": src.get("to_name"),
                "trip_count": src.get("trip_count"),
                "distance_km": src.get("distance_km"), "highlight": hl})
    return ok({"total": resp["hits"]["total"]["value"],
               "took_ms": int(resp.get("took", 0)), "hits": hits})


from member2 import register_member2
register_member2(app, _stations_rows)

if __name__ == "__main__":
    import os
    import threading

    def _warmup():
        # overview 首查 ~27s（8.6M 行聚合），启动即预热进缓存
        try:
            with app.test_request_context("/api/overview"):
                overview()
            with app.test_request_context("/api/cluster?method=flow"):
                cluster()
            with app.test_request_context("/api/heatmap?hour=8"):
                heatmap()
        except Exception:
            app.logger.exception("warmup failed")

    threading.Thread(target=_warmup, daemon=True).start()
    # 避开被 WSL 端口转发占用的 5000（HTTP-alt），默认 8899
    app.run(host="127.0.0.1", port=int(os.getenv("PORT", "8899")), debug=False)
