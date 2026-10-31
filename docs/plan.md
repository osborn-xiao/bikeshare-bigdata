# 基于Spark的共享单车需求预测与站点调度推荐系统

> 课程：《大数据技术》综合案例实践
> 团队规模：3 人

---

## 1. 项目功能概述

用共享单车海量骑行记录，**预测每个站点未来时段的租车/还车需求，并自动生成站点间的车辆调度建议**，通过 Web 大屏可视化呈现。

系统包含三个核心问题：

| 问题 | 说明 |
|------|------|
| 需求预测 | 给定站点 s 和未来小时 t，预测该站点在 t 时刻的租车量与还车量 |
| 站点分区 | 两种视角划分站点：① 按时空需求模式聚成 K 类（通勤居住型、商务办公型、枢纽型）② 按 OD 骑行流向建图做社区发现，并在同一张图上对比两种分区的模块度 |
| 调度推荐 | 根据预测缺口与当前库存输出调度清单 `{起点站, 终点站, 调运数量}`：就近贪心（基线）与最小费用流全局最优两套方案，并排对比缺口覆盖率与总里程 |

---

## 2. 系统架构

```
┌──────────────────┐   ┌───────────────────────┐   ┌─────────────────────────┐
│  数据源           │   │  ETL / 清洗            │   │  分布式存储              │
│ 深圳政府开放平台   │──▶│ MapReduce 清洗去重     │──▶│ HDFS                    │
│ 共享单车骑行订单   │   │ + Spark SQL 聚合       │   │  /input 原始行程CSV      │
│ (单数据源，§4.1)  │   │                       │   │  /dwd   清洗明细         │
│                  │   │                       │   │  /dws   聚合表(Parquet)  │
└──────────────────┘   └───────────────────────┘   └───────────┬─────────────┘
                                                                │ Spark读取
                                                    ┌───────────▼─────────────┐
                                                    │  Spark 计算层            │
                                                    │  ① 特征工程 (Spark SQL)  │
                                                    │  ② 预测: LR / RF / GBT   │
                                                    │  ③ 分区: KMeans/Louvain │
                                                    │  ④ 调度:贪心/最小费用流 │
                                                    └───────────┬─────────────┘
                                                                │ 写入
                                                    ┌───────────▼─────────────┐
                                                    │  MySQL 结果库            │
                                                    │  站点表/预测表/调度表/    │
                                                    │  聚类表/评估表            │
                                                    └───────────┬─────────────┘
                                                                │ JDBC读取
                                                    ┌───────────▼─────────────┐
                                                    │  Flask REST API          │
                                                    └───────────┬─────────────┘
                                                                │ HTTP/JSON
                                                    ┌───────────▼─────────────┐
                                                    │  Vue + ECharts 前端      │
                                                    │  大屏/热力图/预测曲线/    │
                                                    │  调度清单/聚类地图        │
                                                    └─────────────────────────┘
```

---

## 3. 功能模块

```
共享单车需求预测与调度系统
├── 运营总览大屏
│   ├── 总量指标（总行程数、活跃站点数、峰值时段）
│   ├── 需求热力图（地图 + 小时滑块播放）
│   └── 趋势分析（日/周/月，工作日 vs 周末）
├── 需求预测模块
│   ├── 站点级小时需求预测曲线（预测 vs 真实对比）
│   └── 多模型切换（LR / RF / GBT）
├── 调度推荐模块
│   ├── 缺口站点 / 富余站点识别
│   ├── 两套方案：就近贪心 vs 最小费用流全局最优
│   └── 调度清单生成 + 地图路线弧线展示 + 方案并排对比
├── 站点与流向分析模块
│   ├── 站点详情页（单站历史租还趋势、预测、簇画像、容量负荷）
│   └── OD 流向分析（Top10 骑行线路弧线图/桑基图）
├── 数据质量报告模块
│   ├── 清洗前后条数对比、剔除率统计
│   └── 各清洗规则命中明细
└── 模型与聚类分析模块
    ├── 站点分区地图（图层切换：地理聚类 / 骑行社区）
    ├── 两种分区的模块度与社区内流量占比对比
    ├── 簇画像雷达图（各簇时段需求模式）
    └── 模型评估对比（RMSE / MAE / R²）
```

---

## 4. 数据方案

### 4.1 数据集

| 数据集 | 内容 | 来源 | 规模 |
|--------|------|------|------|
| 深圳共享单车骑行订单（实际使用） | 逐条行程：起止时间、起止经纬度、用户ID（脱敏） | 深圳政府数据开放平台（接口 29200_00403627） | **原始 129,003,055 行 / 15.4 GB，清洗后 126,648,608 行** |
| ~~深圳政府公共自行车数据~~ | ~~站点信息 + 逐小时借还记录~~ | 调研后未采用（无稳定公开接口） | — |
| 深圳天气数据（W3 已接入） | 逐小时气温、湿度、降水、风速、WMO 代码 | open-meteo 历史气象 API | 1,976 小时（与骑行观测窗口对齐） |

> ⚠️ **主数据源为骑行订单**；天气数据（open-meteo，W3 接入）仅作为预测辅助特征。早期方案中的"公共自行车数据"经调研无稳定获取渠道，已放弃。
> 详细字段与口径以 [data_dictionary.md](data_dictionary.md) 为准。

### 4.2 原始数据字段（实测 8 字段，与假想设计不同）

| 字段 | 类型 | 说明 |
|------|------|------|
| `START_TIME` / `END_TIME` | string | 起止时间（带 `.0` 毫秒后缀，解析需截断） |
| `START_LAT` / `START_LNG` | double | 起点坐标（GCJ-02） |
| `END_LAT` / `END_LNG` | double | 终点坐标 |
| `USER_ID` | string | 用户 ID（已脱敏，仅用于去重键） |
| `COM_ID` | string | 运营公司 ID（**实测基本全空，不可用**） |

> ⚠️ 原始数据**没有** trip_id / ride_type / start_station / end_station / member_type 字段：
> - 无站点字段 → 用 geohash7 生成虚拟站点（见 data_dictionary.md §四）
> - 无 member_type → 前端"会员/单次占比饼图"已改为"工作日/周末占比"
> - 去重键 = `USER_ID + START_TIME`

### 4.3 清洗规则（MapReduce 实测，计数器组名 `BikeClean`）

| # | 规则（计数器名） | 实测剔除 |
|---|---|---|
| 1 | 跳过表头（`skip_header`） | 82 |
| 2 | 字段数必须为 8（`malformed_field_count`） | 0 |
| 3 | USER_ID 非空（`missing_user_id`） | 0 |
| 4 | 坐标可解析（`coord_parse_error`） | 0 |
| 5 | 起终点坐标在深圳市范围 lat 22.40~22.90 / lng 113.70~114.65（`coord_out_of_range`） | 121,130 |
| 6 | 时间可解析（`time_parse_error`） | 0 |
| 7 | 骑行时长 ∈ [60s, 86400s]（`duration_out_of_range`） | 1,747,070 |
| 8 | 按 `USER_ID + START_TIME` 去重（`duplicate_trip`，最终去重数，不拆分 combiner+reducer） | 486,165 |

保留 **126,648,608** 行，保留率 **98.18%**。详见 [data_quality_report.md](data_quality_report.md)。

### 4.4 聚合层（Spark SQL，均已产出）

- **`station_hour` 站点×小时表（稀疏，8,685,665 行）**：`station_id, dt_hour, rentals, returns, net_flow`
  - rentals = 该小时从本站出发的行程数；returns = 到达本站的行程数
  - **net_flow = rentals − returns（正值=净流出）**
  - ⚠️ 只含"有行程的站点×小时"，不能直接做 lag 特征
- **`station_hour_dense` 稠密补零表（9,880,000 行，仅 HDFS）**：5000 站点 × 1976 小时完整观测窗口补零（末日截断到 07:00，避免未观测时段误补零），供成员2 lag_1h/24h/168h 特征工程
- **`station_info` 站点信息表（5,000 行）**：geohash7 热点 Top 5000 + 中心坐标 + 累计行程数
- **`hotspot_stations` 热点排名表（5,000 行）**
- **`calendar` 日历表（83 行）**：`date, weekday, is_weekend, is_holiday, season`（weekday：1=周日…7=周六）
- **`od_flow` OD 流向表（Top 500 行）**：`from_station, to_station, trip_count, distance_km`（haversine）
- **`weather_hour` 天气表（1,976 行）**：`dt_hour, temp, humidity, precipitation, wind, weather_code, weather_level`（open-meteo 单点 22.5431/114.0579，Asia/Shanghai 本地时间；weather_level：0晴/1多云阴雾/2雨/3大雨雷暴）

### 4.5 特征工程

| 特征组 | 特征 |
|--------|------|
| 时间特征 | hour, dayofweek, month, is_weekend, is_holiday, season |
| 滞后特征 | lag_1h, lag_24h（昨天同时段）, lag_168h（上周同时段） |
| 滑动统计 | ma_3h, ma_24h |
| 天气特征 | temp, humidity, precipitation, wind, weather_level（全市单点，作全局控制变量） |
| 站点特征 | cluster_id（KMeans 结果）, 站点历史平均需求 |
| 标签 | rentals（租车量）、returns（还车量） |

---

## 5. 算法设计

### 5.1 需求预测

| 模型 | 说明 |
|------|------|
| 线性回归 LR | 可解释基线；**实测测试集 RMSE/R² 两个目标均最优，定为默认展示模型** |
| 随机森林 RF | 非线性，输出特征重要度 |
| GBT | 非线性基线；实测略逊于 LR（租车 MAE 略低） |

- 调参：`CrossValidator` / `TrainValidationSplit` + ParamGrid
- 评估指标：**RMSE、MAE、R²**
- 训练/测试切分：按时间切分，测试集固定 **2021-06-24 ~ 2021-06-30**（7 个完整自然日 × 24h = 168 小时；2021-07-01 仅 00~07 时，不完整，不进测试集）
- 结果入库：`predict_result`（**长表**，`target=rentals / returns` 各占一行）、`model_eval`（3 模型 × 2 target = 6 行）
- 模型持久化：`model.save()` 到 HDFS

### 5.2 站点分区（两种视角）

**① 地理聚类（KMeans，基线）**

- 聚类特征：站点经纬度 + 24 小时需求分布向量（归一化）+ 净流出率
- 选 K：肘部法 + 轮廓系数
- 输出簇画像："早出晚归通勤居住区"、"早进晚出商务区"、"全天均衡枢纽站"
- 结果写 `cluster_result` 并回填 `station_info.cluster_id / cluster_label`

**② 骑行网络社区（Louvain）**

- 输入：`etl/spark/agg_od_flow.py` 产出的 HDFS `/dws/station_edge`（全量有向 OD 边，约 185 万对，两端点均属 Top 5000）
- 构图：聚合为无向加权图，权重 `w(a,b) = trips(a→b) + trips(b→a)`，去掉自环与权重过低的边（默认权重 < 3 丢弃）
- 划分：Louvain 最大化模块度，输出社区标签
- 结果写 `station_community`；分区质量写 `community_eval`

**③ 两种视角的对比**

同一张 OD 图上分别计算两种划分的**模块度**与**社区内骑行量占比**，量化「按地理位置分区」与「按骑行关系分区」的差异，用于解释「地理相邻但互不往来」和「地理相距但骑行强关联」两类站点。

### 5.3 调度推荐（两套方案）

缺口定义（两套方案共用，保证可比）：

```
gap(s) = 预测租出量(s) − 预测还入量(s)     # 当日聚合，正值=缺车
gap > +阈值  → 缺车站（需补入）
gap < −阈值  → 富余站（可调出）
|gap| ≤ 阈值 → 正常波动，不参与调度（阈值默认 5 辆，脚本参数 --threshold 可调）
```

**① 就近贪心（基线，`plan_type = greedy`）**

```
Step1 缺车站按缺口大小降序排队
Step2 每个缺车站只在最大调运距离（默认 3 km）内，按距离从近到远找仍有余量的富余站，依次取车
Step3 输出：from_station, to_station, 数量 = min(剩余缺口, 该富余站余量)
```

**② 全局最优（最小费用流，`plan_type = optimal`）**

```
Step1 建图：超级源 S → 每个富余站（容量=可调出量，代价 0）
            每个缺车站 → 超级汇 T（容量=缺口，代价 0）
            富余站 → 缺车站（容量=min(富余, 缺口)，代价=距离里程）
Step2 解最小费用最大流：在保证缺口覆盖量最大的前提下，使总调运里程最小
Step3 超出最大调运距离（默认 3 km）的配对不建边，其缺口计为未覆盖
Step4 输出调运明细，并统计 缺口总量 / 已覆盖缺口 / 覆盖率 / 调度单数 / 总里程
```

- 求解器：`networkx.max_flow_min_cost`（先求最大流保证覆盖量最大，再在其中取费用最小；站点规模 5000、边数万级，单机秒级完成）
- 两套方案共用同一份 `gap` 向量与同一个富余池、同一个 3 km 上限，差异只体现在**调运分配方式**；实际调运量可以不同（就近配对可能用不满富余池），所以对比必须看覆盖率与总里程，不能只比调度单数
- 评估指标：**缺口覆盖率**、**总调度里程**、**调度单数**，写入 `rebalance_eval` 供前端并排对比

### 5.4 MapReduce 作业

已实现：清洗 + 去重作业（`mapper_clean.py` + `combiner_dedup.py` + `reducer_dedup.py`），清洗/去重全程计数器上报（组名 `BikeClean`，规则明细见 §4.3），输出去重后明细写入 HDFS `/dwd` 供 Spark 聚合使用。

---

## 6. 数据库设计（MySQL）

库名：`bikesched`（账号 `bike` / `bike123456` @ localhost:3306）。
权威定义见 [sql/create_tables.sql](../sql/create_tables.sql)；以下为对齐后的实际结构。

**已入库（成员1，W2/W3 初）**

**① `station_hour` 站点×小时租还量（核心表，8,685,665 行）**

| 字段 | 类型 | 说明 |
|------|------|------|
| `station_id` | varchar(16) PK | geohash7 虚拟站点 |
| `dt_hour` | datetime PK | 小时时间片 |
| `rentals` / `returns` | int | 租出 / 还回量 |
| `net_flow` | int | **rentals − returns（正值=净流出）** |

**② `station_info` 站点信息表（5,000 行）**：`station_id` PK、`name`、`lat`/`lng`、`cluster_id`、`cluster_label`、`capacity`（后三者 W4 回填，当前 NULL）、`total_trips`

**③ `hotspot_stations` 热点排名表（5,000 行）**：`station_id` PK、`trips`

**④ `calendar` 日历维度表（83 行）**：`date` PK、`weekday`（1=周日…7=周六）、`is_weekend`、`is_holiday`、`season`

**⑤ `clean_stat` 清洗统计表**：`rule_name` PK、`hit_count`、`remain_count`（供 /api/data/quality 直接读取）

**⑥ `od_flow` OD 流向表（Top 500 行）**：`(from_station, to_station)` PK、`trip_count`、`distance_km`

**⑥b `weather_hour` 天气表（W3 补充，1,976 行）**：`dt_hour` PK、`temp`、`humidity`、`precipitation`、`wind`、`weather_code`、`weather_level`

**W3/W4 结果表**

**⑦ `predict_result` 预测结果表（长表，成员2 写入）**

| 字段 | 类型 | 说明 |
|------|------|------|
| `station_id` / `dt_hour` / `model` / `target` | 联合 PK | model ∈ lr/rf/gbt；**target ∈ rentals/returns，每行一个目标** |
| `pred_value` / `actual_value` | int | 预测值 / 真实值（测试集回填） |

> 后端读此表需按 `station_id+dt_hour+model` pivot 成宽表再返给前端（见 api_contract.md §5）。

**⑧ `model_eval` 模型评估表（成员2 写入）**：`(model, target)` 联合 PK、`rmse`、`mae`、`r2`、`train_seconds`（共 3 模型 × 2 target = 6 行）

**⑨ `cluster_result` 地理聚类结果表（KMeans，成员2 写入）**：`station_id` PK、`cluster_id`、`cluster_label`

**⑨b `station_community` 骑行社区表（Louvain，成员1 写入）**：`station_id` PK、`community_id`、`community_label`；与 `cluster_result` 互为对照图层，同一个 `station_id` 在两表中各有一行，编号体系互不通用；`community_id = -1` / `community_label = "孤立站点"` 表示该站不在关系网内（无有效骑行边），前端单独标注

**⑨c `community_eval` 分区质量对比表（成员1 写入）**：`method` PK（`geo` / `flow`）、`community_count`、`modularity`（同一张 OD 图上的模块度）、`intra_flow_ratio`（社区内部骑行量占比）、`station_count`；共 2 行，供前端并排展示两种划分的质量（`flow` 行已入库，`geo` 行待 `cluster_result` 产出后重跑补齐）

**⑩ `rebalance_plan` 调度清单表（两套方案并存，成员1 写入）**：`(plan_date, plan_type, from_station, to_station)` 联合 PK、`plan_type`（`greedy` 就近贪心 / `optimal` 最小费用流）、`bike_num`、`gap`、`distance_km`

**⑩b `rebalance_eval` 调度方案对比表（成员1 写入）**：`(plan_date, plan_type)` 联合 PK、`gap_total`、`gap_covered`、`coverage_rate`、`total_orders`、`total_bikes`、`total_distance_km`；供 `/api/rebalance` 直接读出贪心 vs 最优的并排指标

---

## 7. 接口与页面

### 7.1 REST API（Flask）

| 方法 | 路径 | 功能 | 数据来源（负责人） |
|------|------|------|-------------------|
| GET | `/api/stations` | 站点列表（坐标、簇、容量） | `station_info`（成员1 已入库；`cluster_*` 由成员2 回填） |
| GET | `/api/overview` | 总览指标 | `station_hour` / `clean_stat`（成员1 已入库） |
| GET | `/api/heatmap?hour=8&date=2021-06-15` | 指定日期指定小时各站需求量 | `station_hour`（成员1 已入库） |
| GET | `/api/trend?granularity=day\|week\|month` | 需求趋势 | `station_hour`（成员1 已入库） |
| GET | `/api/predict?station_id=&model=lr` | 预测 vs 真实曲线（默认 `model=lr`） | `predict_result`（成员2） |
| GET | `/api/model/eval` | 三模型指标对比 | `model_eval`（成员2） |
| GET | `/api/cluster?method=geo\|flow` | 站点分区：`geo` 读 `cluster_result`（KMeans）/ `flow` 读 `station_community`（Louvain），附模块度与社区内流量占比 | `geo` → 成员2；`flow` + `community_eval` → **成员1（flow 已入库，可直接联调）** |
| GET | `/api/rebalance?date=&plan_type=greedy\|optimal` | 当日调度清单：两套方案 + 并排对比指标 | **成员1**（`ml/rebalance_optimal.py` 一次写两套方案；2021-06-30 真实数据已入库） |
| GET | `/api/station/detail?station_id=` | 单站详情（历史租还、预测、簇、负荷） | `station_info` / `station_hour`（成员1）+ `predict_result`（成员2） |
| GET | `/api/od/top?limit=10` | Top 骑行线路 OD 流向 | `od_flow`（成员1 已入库） |
| GET | `/api/data/quality` | 数据质量报告（清洗统计） | `clean_stat`（成员1 已入库） |
| GET | `/api/search?q=&type=hour\|od` | **W6 增强 F2**：ES 关键词检索（模糊/高亮/分页/时间词） | **成员1 整项**（ES 部署/同步/接口/页面）**待实现**，契约 api_contract §12 |
| GET | `/api/station/diagnose?station_id=&date=&model=lr` | **W6 增强 F4**：单站即时诊断（24h 曲线 + 缺口结论 + 调车建议） | **成员3 整项**（SQL 直查，口径见契约 §13）**待实现** |
| GET | `/api/station/similar?station_id=&top=10` | **W6 增强 F1**：GNN 相似站点 Top10 | **成员2 整项**（`station_similar`）**待实现**，契约 §14 |
| GET | `/api/cluster?method=embedding` | **W6 增强 F1**：嵌入散点第三图层 | **成员2 整项**（`station_embedding_2d`）**待实现**，契约 §14 |
| GET | `/api/model/analysis` | **W6 增强 F5**：特征重要性 + 分时段误差 | **成员2 整项**（`model_importance` / `model_error`）**待实现**，契约 §15 |

> 成员3 实现后端时按 `api_contract.md` 的「数据限制与口径约定」「展示名约定」处理：`predict_result` 长表 pivot 成宽表、`total_trips` 与 trend 口径差、`cluster_*` 为空时的兜底、`community_id = -1` 孤立站点、站点展示名（`display_name`）、mock 约定。

### 7.2 前端页面（Vue + ECharts）

| 页面 | 核心图表 |
|------|---------|
| 运营总览大屏 | 指标卡片 + 7日趋势折线图 + 工作日/周末占比饼图（原"会员/单次"因数据缺失改为此） |
| 需求热力图 | 地图站点气泡 + 小时滑块播放 |
| 需求预测分析 | 站点选择器 + 预测 vs 真实曲线 + 模型切换 |
| 调度推荐 | **方案切换（贪心 / 优化）** + 调度清单表格 + 地图"调出→调入"弧线 + **两方案并排对比条形图（调度单数 / 总里程 / 缺口覆盖率，标出缺口消解率提升）** |
| 站点详情 | 单站历史租还双折线 + 预测曲线 + 簇画像 + 容量负荷仪表盘 |
| OD 流向分析 | Top10 线路地图弧线图 + 桑基图 |
| 数据质量报告 | 清洗前后对比柱状图 + 各规则剔除率统计表 |
| 聚类分析 | **图层切换（按地理位置分区 / 按骑行关系分区）** + 站点分簇着色地图 + 两种划分的模块度与社区内流量占比对比 |
| 模型评估 | 三模型 RMSE/MAE/R² 柱状对比 |

> 9 个页面均由成员3 实现。其中两处新增交互：①「调度推荐」页的**"优化版调度"方案切换**与贪心 / 优化并排对比；②「聚类分析」页的**"地理 / 骑行关系"图层切换**。所需数据由成员1 提供（见 §7.1），全部真实结果已入库联调通过。
> 站点展示名按 `api_contract.md` 的「展示名约定」生成：列表 / 地图用 `热点站点 0001`，聚类页用 `通勤居住区-03`，调度页用 `缺口站 A012` / `富余站 B007`；`station_id`（geohash）只放 tooltip 与详情页技术信息栏，不作为用户可见主名。

**W6 增强新增界面（不改动以上 9 个页面现有功能；方案与分工详见 [enhancement_plan.md](enhancement_plan.md)，一个功能整项归一人）**：

| 位置 | 新增内容 | 对应功能 | 负责 |
|------|---------|---------|------|
| 第 10 个页面「数据检索」 | 关键词搜索 + 高亮 + 分页（F2） | 契约 §12 | 成员1 整项 |
| 站点详情页 | 「即时诊断」卡片（F4）/「相似站点」卡片（F1） | 契约 §13 / §14 | 成员3（诊断）/ 成员2（相似） |
| 聚类分析页 | 第三个图层「嵌入视图」散点（F1）/ 簇 AI 画像标签（F3） | 契约 §14 / §7 扩展 | 成员2（嵌入）/ 成员3（AI 标签） |
| 模型评估页 | 特征重要性 Top15 + 分时段误差两张图（F5） | 契约 §15 | 成员2 整项 |

---

## 8. 技术选型

| 项目 | 技术 |
|------|------|
| 数据集 | 深圳政府数据开放平台·共享单车骑行订单（单数据源，见 §4.1） |
| 操作系统 | Ubuntu（虚拟机） |
| 分布式文件系统 | Hadoop HDFS |
| ETL | MapReduce（清洗/统计） + Spark SQL（聚合） |
| 分布式计算 | Spark SQL + Spark MLlib |
| 编程语言 | Python（PySpark） |
| 关系数据库 | MySQL |
| 后端 | Flask（Python） |
| 搜索引擎 | Elasticsearch 8.x + IK 分词（W6 增强 F2） |
| 图学习 | PyTorch Geometric（GCN；降级 Node2Vec）（W6 增强 F1） |
| LLM | OpenAI 兼容接口 + 规则模板兜底（W6 增强 F3） |
| 前端 | Vue + ECharts |
| 开发工具 | VS Code / IntelliJ IDEA |

---

## 9. 三人分工

### 成员1 — 数据工程

- 数据集下载与调研，输出数据字典
- MapReduce 清洗/统计作业
- Spark SQL 聚合：站点×小时表、日历表、天气表、OD 全量边表（`/dws/station_edge`）
- HDFS 目录规划、MySQL 建库建表、数据导入脚本
- **站点网络分区**：在 OD 骑行图上做 Louvain 社区发现，输出 `station_community` / `community_eval`
- **两套调度方案**：就近贪心（基线）与最小费用流全局最优，输出 `rebalance_plan` / `rebalance_eval`
- **W6 增强（见 [enhancement_plan.md](enhancement_plan.md)，一个功能整项归一人）**：F2 Elasticsearch 全栈（部署/索引/同步/接口/搜索页，主责）；W6 集成回归与合并仲裁、演示环境
- **交付物**：清洗后数据集、聚合表、建表/迁移 SQL、社区发现与两套调度脚本及结果

### 成员2 — 算法

- 特征工程 Pipeline
- LR / RF / GBT 训练调参 + RMSE / MAE / R² 评估
- KMeans 地理聚类 + 簇画像标注（写入 `cluster_result`，回填 `station_info.cluster_id / cluster_label`；`cluster_label` 用可读中文，如"通勤居住区"）
- 模型保存到 HDFS、预测结果写入 MySQL（`predict_result` / `model_eval`）
- **W6 增强（见 [enhancement_plan.md](enhancement_plan.md)，一个功能整项归一人）**：F1 GNN 整项（图构建 → GCN/Node2Vec → 相似度入库 → 接口 → 前端卡片/图层）+ F5 特征扩展与误差分析整项（特征/重训/建表导入/接口/两张图/归因文档），均主责
- **交付物**：Spark MLlib 代码、调参记录、评估报告

### 成员3 — 系统开发

- Flask REST API（11 个接口）
- Vue + ECharts 页面开发（9 个页面：大屏、热力图、预测、调度、站点详情、OD 流向、数据质量、聚类、模型评估）
- 前后端联调；站点展示名按「展示名约定」生成（列表 `热点站点 0001`、聚类 `标签-序号`、调度 `缺口站 A012` / `富余站 B007`），不把 geohash 直接当主名
- **W6 增强（见 [enhancement_plan.md](enhancement_plan.md)，一个功能整项归一人）**：F4 站点即时诊断整项（SQL 口径/接口/诊断卡片）+ F3 LLM 簇画像整项（脚本/入库/接口字段/展示）——契约见 api_contract §12~§15
- **交付物**：可运行的 Web 系统

### 三人共同

- Hadoop + Spark 集群搭建（第1周）
- 答辩 PPT（第6周）

---

## 10. 开发计划（共 6 周，最后一周做 PPT）

| 周次 | 里程碑 | 产出 |
|------|--------|------|
| W1 | 环境搭建 + 数据就绪 | Hadoop/Spark 集群跑通；原始数据入 HDFS |
| W2 | 清洗与聚合完成 | station_hour 表生成；数据质量报告 |
| W3 | 特征工程 + 预测模型 | LR/RF/GBT 训练调参完成；RMSE/MAE/R² 出数 |
| W4 | 站点分区 + 调度推荐 | 地理聚类与骑行社区两种划分出图；贪心 / 最小费用流两套调度清单可生成；结果写入 MySQL |
| W5 | Web 系统 + 全链路联调 | Flask 接口全通；前端各页面完成；联调通过 |
| W6 | 五项功能增强 + PPT + 答辩 | GNN 相似站点 / ES 搜索 / LLM 簇画像 / 即时诊断 / 误差分析（详见 [enhancement_plan.md](enhancement_plan.md)）；项目 PPT、演示流程、代码仓库整理 |

---

## 11. 三人工作排期表

| 成员 | W1 环境与数据 | W2 清洗与聚合 | W3 预测模型 | W4 聚类与调度 | W5 系统联调 | W6 增强+PPT（11-01~11-07） |
|------|--------------|--------------|------------|--------------|------------|-------------|
| 成员1（数据工程） | 下载深圳数据集；数据上传 HDFS | MapReduce 清洗作业；Spark SQL 聚合 station_hour、日历表；MySQL 建库建表 | 数据质量报告；导入脚本完善；天气表（已接入） | 骑行社区发现（Louvain）与两套调度方案（贪心 / 最小费用流）实现并入库；结果表结构迁移；数据链路校验 | 修复数据问题；补数；部署文档 | F2 ES 全栈整项（部署/同步/接口/搜索页，主责）；W6 全量回归与合并仲裁；PPT 主笔 |
| 成员2（算法） | 验证 PySpark 环境；算法方案调研 | 数据探索分析（EDA）；特征体系设计；特征工程 Pipeline 开发 | LR/RF/GBT 训练调参；RMSE/MAE/R² 评估；基线对比 | KMeans 地理聚类与簇画像；预测结果 / 模型指标写 MySQL；模型存 HDFS | 模型优化；指标复核；配合前端接口字段 | F1 GNN 整项（图构建→GCN→相似度→接口→前端，主责）；F5 特征+误差整项（主责）；PPT |
| 成员3（系统开发） | 搭 Flask + Vue 项目骨架 | Flask 基础接口（mock 数据）；前端大屏框架；地图组件 | 热力图、趋势分析页面；数据看板接口联调；站点详情页 | 预测分析页面；调度推荐页面（"优化版调度"方案切换 + 清单表格 + 调运弧线 + 两方案并排对比）；聚类分析页面（地理 / 骑行关系图层切换 + 模块度对比）；模型评估页面；OD 流向与数据质量页面 | 全链路联调（含调度方案切换、聚类图层切换两处新交互）；bug 修复；演示流程编排 | F4 即时诊断整项（SQL/接口/卡片）；F3 LLM 簇画像整项（脚本/入库/接口/展示）；契约 §12~§15 落地微调；演示彩排；PPT |

**说明**：

- W1 三人共同完成集群搭建（对应课程《Hadoop安装和部署》），随后各回各线并行开发
- 接口契约以第 7 节 API 设计为准，成员3 在成员2 出结果前先用 mock 数据开发页面，互不阻塞
