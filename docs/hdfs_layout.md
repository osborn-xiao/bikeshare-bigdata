# HDFS 目录规划

> 副本数统一设置为 1（单机伪分布式，节省磁盘）
> 命名空间：`hdfs://localhost:9000/user/hadoop/bikeshare/`

## 目录一览

```
/user/hadoop/bikeshare/
├── input/           原始 CSV（82 个，已完成）+ 天气 CSV（W3）
├── dwd/             清洗后明细（MapReduce 输出，W2 产出）
├── dwd_pilot/       清洗验证输出（2 天 pilot，W2）
├── dws/             Spark SQL 聚合表（Parquet，W2 产出，W3 增 weather_hour）
├── dws_pilot/       聚合验证输出（W2）
├── model/           Spark MLlib 模型持久化（W3/W4 产出）
└── output/          ⚠️ 禁止预置！MapReduce 会自动创建
```

## 各层格式

### input（已落库）
- 路径：`hdfs://localhost:9000/user/hadoop/bikeshare/input/`
- 格式：CSV（UTF-8，无引号，每文件首行为表头）
- 文件：`orders_<yyyymmdd>.csv`，共 82 个
- 单文件行数：~150 万条（五一等假期约 100 万条）
- 单文件大小：~200MB（20210601 因当天数据量少仅 127MB）
- 总规模：16,580,250,499 字节（约 15.4 GB）

CSV 首行表头：
```
START_TIME,START_LAT,START_LNG,END_TIME,END_LAT,END_LNG,USER_ID,COM_ID
```

天气子目录（W3 补充）：
- 路径：`hdfs://localhost:9000/user/hadoop/bikeshare/input/weather/shenzhen_weather.csv`
- 来源：open-meteo 历史气象 API（`collector/fetch_weather.py` 采集），1,976 行 + 表头
- 列：time, temperature_2m, relative_humidity_2m, precipitation, wind_speed_10m, weather_code

### dwd（MapReduce 清洗输出，W2）
- 格式：纯文本，`\t` 分隔
- 字段：`key \t start_gh \t end_gh \t start_hour \t end_hour \t duration_sec`
- key：`USER_ID|START_TIME`（去重键）
- start_gh / end_gh：geohash 7 位编码（~150m 网格）
- 清洗规则（mapper_clean.py）：
  1. 跳过表头行
  2. 字段数必须为 8
  3. USER_ID 非空
  4. 起点/终点坐标落在深圳范围（lat 22.40~22.90，lng 113.70~114.65）
  5. 骑行时长 ∈ [60s, 86400s]
- 作业成功会上报 Hadoop 计数器（组名 `BikeClean`），供数据质量报告页读取

### dws（Spark SQL 聚合 + OD 补充，W2 → W3 初）
- 格式：Parquet（列式压缩）
- 共 8 张表：
  1. **station_hour** — 站点 × 小时租还量（稀疏，仅有行程的小时）
     - `station_id` (geohash 7) | `dt_hour` | `rentals` | `returns` | `net_flow`
     - **net_flow = rentals − returns（正值=净流出，负值=净流入）**
  2. **station_hour_dense** — 站点 × 小时稠密表（补零，供成员2 lag 特征工程）
     - 5000 站点 × **1976 小时完整观测窗口** = **9,880,000 行**（末日截断到 07:00，避免把未观测时段误补零污染 lag 特征），`repartition(80)` 输出
     - ⚠️ 仅存 HDFS，不进 MySQL（小时级接口未约定）
  3. **station_info** — 热点站点信息
     - `station_id` | `lat`（geohash 反解中心纬度）| `lng` | `total_trips`
     - 仅保留 TOP_N=5000 或累计行程 ≥ 200 的网格
  4. **hotspot_stations** — 热点站点排名（与 station_info 同口径）
  5. **calendar** — 日历维度
     - `date` | `weekday` | `is_weekend` | `is_holiday` | `season`
  6. **od_flow** — OD 流向 Top 500（供 /api/od/top）
     - `from_station` | `to_station` | `trip_count` | `distance_km`
     - distance_km 为两 geohash 中心 haversine 距离
  7. **weather_hour** — 逐小时天气（W3 补充，供成员2 特征 join 与天气展示）
     - `dt_hour` | `temp` | `humidity` | `precipitation` | `wind` | `weather_code` | `weather_level`
     - 1,976 小时完整观测窗口，与 station_hour_dense 严格对齐；已同步导出 MySQL
  8. **station_edge** — 全量有向 OD 边（供 `ml/community_detection.py` 建关系网做社区发现，成员1 W4 产出）
     - `from_station` | `to_station` | `trip_count`
     - 约 185 万对，两端点均属 Top 5000；由 `agg_od_flow.py` 与 od_flow 同批写出（只存 HDFS）

### model（W3/W4）
- `model/gbt_rentals/` — GBT 租车量预测模型
- `model/gbt_returns/` — GBT 还车量预测模型
- `model/kmeans/` — 站点聚类模型

## 注意事项

1. **output 目录禁止预置**：MapReduce 输出目录不能预先存在，否则作业立即报错。`run_clean.sh` 已在开头自动 `hdfs dfs -rm -r -f "$OUT"`，但手动跑作业时也需留意。
2. **副本数=1 必须在作业启动前已生效**：`hdfs-site.xml` 的 `dfs.replication=1` 已配置并验证。
3. **Pilot vs Full**：先用 2 天数据（`orders_20210412.csv` + `orders_20210413.csv`）在 `dwd_pilot` / `dws_pilot` 端到端验证，确认无误后再跑全量 82 天。
