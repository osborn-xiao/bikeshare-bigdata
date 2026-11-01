#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""站点关系网社区发现（Louvain）：按骑行流向划分站点社区，与地理聚类互为对照图层。

输入：HDFS /dws/station_edge（etl/spark/agg_od_flow.py 产出，全量有向 OD 边）
构图：无向加权图，w(a,b) = trips(a→b) + trips(b→a)，去掉自环与权重 < MIN_WEIGHT 的边
划分：Louvain 最大化模块度；结果按社区规模降序重新编号为 0..k-1
评估：同一张 OD 图上比较「地理聚类」与「骑行社区」的模块度与社区内骑行量占比
输出（本地 CSV，供 sql/add_community.sql 导入 MySQL）：
    /home/hadoop/export/station_community.csv   station_id,community_id,community_label
    /home/hadoop/export/community_eval.csv      method,community_count,modularity,intra_flow_ratio,station_count

用法：
    spark-submit --master "local[*]" --driver-memory 4g ml/community_detection.py [EDGE路径] [DWS路径] [导出目录]
默认：
    EDGE = hdfs://localhost:9000/user/hadoop/bikeshare/dws/station_edge
    DWS  = hdfs://localhost:9000/user/hadoop/bikeshare/dws
    OUT  = /home/hadoop/export
依赖：python3 -m pip install --user networkx pandas pymysql
"""
import csv
import os
import sys

from pyspark.sql import SparkSession
from pyspark.sql import functions as F

EDGE_DEFAULT = "hdfs://localhost:9000/user/hadoop/bikeshare/dws/station_edge"
DWS_DEFAULT = "hdfs://localhost:9000/user/hadoop/bikeshare/dws"
OUT_DEFAULT = "/home/hadoop/export"

MIN_WEIGHT = 3      # 权重过低的边视为偶发骑行，不进关系网
SEED = 42           # Louvain 随机种子，保证复跑结果可复现

DB_CONF = dict(host="127.0.0.1", port=3306, user="bike", password="bike123456",
               database="bikesched", charset="utf8mb4", connect_timeout=5)


def load_geo_partition():
    """从 MySQL cluster_result 读 KMeans 划分；未聚类 / 连不上时返回 {}（只跳过 geo 对比行）"""
    try:
        import pymysql
    except ImportError:
        print(">> [warn] 未安装 pymysql，跳过 geo 对比行")
        return {}
    try:
        conn = pymysql.connect(**DB_CONF)
        with conn.cursor() as cur:
            cur.execute("SELECT station_id, cluster_id FROM cluster_result")
            part = {sid: int(cid) for sid, cid in cur.fetchall()}
        conn.close()
        return part
    except Exception as exc:  # 库表未建 / 成员2 尚未写入都不应中断社区发现
        print(">> [warn] 读取 cluster_result 失败（%s），跳过 geo 对比行" % exc)
        return {}


def intra_flow_ratio(graph, partition):
    """社区内部边权占总边权的比例（无向图，权重已含双向骑行）"""
    total = sum(d["weight"] for _, _, d in graph.edges(data=True))
    if not total:
        return 0.0
    comm = {}
    for idx, members in enumerate(partition):
        for node in members:
            comm[node] = idx
    inner = sum(d["weight"] for u, v, d in graph.edges(data=True) if comm.get(u) == comm.get(v))
    return inner / total


def main():
    edge_path = sys.argv[1] if len(sys.argv) > 1 else EDGE_DEFAULT
    dws = sys.argv[2] if len(sys.argv) > 2 else DWS_DEFAULT
    out = sys.argv[3] if len(sys.argv) > 3 else OUT_DEFAULT

    import networkx as nx
    from networkx.algorithms.community import modularity, greedy_modularity_communities
    try:
        from networkx.algorithms.community import louvain_communities
    except ImportError:
        louvain_communities = None

    spark = (SparkSession.builder
             .appName("bikeshare-community-detection")
             .master("local[*]")
             .getOrCreate())
    spark.sparkContext.setLogLevel("WARN")

    # ---- 1) 读全量有向边，聚合成无向加权图 w(a,b)=trips(a→b)+trips(b→a) ----
    raw = spark.read.parquet(edge_path)
    print(">> 有向边数:", raw.count())
    edges = raw.filter((F.col("from_station") != F.col("to_station"))
                       & F.col("trip_count").isNotNull())
    fwd = edges.select(F.col("from_station").alias("u"),
                       F.col("to_station").alias("v"),
                       F.col("trip_count").alias("w"))
    rev = edges.select(F.col("to_station").alias("u"),
                       F.col("from_station").alias("v"),
                       F.col("trip_count").alias("w"))
    und = (fwd.union(rev)
              .groupBy("u", "v").agg(F.sum("w").alias("weight"))
              .filter(F.col("weight") >= MIN_WEIGHT))
    pdf = und.toPandas()
    print(">> 保留无向边（权重>=%d）: %d" % (MIN_WEIGHT, len(pdf)))

    graph = nx.Graph()
    graph.add_weighted_edges_from(zip(pdf["u"], pdf["v"], pdf["weight"].astype(float)))
    print(">> 关系网：%d 个节点 / %d 条边" % (graph.number_of_nodes(), graph.number_of_edges()))
    if graph.number_of_edges() == 0:
        print("❌ station_edge 为空或权重全部低于 %d，无法建网" % MIN_WEIGHT)
        spark.stop()
        sys.exit(1)

    all_stations = [r["station_id"]
                    for r in spark.read.parquet(dws + "/station_info").select("station_id").distinct().collect()]

    # ---- 2) Louvain 社区发现 ----
    if louvain_communities is not None:
        partition = louvain_communities(graph, weight="weight", seed=SEED)
    else:
        print(">> [warn] 当前 networkx 无 louvain_communities（需 >=2.8），退化为 greedy_modularity_communities")
        partition = greedy_modularity_communities(graph, weight="weight")
    # 按规模降序重新编号，保证社区 0 最大、编号可复现（同规模时按最小站点ID排序）
    partition = sorted((set(c) for c in partition),
                       key=lambda c: (-len(c), min(c)))
    k = len(partition)

    mod_flow = modularity(graph, partition, weight="weight")
    intra_flow = intra_flow_ratio(graph, partition)
    print(">> 骑行社区：%d 个 / 模块度 %.4f / 社区内骑行占比 %.4f"
          % (k, mod_flow, intra_flow))
    for idx, members in enumerate(partition[:10]):
        print("   - 社区_%02d：%d 个站点" % (idx, len(members)))

    # ---- 3) 地理聚类在同一张图上的质量（cluster_result 为空时跳过）----
    geo = load_geo_partition()
    geo_partition = []
    if geo:
        buckets = {}
        for sid, cid in geo.items():
            if sid in graph:      # 只统计落在关系网内的站点，保证两种划分同图可比
                buckets.setdefault(cid, set()).add(sid)
        geo_partition = [s for s in buckets.values() if s]
    mod_geo = intra_geo = None
    if geo_partition:
        mod_geo = modularity(graph, geo_partition, weight="weight")
        intra_geo = intra_flow_ratio(graph, geo_partition)
        print(">> 地理聚类：%d 个簇 / 模块度 %.4f / 簇内骑行占比 %.4f"
              % (len(geo_partition), mod_geo, intra_geo))
    else:
        print(">> [warn] cluster_result 为空，community_eval 只写 flow 行")

    # ---- 4) 写本地 CSV ----
    out_local = out.replace("file://", "")
    os.makedirs(out_local, exist_ok=True)

    assign = {}
    for idx, members in enumerate(partition):
        for node in members:
            assign[node] = idx

    station_csv = os.path.join(out_local, "station_community.csv")
    with open(station_csv, "w", newline="", encoding="utf-8") as f:
        # csv.writer 默认 \r\n 换行；消费端 LOAD DATA 声明 LINES TERMINATED BY '\n'，
        # 行尾 \r 会被粘进 community_label，必须显式 LF
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["station_id", "community_id", "community_label"])
        for sid in sorted(set(all_stations) | set(assign)):
            cid = assign.get(sid, -1)
            label = "社区_%02d" % cid if cid >= 0 else "孤立站点"
            w.writerow([sid, cid, label])
    print(">> ✔ %s（%d 行）" % (station_csv, len(set(all_stations) | set(assign))))

    eval_csv = os.path.join(out_local, "community_eval.csv")
    with open(eval_csv, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["method", "community_count", "modularity", "intra_flow_ratio", "station_count"])
        w.writerow(["flow", k, "%.6f" % mod_flow, "%.6f" % intra_flow, len(all_stations)])
        if geo_partition:
            w.writerow(["geo", len(geo_partition), "%.6f" % mod_geo, "%.6f" % intra_geo, len(all_stations)])
    print(">> ✔ %s" % eval_csv)

    spark.stop()
    print(">> ✅ 完成。入库：mysql -u bike -pbike123456 --local-infile=1 "
          "--default-character-set=utf8mb4 bikesched < sql/add_community.sql")


if __name__ == "__main__":
    main()
