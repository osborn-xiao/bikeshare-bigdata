# 项目进度交接

> 更新时间：2026-10-31（W2~W5 全链路真实数据已入库并验收，9 页面全部 db；W6 答辩补强计划已定稿，见 [enhancement_plan.md](enhancement_plan.md)）
> 负责人：成员1（数据采集与数据工程）

---

## 一、已完成工作

### W1 数据采集 ✅
- 82 个 CSV / 原始 129,003,055 行 / 15.4 GB
- 存放于 HDFS：`/user/hadoop/bikeshare/input`（副本数=1）
- 实际骑行窗口：**2021-04-10 至 2021-07-01，共 83 个自然日**（82 个文件按平台入库批次划分，末日仅采到 07:00）
- ⚠️ 口径注意：平台"入库日期"跨度 2017-04~2021-08 是另一个概念，报告/答辩中严禁写成"82 个月"

### W2 清洗与聚合 ✅
| 阶段 | 产出 | 规模 |
|---|---|---|
| MapReduce 清洗 | HDFS `/user/hadoop/bikeshare/dwd` | 126,648,608 行 / 7.1 GB（保留率 98.18%） |
| Spark 聚合 | HDFS `/user/hadoop/bikeshare/dws` | 6 张表（含 station_hour_dense 供 lag 特征、od_flow 供 OD 流向页） |
| MySQL 入库 | `bikesched` 库 | W2 时点 6 张表：station_hour 8,685,665、station_info 5,000、hotspot_stations 5,000、calendar 83、clean_stat、od_flow Top 500（W3 后新增第 7 张 weather_hour，见下节） |
| 质量报告 | `clean_stat` 表 + [docs/data_quality_report.md](data_quality_report.md) | 清洗/去重计数器全记录（保留率 98.18%） |

**MySQL 连接信息**（给成员2/3）：
```
库：bikesched    地址：localhost:3306
账号：bike / bike123456
```

### W3 初 天气模块 ✅
- 数据源：open-meteo 历史气象 API（全市单点 22.5431/114.0579，Asia/Shanghai 本地时间）
- `weather_hour` 表 1,976 行入库（W3 时点的第 7 张表 + HDFS `/dws/weather_hour` Parquet）
- 实测：气温 17.8~33.2℃ / 湿度 40~100% / 降水 787 小时；level 分布 0=434h、1=755h、2=787h、3=0h
- 校验通过：`station_hour` 全部 dt_hour 均可命中天气（成员2 join 不丢行）

### W4 站点分区与调度（成员1 已完成，VM 实测）
- `agg_od_flow.py` 全量复跑：过滤后 74,009,555 行程 → 全量有向 OD 边 **1,854,916** 对，已写 HDFS `/dws/station_edge`（od_flow Top 500 同批复跑）
- ✅ 成员2 结果包已交付、校验并**导入 VM**（导入耗时 22m20s）：`predict_result` **5,040,000 行**（5000 站 × 168 小时 × 3 模型 × 2 目标，2021-06-24~06-30）、`model_eval` **6 行**、`cluster_result` **5000 行 / 4 类簇**，`station_info` 簇字段全部回填（clustered=5000），SHA256 全部一致
- ✅ `community_detection.py` 全量（成员1 交付）：5000 站点 / 78.4 万条无向边 → **骑行社区 18 个**，模块度 **0.8353**、社区内骑行量占比 **0.9352**；同图对比 KMeans 地理簇 4 个：模块度 **0.1528**、簇内骑行占比 **0.4168**。`station_community` 与 `community_eval`（flow + geo 两行）均已入库
- ✅ `rebalance_optimal.py`（成员1 交付）用真实预测跑 2021-06-30（**model=lr** / threshold=5 / 3 km）：缺口站 2439（缺口 118,684）、富余站 1733（可调 83,027）、可配对边 258,708；**贪心** 2430 单 / 76,128 辆 / 62,179.8 车·公里 / 覆盖率 **64.14%**；**最优** 3063 单 / 80,391 辆 / 53,561.1 车·公里 / 覆盖率 **67.74%**；里程 **-13.9%**、覆盖率 **+3.59pp**。`rebalance_plan` 5493 行（greedy 2430 + optimal 3063）、`rebalance_eval` 2 行
- `migrate_w4.sql` 已在 VM 执行并复跑验证幂等：补齐 `predict_result` / `model_eval` / `cluster_result` / `station_info.cluster_label` 及 W4 四张表
- ⏳ 仅剩联调：成员3 切到真实库，确认 9 个页面的 `source` 徽标由 mock 变 db（重点：预测页 168 小时、聚类 geo/flow、调度两方案对比与 gap_list）

### 环境 ✅
- 虚拟机 Ubuntu：Hadoop 3.3.5 伪分布式 + Spark 3.5.9（local 模式）+ MySQL 8.0.46
- 磁盘已扩至 118 GB（当前占用约 51%）
- SSH 免密：Windows 主机 → `hadoop@192.168.223.136`

---

## 二、待办任务

| 周 | 任务 | 负责 | 依赖 |
|---|---|---|---|
| W3 | 基于 `station_hour_dense` 做 lag 特征 + 训练预测模型（lr/rf/gbt），结果写入 `predict_result`、`model_eval` | 成员2 ✅ | 结果包已交付（5,040,000 行预测 + 6 行评估）；成员1 已用 `sql/add_ml_results.sql` 导入 VM |
| W4 | 站点分区①：KMeans 地理聚类 → `cluster_result` + 回填 `station_info.cluster_id / cluster_label` | 成员2 ✅ | 结果包已交付（5000 行 / 4 类簇）；已导入并回填，`community_eval(geo)` 行已补 |
| W4 | 站点分区②：Louvain 骑行社区 → `station_community` + `community_eval(flow)` | 成员1 ✅ | 已完成：`/dws/station_edge` 已产出，5000 站 / 18 社区已入库 |
| W4 | 调度两套方案：就近贪心 / 最小费用流 → `rebalance_plan`（`plan_type=greedy\|optimal`）+ `rebalance_eval` | 成员1 ✅ | 已完成：2021-06-30 真实跑数，`rebalance_plan` 5493 行 / `rebalance_eval` 2 行 |
| W5 | Flask 后端 + 可视化看板（含调度页"优化版调度"方案切换与并排对比、聚类页"地理 / 骑行关系"图层切换），读 `bikesched` | 成员3 ✅ | 代码已提交（11 接口 + 9 页面，表为空时自动 mock 兜底）；真实结果已全部入库，待成员3 切库联调确认 mock 徽标变 db |
| W6 | 五项功能增强（F1 GNN 相似站点 / F2 ES 搜索 / F3 LLM 簇画像 / F4 即时诊断 / F5 误差分析）+ PPT + 答辩，11-01~11-07 | 成员2（F1+F5）/ 成员1（F2）/ 成员3（F3+F4） | 一个功能整项归一人；方案、分工与逐日排期见 [enhancement_plan.md](enhancement_plan.md)；新接口契约已预登记 api_contract §12~§15 |

---

## 三、关键操作指引（复跑/重跑用）

```bash
# 开机后启动 Hadoop（HDFS + YARN）
start-dfs.sh && start-yarn.sh

# 一键夜跑链：清洗 → pilot验证 → 全量聚合（严禁并发运行多个实例！）
nohup bash etl/mapreduce/night_run.sh > /tmp/night_run.log 2>&1 &

# 数据质量统计（map-only 计数器作业）
bash etl/mapreduce/run_clean_stat.sh

# HDFS → CSV → MySQL
spark-submit --master "local[*]" --driver-memory 2g etl/spark/export_dws.py
bash sql/load_data.sh   # 守卫脚本：先校验 6 个 CSV 齐全才执行，防止 TRUNCATE 后导入失败清库（⛔成员2/3 勿跑，只需导入 dump）

# ---------- W3 初补充（为成员2/3 补数据，不是每次夜跑都需要）----------
# 【重要】先跑 pilot 验证流程！pilot 用 dwd_pilot/dws_pilot（2 天数据），几分钟出结果
#  1) pilot smoke test（路径传参即可）
spark-submit --master "local[*]" --driver-memory 2g etl/spark/agg_od_flow.py \
  hdfs://localhost:9000/user/hadoop/bikeshare/dwd_pilot \
  hdfs://localhost:9000/user/hadoop/bikeshare/dws_pilot
spark-submit --master "local[*]" --driver-memory 4g etl/spark/densify_station_hour.py \
  hdfs://localhost:9000/user/hadoop/bikeshare/dws_pilot
#  2) 确认 pilot 输出正常后，跑全量
spark-submit --master "local[*]" --driver-memory 4g etl/spark/densify_station_hour.py
spark-submit --master "local[*]" --driver-memory 2g etl/spark/agg_od_flow.py
#  3) 仅导出 + 入库 od_flow（dense 表不进 MySQL，只为成员2 留 HDFS）
spark-submit --master "local[*]" --driver-memory 2g etl/spark/export_dws.py
#  ⚠️ 线上 VM 有已导入数据！用 add_od_flow.sql（增量，不 TRUNCATE 现有表）
mysql -u bike -pbike123456 --local-infile=1 --default-character-set=utf8mb4 bikesched < sql/add_od_flow.sql
#  4) 校验
mysql -u bike -pbike123456 bikesched -e "SELECT COUNT(*) FROM od_flow;"   -- 应为 500
hdfs dfs -ls hdfs://localhost:9000/user/hadoop/bikeshare/dws/station_hour_dense/ | wc -l   -- 应为 ~81 个 parquet 文件（含 _SUCCESS）

# ---------- W3 天气链路（已完成，复跑用）----------
#  Windows 侧：python collector/fetch_weather.py  →  collector/weather_csv/shenzhen_weather.csv
scp collector/weather_csv/shenzhen_weather.csv hadoop@192.168.223.136:/home/hadoop/
hdfs dfs -mkdir -p /user/hadoop/bikeshare/input/weather && hdfs dfs -put -f /home/hadoop/shenzhen_weather.csv /user/hadoop/bikeshare/input/weather/
spark-submit --master "local[*]" etl/spark/agg_weather_hour.py   # 自带四重校验，并导出平铺 CSV 到 /home/hadoop/export
mysql -u bike -pbike123456 --local-infile=1 --default-character-set=utf8mb4 bikesched < sql/add_weather.sql   # 增量，只动 weather_hour
```

```bash
# ---------- W4 骑行社区 + 两套调度方案（脚本已就绪，在 VM 上执行）----------
python3 -m pip install --user -r requirements.txt   # networkx>=2.8 / pymysql / numpy / pandas（VM 无 pip 时先用 get-pip.py 引导）

# ⓪ 已部署库补表结构（旧 init_db.sql / 旧 dump 初始化的库只需跑一次；可重复执行）
#   补齐 predict_result / model_eval / cluster_result / station_info.cluster_label，以及 W4 的 4 张表
mysql -u bike -pbike123456 bikesched < sql/migrate_w4.sql

# ① 成员2 算法结果入库（3 个 CSV 先 scp 到 /home/hadoop/export/）
#    predict_result.csv 5,040,000 行 / model_eval.csv 6 行 / cluster_result.csv 5000 行
#    只 TRUNCATE 这 3 张结果表，并回填 station_info 簇字段；5M 行带主键+两个二级索引导入实测 22 分钟，属正常（不要中断）
mysql -u bike -pbike123456 --local-infile=1 --default-character-set=utf8mb4 bikesched < sql/add_ml_results.sql

# ② 骑行社区：先确认 agg_od_flow.py 已产出 /dws/station_edge（该脚本同时写 od_flow 与 station_edge）
spark-submit --master "local[*]" --driver-memory 4g ml/community_detection.py
mysql -u bike -pbike123456 --local-infile=1 --default-character-set=utf8mb4 bikesched < sql/add_community.sql
#   导出后 community_eval 共 2 行：flow（Louvain）与 geo（KMeans）；cluster_result 已导入时自动补 geo 行
#   重跑本脚本即可打印两种划分在同一张 OD 图上的模块度对比

# ③ 两套调度方案：读 predict_result → 写 rebalance_plan（greedy / optimal）+ rebalance_eval（2 行）
python3 ml/rebalance_optimal.py --date 2021-06-30 --model lr --threshold 5 --max-km 3
#   ⚠️ 该日无预测时脚本直接报错退出；--threshold 调小可让更多站点参与调度
```

## 四、踩坑记录（详见项目记忆）

- `night_run.sh` 严禁重复启动：多个实例会互删输出目录并留下 GB 级 shuffle 残留
- 磁盘占用 >90% 会触发 NodeManager 健康保护，新作业永久卡在 ACCEPTED
- MySQL 导入大表先删索引、导完再建（868 万行 25 分钟 → 5 分钟）
- VM 上 `innodb_buffer_pool_size` 只有默认 128MB，而 `station_hour` 数据 568MB + 索引；大屏/趋势/热力图的全表聚合会走二级索引逐行回表，单次要 2~5 分钟（前端 120s 超时）。补两个覆盖索引即可（VM 已建，新环境务必执行）：
```sql
ALTER TABLE station_hour
  ADD INDEX idx_dt_rh (dt_hour, rentals, returns),
  ADD INDEX idx_station_dt_rh (station_id, dt_hour, rentals, returns);
ANALYZE TABLE station_hour;
```
- 建索引时若长时间停在 `Waiting for table metadata lock`，是前面堆积的长查询占着 MDL，用 `SHOW FULL PROCESSLIST` 找到 `Time` 很大的 SELECT 后 `KILL <id>`，ALTER 立刻继续
- 后端 `trend` 与热力图矩阵已加 24h 内存缓存、`/api/sources` 的行数统计缓存 10 分钟；**重启 Flask 后首次访问趋势/热力图仍要等 1~3 分钟（冷缓存），演示前先手动预热一次**
- Windows 主机挂夜前把电源设为"从不睡眠"
