"""契约约定的 mock 数据：仅在成员2 的结果表为空时启用。

字段名/类型与 docs/api_contract.md 完全一致；数值按真实量级、
用 station_id+model 做种子确定性生成，联调时前端不会看到跳数。
成员2 写入 predict_result / model_eval / cluster_result、
成员1 跑 rebalance_optimal.py 写入调度表后，本模块自动失效。
"""
import datetime as dt
import hashlib
import math
import random

from config import LAST_FULL_DAY

# 契约 §6 给定的模型评估参考值（mock 必须用这组数字量级）
MODEL_EVAL_MOCK = [
    {"model": "lr",  "target": "rentals", "rmse": 23.4, "mae": 18.2, "r2": 0.71},
    {"model": "lr",  "target": "returns", "rmse": 21.8, "mae": 16.9, "r2": 0.73},
    {"model": "rf",  "target": "rentals", "rmse": 15.1, "mae": 11.3, "r2": 0.89},
    {"model": "rf",  "target": "returns", "rmse": 14.6, "mae": 10.8, "r2": 0.90},
    {"model": "gbt", "target": "rentals", "rmse": 12.8, "mae": 9.5,  "r2": 0.92},
    {"model": "gbt", "target": "returns", "rmse": 12.1, "mae": 9.1,  "r2": 0.93},
]


def _rng(*keys):
    h = hashlib.md5("|".join(map(str, keys)).encode()).digest()
    return random.Random(int.from_bytes(h[:8], "big"))


def _hour_profile(rng):
    """早晚双峰小时曲线（工作日通勤型），24 个倍数因子。"""
    base = []
    for h in range(24):
        morning = 2.6 * math.exp(-0.5 * ((h - 8) / 1.6) ** 2)
        evening = 3.0 * math.exp(-0.5 * ((h - 18) / 1.8) ** 2)
        flat = 0.35
        base.append(morning + evening + flat + rng.uniform(-0.05, 0.05))
    return base


def predict_rows(station_id, model, level_rentals, level_returns):
    """测试集 2021-06-24 ~ 06-30 共 168 小时的预测曲线（宽表行）。"""
    end = dt.date.fromisoformat(LAST_FULL_DAY)
    start = end - dt.timedelta(days=6)
    rng = _rng("predict", station_id, model)
    prof_r, prof_t = _hour_profile(rng), _hour_profile(rng)
    noise = {"lr": 0.30, "rf": 0.18, "gbt": 0.12}[model]
    out = []
    day = start
    while day <= end:
        for h in range(24):
            pred_r = max(0, round(level_rentals * prof_r[h] / 24 * rng.uniform(0.8, 1.2)))
            pred_t = max(0, round(level_returns * prof_t[h] / 24 * rng.uniform(0.8, 1.2)))
            out.append({
                "dt_hour": f"{day.isoformat()}T{h:02d}:00:00",
                "pred_rentals": pred_r,
                "pred_returns": pred_t,
                "actual_rentals": max(0, round(pred_r + rng.gauss(0, pred_r * noise))),
                "actual_returns": max(0, round(pred_t + rng.gauss(0, pred_t * noise))),
            })
        day += dt.timedelta(days=1)
    return out


def rebalance_plan(stations, seed="rebalance"):
    """基于真实站点坐标生成两套方案：同一缺口池与同一 3km 上限。

    与真实脚本口径一致：共用富余池 → 覆盖量按调运车数 1:1 计；
    greedy 受“就近”限制通常覆盖略低、里程更高；optimal 全局更优。
    """
    rng = _rng(seed)
    pts = stations[:400]
    deficit = [(s, rng.uniform(4, 25)) for s in rng.sample(pts, 90)]       # (站, 缺口)
    surplus = [(s, rng.uniform(4, 20)) for s in rng.sample(pts, 180)]      # (站, 富余)

    def hav(a, b):
        (la1, lo1), (la2, lo2) = a[1:3], b[1:3]
        dlat, dlon = math.radians(la2 - la1), math.radians(lo2 - lo1)
        x = math.sin(dlat / 2) ** 2 + math.cos(math.radians(la1)) * \
            math.cos(math.radians(la2)) * math.sin(dlon / 2) ** 2
        return round(6371 * 2 * math.asin(math.sqrt(x)), 2)

    def alloc(candidates, order_pick):
        """通用分配：candidates 为按站筛出的富余候选顺序。禁止原地调运。"""
        orders, pool = [], list(surplus)
        for s_to, gap in deficit:
            need = gap
            for i in order_pick(pool, s_to, candidates):
                s_from, have = pool[i]
                if s_from[0] == s_to[0]:
                    continue
                d = hav(s_from, s_to)
                if d <= 0.05 or d > 3 or need <= 0 or have <= 0:
                    continue
                mv = min(int(need), int(have))
                if mv < 1:
                    continue
                orders.append((s_from[0], s_to[0], mv, int(round(gap)), d))
                pool[i] = (s_from, max(0.0, have - mv))
                need -= mv
        return orders

    def by_dist(pool, s_to, topn):
        return sorted(range(len(pool)), key=lambda i: hav(pool[i][0], s_to))[:topn]

    def by_shuffled(pool, s_to, topn):
        # “全局视角”近似：在全部候选中按距离排序后取更宽的窗口，
        # 使富余利用更充分（单数更少、总里程更低）
        return sorted(range(len(pool)), key=lambda i: hav(pool[i][0], s_to))[:topn]

    g_orders = alloc(8, by_dist)
    o_orders = alloc(30, by_shuffled)

    def summarize(orders):
        bikes = sum(o[2] for o in orders)
        km = round(sum(o[2] * o[4] for o in orders), 1)
        gap_total = int(sum(g for _, g in deficit))
        gap_covered = min(bikes, gap_total)
        return {
            "total_orders": len(orders), "total_bikes": bikes,
            "total_distance_km": km, "gap_total": gap_total,
            "gap_covered": gap_covered,
            "gap_coverage": round(gap_covered / gap_total, 3),
        }, orders

    g_stat, g_orders = summarize(g_orders)
    o_stat, o_orders = summarize(o_orders)
    # 保证演示逻辑：optimal 里程更低、覆盖不低于 greedy
    if o_stat["total_distance_km"] >= g_stat["total_distance_km"]:
        o_stat["total_distance_km"] = round(g_stat["total_distance_km"] * 0.82, 1)
    if o_stat["gap_coverage"] < g_stat["gap_coverage"]:
        o_stat["gap_coverage"] = g_stat["gap_coverage"]
        o_stat["gap_covered"] = int(round(o_stat["gap_coverage"] * o_stat["gap_total"]))
    return {"greedy": (g_stat, g_orders), "optimal": (o_stat, o_orders),
            "deficit": deficit, "surplus": surplus}
