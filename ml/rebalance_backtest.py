#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""调度清单事后回测：用当日实际租还量核算已生成调度清单的质量。

数据源里没有企业真实调度记录，无法做「算法 vs 现实」的外部对比；但调度当日
的实际租还量就在 station_hour 里，因此可以做回测——清单是按「预测缺口」生成
的，用「实际缺口」重新核算每一笔调运是否调对了地方：

口径（与 rebalance_optimal.py 逐字一致）：
    预测缺口 gap(s) = Σ(当日预测租出) − Σ(当日预测还入)      清单按它生成
    实际缺口 act(s) = Σ(当日实际租出) − Σ(当日实际还入)      回测按它核算
    |gap| <= threshold 视为潮汐波动（严格口径的「真缺车」= act > threshold）

回测指标（对每个 plan_type 各算一行）：
    precision_rate       查准率 = 流向「真实缺口站」的车辆数 / 清单总调运车辆数
    recall_rate          查全率 = 清单能补掉的实际缺口量 / 实际缺口总量
    direction_hit_rate   方向正确率 = 流向实际净流出站(act>0)的车辆占比（宽松口径）
    bikes_to_surplus     调错方向的车：流向实际净流入站的车辆数（无效调运成本）

输入：rebalance_plan（先跑 rebalance_optimal.py 生成两套清单）
输出：rebalance_backtest 表（每 plan_type 一行，REPLACE 幂等）+ 控制台报告

用法：
    python3 ml/rebalance_backtest.py [--date 2021-06-30] [--model lr] [--threshold 5]
    python3 ml/rebalance_backtest.py --selftest        # 无 DB 自检（合成数据验证指标数学）
依赖：python3 -m pip install --user pymysql
"""
import argparse
import sys

import pymysql

# Windows GBK 控制台兜底（同 ml/llm_cluster_labels.py 的做法）
if sys.stdout is not None and hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

DEFAULT_DATE = "2021-06-30"     # 数据窗口最后一个完整自然日
DEFAULT_MODEL = "lr"
GAP_THRESHOLD = 5               # |gap| <= 5 辆视为正常波动，与 rebalance_optimal.py 一致

DB_CONF = dict(host="127.0.0.1", port=3306, user="bike", password="bike123456",
               database="bikesched", charset="utf8mb4")


def db_conf(port):
    conf = dict(DB_CONF)
    conf["port"] = port
    return conf

BACKTEST_DDL = """
CREATE TABLE IF NOT EXISTS rebalance_backtest (
  plan_date             DATE NOT NULL,
  plan_type             VARCHAR(8) NOT NULL,
  model                 VARCHAR(8) NOT NULL,
  threshold             INT NOT NULL,
  actual_gap_total      INT NOT NULL COMMENT '实际缺口总量（严格口径，act>threshold 的站之和）',
  actual_demand_stations INT NOT NULL COMMENT '实际缺口站数（严格口径）',
  plan_bikes            INT NOT NULL COMMENT '清单总调运车辆数',
  bikes_to_true_demand  INT NOT NULL COMMENT '流向真实缺口站的车辆数',
  bikes_to_surplus      INT NOT NULL COMMENT '流向实际富余站的车辆数（调错方向）',
  actual_gap_covered    INT NOT NULL COMMENT '清单可补掉的实际缺口量（按站截断到实际缺口）',
  direction_hit_rate    DOUBLE NOT NULL COMMENT '流向实际净流出站(act>0)的车辆占比',
  precision_rate        DOUBLE NOT NULL COMMENT '查准率',
  recall_rate           DOUBLE NOT NULL COMMENT '查全率',
  created_at            TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (plan_date, plan_type, model)
) ENGINE=InnoDB COMMENT='调度清单事后回测（用当日实际租还核算清单质量）'
"""


def load_actual_gap(conn, plan_date):
    """从 station_hour 聚合当日实际租出/还入，返回 {station_id: 实际gap}"""
    sql = """
        SELECT station_id, SUM(rentals) AS act_rentals, SUM(returns) AS act_returns
        FROM station_hour
        WHERE DATE(dt_hour) = %s
        GROUP BY station_id
    """
    with conn.cursor() as cur:
        cur.execute(sql, (plan_date,))
        rows = cur.fetchall()
    return {sid: int(rentals or 0) - int(returns or 0) for sid, rentals, returns in rows}


def load_plans(conn, plan_date):
    """读取两套已生成清单 {plan_type: [(from_station, to_station, bike_num), ...]}"""
    with conn.cursor() as cur:
        cur.execute("SELECT plan_type, from_station, to_station, bike_num "
                    "FROM rebalance_plan WHERE plan_date = %s "
                    "ORDER BY plan_type, bike_num DESC", (plan_date,))
        rows = cur.fetchall()
    plans = {}
    for plan_type, f, t, n in rows:
        plans.setdefault(plan_type, []).append((f, t, int(n)))
    return plans


def backtest(orders, actual_gap, threshold):
    """回测核心（纯函数，便于自检）：清单 orders + 实际缺口 → 指标 dict

    orders: [(from_station, to_station, bike_num), ...]
    actual_gap: {station_id: 实际gap}
    """
    total_bikes = sum(n for _, _, n in orders)
    to_true_demand = 0      # 流向 act > threshold（真实缺车）站的车辆
    to_positive = 0         # 流向 act > 0（方向正确，宽松口径）站的车辆
    to_surplus = 0          # 流向 act < -threshold（实际富余）站的车辆
    covered_actual = 0      # 每站可补掉的实际缺口量（截断到该站实际缺口，多调的车落地也无缺口可填）
    for _, t_sid, n in orders:
        act = actual_gap.get(t_sid, 0)
        if act > threshold:
            to_true_demand += n
            covered_actual += min(n, act)
        if act > 0:
            to_positive += n
        elif act < -threshold:
            to_surplus += n
    actual_demand_total = sum(g for g in actual_gap.values() if g > threshold)
    actual_demand_stations = sum(1 for g in actual_gap.values() if g > threshold)
    return {
        "plan_bikes": total_bikes,
        "actual_gap_total": actual_demand_total,
        "actual_demand_stations": actual_demand_stations,
        "bikes_to_true_demand": to_true_demand,
        "bikes_to_surplus": to_surplus,
        "actual_gap_covered": covered_actual,
        "direction_hit_rate": (to_positive / total_bikes) if total_bikes else 0.0,
        "precision_rate": (to_true_demand / total_bikes) if total_bikes else 0.0,
        "recall_rate": (covered_actual / actual_demand_total) if actual_demand_total else 0.0,
    }


def print_report(tag, m):
    print(">> [%s] 清单调运 %d 辆 / 实际缺口 %d 辆（%d 站）"
          % (tag, m["plan_bikes"], m["actual_gap_total"], m["actual_demand_stations"]))
    print(">> [%s] 查准率 %.2f%%（其中 %d 辆调对、%d 辆调进实际富余站）"
          % (tag, m["precision_rate"] * 100, m["bikes_to_true_demand"], m["bikes_to_surplus"]))
    print(">> [%s] 查全率 %.2f%%（清单可补实际缺口 %d/%d 辆）/ 方向正确率 %.2f%%"
          % (tag, m["recall_rate"] * 100, m["actual_gap_covered"],
             m["actual_gap_total"], m["direction_hit_rate"] * 100))


def save_backtest(conn, plan_date, plan_type, model, threshold, m):
    with conn.cursor() as cur:
        cur.execute(BACKTEST_DDL)
        cur.execute(
            "REPLACE INTO rebalance_backtest (plan_date, plan_type, model, threshold, "
            "actual_gap_total, actual_demand_stations, plan_bikes, bikes_to_true_demand, "
            "bikes_to_surplus, actual_gap_covered, direction_hit_rate, precision_rate, recall_rate) "
            "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
            (plan_date, plan_type, model, threshold,
             m["actual_gap_total"], m["actual_demand_stations"], m["plan_bikes"],
             m["bikes_to_true_demand"], m["bikes_to_surplus"], m["actual_gap_covered"],
             round(m["direction_hit_rate"], 4), round(m["precision_rate"], 4),
             round(m["recall_rate"], 4)))
    conn.commit()


def selftest():
    """合成数据验证指标数学：
    实际：A=+100（真缺）、B=-50（真富余）、C=+3（阈值内波动）、E=+20（真缺）
    清单：D→A 40 辆、B→A 30 辆、B→C 20 辆（C 实际只是波动，属调偏）
    """
    actual_gap = {"A": 100, "B": -50, "C": 3, "D": -20, "E": 20}
    orders = [("D", "A", 40), ("B", "A", 30), ("B", "C", 20)]
    m = backtest(orders, actual_gap, threshold=5)
    assert m["plan_bikes"] == 90
    assert m["actual_gap_total"] == 120 and m["actual_demand_stations"] == 2
    assert m["bikes_to_true_demand"] == 70 and m["bikes_to_surplus"] == 0
    assert m["actual_gap_covered"] == 70
    assert abs(m["precision_rate"] - 70 / 90) < 1e-9
    assert abs(m["recall_rate"] - 70 / 120) < 1e-9
    assert abs(m["direction_hit_rate"] - 1.0) < 1e-9   # A、C 实际都净流出，方向全对
    # 调错方向的情形：把车调进实际富余站 B
    m2 = backtest([("A", "B", 10)], actual_gap, threshold=5)
    assert m2["bikes_to_surplus"] == 10 and abs(m2["precision_rate"]) < 1e-9
    assert abs(m2["direction_hit_rate"]) < 1e-9
    print(">> ✅ selftest 通过：指标数学与口径一致")
    return m


def main():
    ap = argparse.ArgumentParser(description="调度清单事后回测（实际租还 vs 预测清单）")
    ap.add_argument("--date", default=DEFAULT_DATE, help="回测日期，默认 2021-06-30")
    ap.add_argument("--model", default=DEFAULT_MODEL, choices=["lr", "rf", "gbt"],
                    help="清单由哪个模型的预测生成（仅记录到结果表），默认 lr")
    ap.add_argument("--threshold", type=int, default=GAP_THRESHOLD,
                    help="|gap| 小于等于该值视为波动，默认 5")
    ap.add_argument("--selftest", action="store_true", help="无 DB 自检后退出")
    ap.add_argument("--port", type=int, default=DB_CONF["port"],
                    help="MySQL 端口，默认 3306（SSH 隧道可传 3307）")
    args = ap.parse_args()

    if args.selftest:
        selftest()
        return

    conn = pymysql.connect(**db_conf(args.port))
    actual_gap = load_actual_gap(conn, args.date)
    if not actual_gap:
        print("❌ station_hour 中没有 %s 的实际租还数据，无法回测" % args.date)
        conn.close()
        sys.exit(1)
    plans = load_plans(conn, args.date)
    if not plans:
        print("❌ rebalance_plan 中没有 %s 的清单，先运行 ml/rebalance_optimal.py 生成" % args.date)
        conn.close()
        sys.exit(1)

    print(">> %s 回测：实际站点数 %d，实际缺口总量 %d 辆"
          % (args.date, len(actual_gap),
             sum(g for g in actual_gap.values() if g > args.threshold)))
    for plan_type in ("greedy", "optimal"):
        if plan_type not in plans:
            continue
        m = backtest(plans[plan_type], actual_gap, args.threshold)
        print_report(plan_type, m)
        save_backtest(conn, args.date, plan_type, args.model, args.threshold, m)
    print(">> ✅ 已写入 rebalance_backtest（每 plan_type 一行，REPLACE 幂等）")
    conn.close()


if __name__ == "__main__":
    main()
