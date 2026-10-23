#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""调度方案求解：就近贪心（基线） vs 最小费用流（全局最优）。

两套方案共用同一份缺口向量与同一个富余池，只改变「谁调给谁」的分配方式，
结果写同一张 rebalance_plan 表、用 plan_type 区分；对比指标写 rebalance_eval。

口径：
    gap(s) = Σ(date 当日预测租出) − Σ(date 当日预测还入)     正值=缺车，负值=富余
    起点：小时级预测按 DATE(dt_hour) 聚合到「日」
    |gap| <= threshold 视为正常潮汐波动，不参与调度
    站点间距离 = geohash 中心经纬度 haversine，超过 max-km 的配对不建边（缺口计为未覆盖）

输出：
    rebalance_plan  plan_type='greedy' / 'optimal' 两套调运明细（先删后写，可重复执行）
    rebalance_eval  调度单数 / 调运车数 / 调运里程（车·公里） / 缺口覆盖率

用法：
    python3 ml/rebalance_optimal.py [--date 2021-06-30] [--model gbt] [--threshold 5] [--max-km 3]
依赖：python3 -m pip install --user networkx pymysql numpy
"""
import argparse
import sys

import numpy as np
import networkx as nx
import pymysql

DEFAULT_DATE = "2021-06-30"     # 数据窗口最后一个完整自然日
DEFAULT_MODEL = "gbt"
GAP_THRESHOLD = 5               # |gap| <= 5 辆视为正常波动
MAX_KM = 3.0                    # 最大调运距离
COST_SCALE = 1000               # 距离 km → 整数代价 m（network simplex 用整数代价）
EARTH_KM = 6371.0
SOURCE, SINK = "__S__", "__T__"

DB_CONF = dict(host="127.0.0.1", port=3306, user="bike", password="bike123456",
               database="bikesched", charset="utf8mb4")


def load_gap(conn, plan_date, model):
    """从 predict_result 长表按站聚合当日预测租出/还入，返回 {station_id: gap}"""
    sql = """
        SELECT station_id,
               SUM(CASE WHEN target = 'rentals' THEN pred_value ELSE 0 END) AS pred_rentals,
               SUM(CASE WHEN target = 'returns' THEN pred_value ELSE 0 END) AS pred_returns
        FROM predict_result
        WHERE model = %s AND DATE(dt_hour) = %s
        GROUP BY station_id
    """
    with conn.cursor() as cur:
        cur.execute(sql, (model, plan_date))
        rows = cur.fetchall()
    return {sid: int(rentals or 0) - int(returns or 0) for sid, rentals, returns in rows}


def load_coords(conn):
    """站点坐标 {station_id: (lat, lng)}"""
    with conn.cursor() as cur:
        cur.execute("SELECT station_id, lat, lng FROM station_info "
                    "WHERE lat IS NOT NULL AND lng IS NOT NULL")
        return {sid: (float(lat), float(lng)) for sid, lat, lng in cur.fetchall()}


def candidate_pairs(demand, supply, coords, max_km):
    """返回距离 <= max_km 的全部（缺口站, 富余站, 距离）三元组，numpy 分块避免 O(S*D) 内存爆"""
    if not demand or not supply:
        return []
    d_lat = np.radians(np.array([coords[s][0] for s, _ in demand]))
    d_lng = np.radians(np.array([coords[s][1] for s, _ in demand]))
    s_lat = np.radians(np.array([coords[s][0] for s, _ in supply]))
    s_lng = np.radians(np.array([coords[s][1] for s, _ in supply]))
    pairs = []
    chunk = 512
    for i in range(0, len(demand), chunk):
        a_lat = d_lat[i:i + chunk, None]
        a_lng = d_lng[i:i + chunk, None]
        h = (np.sin((s_lat[None, :] - a_lat) / 2.0) ** 2
             + np.cos(a_lat) * np.cos(s_lat[None, :])
             * np.sin((s_lng[None, :] - a_lng) / 2.0) ** 2)
        dist = 2.0 * EARTH_KM * np.arcsin(np.sqrt(np.clip(h, 0.0, 1.0)))
        for di, si in np.argwhere(dist <= max_km):
            pairs.append((demand[i + int(di)][0], supply[int(si)][0], float(dist[di, si])))
    return pairs


def solve_greedy(demand, supply, pairs):
    """就近贪心：缺口站按缺口降序，逐个向最近的还有余量的富余站取车"""
    by_demand = {}
    for d_id, s_id, dist in pairs:
        by_demand.setdefault(d_id, []).append((dist, s_id))
    for lst in by_demand.values():
        lst.sort()

    remaining_supply = dict(supply)
    orders = []          # (from, to, bikes, gap, distance_km)
    for d_id, gap in sorted(demand, key=lambda x: -x[1]):
        need = gap
        for dist, s_id in by_demand.get(d_id, []):
            if need <= 0:
                break
            avail = remaining_supply.get(s_id, 0)
            if avail <= 0:
                continue
            n = min(need, avail)
            remaining_supply[s_id] -= n
            need -= n
            orders.append((s_id, d_id, n, gap, dist))
    return orders


def solve_optimal(demand, supply, pairs):
    """最小费用流：超级源→富余站→缺车站→超级汇，在缺口覆盖量最大前提下总里程最小"""
    gap_map = dict(demand)
    supply_map = dict(supply)
    dist_map = {(d_id, s_id): dist for d_id, s_id, dist in pairs}

    graph = nx.DiGraph()
    for s_id, excess in supply:
        graph.add_edge(SOURCE, s_id, capacity=int(excess), cost=0)
    for d_id, gap in demand:
        graph.add_edge(d_id, SINK, capacity=int(gap), cost=0)
    for d_id, s_id, dist in pairs:
        cap = min(int(supply_map[s_id]), int(gap_map[d_id]))
        if cap > 0:
            graph.add_edge(s_id, d_id, capacity=cap, cost=int(round(dist * COST_SCALE)))

    flow = nx.max_flow_min_cost(graph, SOURCE, SINK, capacity="capacity", weight="cost")

    orders = []
    for s_id, _ in supply:
        for d_id, n in flow.get(s_id, {}).items():
            if d_id in (SINK, SOURCE) or not n:
                continue
            orders.append((s_id, d_id, int(n), gap_map[d_id], dist_map[(d_id, s_id)]))
    orders.sort(key=lambda o: (-o[2], o[4]))
    return orders


def summarize(orders, demand):
    gap_total = sum(g for _, g in demand)
    gap_covered = sum(n for _, _, n, _, _ in orders)
    return {
        "gap_total": gap_total,
        "gap_covered": gap_covered,
        "coverage_rate": (gap_covered / gap_total) if gap_total else 0.0,
        "total_orders": len(orders),
        "total_bikes": sum(n for _, _, n, _, _ in orders),
        "total_distance_km": sum(n * dist for _, _, n, _, dist in orders),
    }


def save_plan(conn, plan_date, plan_type, orders, summary):
    with conn.cursor() as cur:
        cur.execute("DELETE FROM rebalance_plan WHERE plan_date = %s AND plan_type = %s",
                    (plan_date, plan_type))
        if orders:
            cur.executemany(
                "INSERT INTO rebalance_plan (plan_date, plan_type, from_station, to_station, "
                "bike_num, gap, distance_km) VALUES (%s, %s, %s, %s, %s, %s, %s)",
                [(plan_date, plan_type, f, t, n, g, round(dist, 3))
                 for f, t, n, g, dist in orders])
        cur.execute(
            "REPLACE INTO rebalance_eval (plan_date, plan_type, gap_total, gap_covered, "
            "coverage_rate, total_orders, total_bikes, total_distance_km) "
            "VALUES (%s, %s, %s, %s, %s, %s, %s, %s)",
            (plan_date, plan_type, summary["gap_total"], summary["gap_covered"],
             round(summary["coverage_rate"], 4), summary["total_orders"],
             summary["total_bikes"], round(summary["total_distance_km"], 3)))
    conn.commit()


def print_summary(tag, summary):
    print(">> [%s] 调度单 %d / 调运 %d 辆 / 里程 %.1f 车·公里 / 缺口覆盖 %d/%d = %.2f%%"
          % (tag, summary["total_orders"], summary["total_bikes"], summary["total_distance_km"],
             summary["gap_covered"], summary["gap_total"], summary["coverage_rate"] * 100))


def main():
    ap = argparse.ArgumentParser(description="调度方案求解：贪心 vs 最小费用流")
    ap.add_argument("--date", default=DEFAULT_DATE, help="调度日期，默认 2021-06-30")
    ap.add_argument("--model", default=DEFAULT_MODEL, choices=["lr", "rf", "gbt"],
                    help="读取哪个模型的预测，默认 gbt")
    ap.add_argument("--threshold", type=int, default=GAP_THRESHOLD,
                    help="|gap| 小于等于该值不调度，默认 5")
    ap.add_argument("--max-km", type=float, default=MAX_KM,
                    help="最大调运距离（km），默认 3")
    args = ap.parse_args()

    conn = pymysql.connect(**DB_CONF)
    gaps = load_gap(conn, args.date, args.model)
    if not gaps:
        print("❌ predict_result 中没有 %s 的 %s 预测，先让成员2 写入预测结果" % (args.date, args.model))
        conn.close()
        sys.exit(1)

    coords = load_coords(conn)
    demand = [(sid, gap) for sid, gap in gaps.items() if gap > args.threshold and sid in coords]
    supply = [(sid, -gap) for sid, gap in gaps.items() if gap < -args.threshold and sid in coords]
    print(">> %s / %s：缺车站 %d 个（合计缺口 %d 辆）/ 富余站 %d 个（合计可调 %d 辆）"
          % (args.date, args.model, len(demand), sum(g for _, g in demand),
             len(supply), sum(e for _, e in supply)))
    if not demand or not supply:
        print("⚠️ 缺口站或富余站为空，本日无需调度（可调小 --threshold 复跑）")
        conn.close()
        return

    pairs = candidate_pairs(demand, supply, coords, args.max_km)
    print(">> 可配对边（距离 <= %.1f km）: %d" % (args.max_km, len(pairs)))

    greedy_orders = solve_greedy(demand, supply, pairs)
    greedy_summary = summarize(greedy_orders, demand)

    optimal_orders = solve_optimal(demand, supply, pairs)
    optimal_summary = summarize(optimal_orders, demand)

    print_summary("贪心", greedy_summary)
    print_summary("最优", optimal_summary)
    if greedy_summary["total_distance_km"] > 0:
        saved = 1 - optimal_summary["total_distance_km"] / greedy_summary["total_distance_km"]
        print(">> 里程下降 %.1f%%，缺口覆盖率提升 %.2f 个百分点"
              % (saved * 100,
                 (optimal_summary["coverage_rate"] - greedy_summary["coverage_rate"]) * 100))

    save_plan(conn, args.date, "greedy", greedy_orders, greedy_summary)
    save_plan(conn, args.date, "optimal", optimal_orders, optimal_summary)
    print(">> ✅ 已写入 rebalance_plan（两套方案）与 rebalance_eval（两行）")
    conn.close()


if __name__ == "__main__":
    main()
