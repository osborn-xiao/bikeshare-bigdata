# 项目进度交接

> 更新时间：2026-10-22（W2 结束；W3 初补天气模块）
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
- `weather_hour` 表 1,976 行入库（MySQL 第 7 张表 + HDFS `/dws/weather_hour` Parquet）
- 实测：气温 17.8~33.2℃ / 湿度 40~100% / 降水 787 小时；level 分布 0=434h、1=755h、2=787h、3=0h
- 校验通过：`station_hour` 全部 dt_hour 均可命中天气（成员2 join 不丢行）

### 环境 ✅
- 虚拟机 Ubuntu：Hadoop 3.3.5 伪分布式 + Spark 3.5.9（local 模式）+ MySQL 8.0.46
- 磁盘已扩至 118 GB（当前占用约 51%）
- SSH 免密：Windows 主机 → `hadoop@192.168.223.136`

---

## 二、待办任务

| 周 | 任务 | 负责 | 依赖 |
|---|---|---|---|
| W3 | 基于 `station_hour_dense` 做 lag 特征 + 训练预测模型（lr/rf/gbt），结果写入 `predict_result`、`model_eval` | 成员2 | ⚠️ 稠密表待成员1 执行 `densify_station_hour.py`（脚本已就绪，见第三节）；稀疏表也可做但 lag 会错位 |
| W4 | 站点聚类：回填 `station_info.cluster_id` / `cluster_label`，写 `cluster_result` | 成员2 | station_info 已就绪；cluster_label 列已在 create_tables.sql 中，无需 ALTER |
| W4 | 调度推荐：写 `rebalance_plan` | 成员2/3 | hotspot_stations 已就绪 |
| W5 | Flask 后端 + 可视化看板，读 `bikesched` | 成员3 | ⚠️ od_flow 表待成员1 执行 `agg_od_flow.py` + `add_od_flow.sql`（脚本已就绪）；接口契约已更新数据限制（见 api_contract.md） |
| W6 | PPT + 答辩 | 全员 | — |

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

## 四、踩坑记录（详见项目记忆）

- `night_run.sh` 严禁重复启动：多个实例会互删输出目录并留下 GB 级 shuffle 残留
- 磁盘占用 >90% 会触发 NodeManager 健康保护，新作业永久卡在 ACCEPTED
- MySQL 导入大表先删索引、导完再建（868 万行 25 分钟 → 5 分钟）
- Windows 主机挂夜前把电源设为"从不睡眠"
