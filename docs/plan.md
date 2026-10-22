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
| 站点聚类 | 将全部站点按时空需求模式聚成 K 类（如通勤居住型、商务办公型、枢纽型） |
| 调度推荐 | 根据预测缺口与当前库存，输出调度清单：`{起点站, 终点站, 调运数量}` |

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
                                                    │  ③ 聚类: KMeans          │
                                                    │  ④ 调度推荐计算           │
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
│   └── 调度清单生成 + 地图路线弧线展示
├── 站点与流向分析模块
│   ├── 站点详情页（单站历史租还趋势、预测、簇画像、容量负荷）
│   └── OD 流向分析（Top10 骑行线路弧线图/桑基图）
├── 数据质量报告模块
│   ├── 清洗前后条数对比、剔除率统计
│   └── 各清洗规则命中明细
└── 模型与聚类分析模块
    ├── 站点聚类地图（KMeans 分簇着色）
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
| 线性回归 LR | 可解释基线 |
| 随机森林 RF | 非线性，输出特征重要度 |
| GBT | 主推模型，预期效果最优 |

- 调参：`CrossValidator` / `TrainValidationSplit` + ParamGrid
- 评估指标：**RMSE、MAE、R²**
- 模型持久化：`model.save()` 到 HDFS

### 5.2 站点聚类（KMeans）

- 聚类特征：站点经纬度 + 24 小时需求分布向量（归一化）+ 净流出率
- 选 K：肘部法 + 轮廓系数
- 输出簇画像："早出晚归通勤居住区"、"早进晚出商务区"、"全天均衡枢纽站"

### 5.3 调度推荐

```
Step1 缺口计算：gap(s) = 预测租出量 − 预测还入量 + 安全库存 − 当前库存
        gap > +阈值  → 缺车（需补入）
        gap < −阈值  → 富余（可调出）
Step2 配对：在同簇/相邻簇内，将富余站与缺口站按
        得分 = 缺口量 / (1 + 站点间欧氏距离)   贪心匹配
Step3 输出调度清单：from_station, to_station, 数量 = min(|富余|, |缺口|)
```

- 评估指标：**缺口覆盖率**、**缺口消解率**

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

**W3/W4 结果表（成员2 写入）**

**⑦ `predict_result` 预测结果表（长表）**

| 字段 | 类型 | 说明 |
|------|------|------|
| `station_id` / `dt_hour` / `model` / `target` | 联合 PK | model ∈ lr/rf/gbt；**target ∈ rentals/returns，每行一个目标** |
| `pred_value` / `actual_value` | int | 预测值 / 真实值（测试集回填） |

> 后端读此表需按 `station_id+dt_hour+model` pivot 成宽表再返给前端（见 api_contract.md §5）。

**⑧ `model_eval` 模型评估表**：`(model, target)` 联合 PK、`rmse`、`mae`、`r2`、`train_seconds`（共 3 模型 × 2 target = 6 行）

**⑨ `cluster_result` 聚类结果表**：`station_id` PK、`cluster_id`、`cluster_label`

**⑩ `rebalance_plan` 调度清单表（无主键）**：`plan_date`、`from_station`、`to_station`、`bike_num`、`gap`、`distance_km`

---

## 7. 接口与页面

### 7.1 REST API（Flask）

| 方法 | 路径 | 功能 |
|------|------|------|
| GET | `/api/stations` | 站点列表（坐标、簇、容量） |
| GET | `/api/overview` | 总览指标 |
| GET | `/api/heatmap?hour=8&date=2021-06-15` | 指定日期指定小时各站需求量 |
| GET | `/api/trend?granularity=day\|week\|month` | 需求趋势 |
| GET | `/api/predict?station_id=&model=gbt` | 预测 vs 真实曲线 |
| GET | `/api/model/eval` | 三模型指标对比 |
| GET | `/api/cluster` | 聚类结果 + 簇画像 |
| GET | `/api/rebalance?date=` | 当日调度清单 |
| GET | `/api/station/detail?station_id=` | 单站详情（历史租还、预测、簇、负荷） |
| GET | `/api/od/top?limit=10` | Top 骑行线路 OD 流向 |
| GET | `/api/data/quality` | 数据质量报告（清洗统计） |

### 7.2 前端页面（Vue + ECharts）

| 页面 | 核心图表 |
|------|---------|
| 运营总览大屏 | 指标卡片 + 7日趋势折线图 + 工作日/周末占比饼图（原"会员/单次"因数据缺失改为此） |
| 需求热力图 | 地图站点气泡 + 小时滑块播放 |
| 需求预测分析 | 站点选择器 + 预测 vs 真实曲线 + 模型切换 |
| 调度推荐 | 调度清单表格 + 地图上"调出→调入"弧线 |
| 站点详情 | 单站历史租还双折线 + 预测曲线 + 簇画像 + 容量负荷仪表盘 |
| OD 流向分析 | Top10 线路地图弧线图 + 桑基图 |
| 数据质量报告 | 清洗前后对比柱状图 + 各规则剔除率统计表 |
| 聚类分析 | 站点按簇着色地图 + 簇画像雷达图 |
| 模型评估 | 三模型 RMSE/MAE/R² 柱状对比 |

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
| 前端 | Vue + ECharts |
| 开发工具 | VS Code / IntelliJ IDEA |

---

## 9. 三人分工

### 成员1 — 数据工程

- 数据集下载与调研，输出数据字典
- MapReduce 清洗/统计作业
- Spark SQL 聚合：站点×小时表、日历表、天气表
- HDFS 目录规划、MySQL 建库建表、数据导入脚本
- **交付物**：清洗后数据集、聚合表、建表 SQL

### 成员2 — 算法

- 特征工程 Pipeline
- LR / RF / GBT 训练调参 + RMSE / MAE / R² 评估
- KMeans 聚类 + 簇画像标注
- 调度推荐算法实现与评估
- 模型保存到 HDFS、预测结果写入 MySQL
- **交付物**：Spark MLlib 代码、调参记录、评估报告、调度算法

### 成员3 — 系统开发

- Flask REST API（11 个接口）
- Vue + ECharts 页面开发（9 个页面：大屏、热力图、预测、调度、站点详情、OD 流向、数据质量、聚类、模型评估）
- 前后端联调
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
| W4 | 聚类 + 调度推荐 | KMeans 分簇；调度清单可生成；结果写入 MySQL |
| W5 | Web 系统 + 全链路联调 | Flask 接口全通；前端各页面完成；联调通过 |
| W6 | PPT + 答辩 | 项目 PPT、演示流程、代码仓库整理 |

---

## 11. 三人工作排期表

| 成员 | W1 环境与数据 | W2 清洗与聚合 | W3 预测模型 | W4 聚类与调度 | W5 系统联调 | W6 PPT与答辩 |
|------|--------------|--------------|------------|--------------|------------|-------------|
| 成员1（数据工程） | 下载深圳数据集；数据上传 HDFS | MapReduce 清洗作业；Spark SQL 聚合 station_hour、日历表；MySQL 建库建表 | 数据质量报告；导入脚本完善；天气表（已接入） | 聚类/预测/调度结果表入库支持；数据链路校验 | 修复数据问题；补数；部署文档 | PPT |
| 成员2（算法） | 验证 PySpark 环境；算法方案调研 | 数据探索分析（EDA）；特征体系设计；特征工程 Pipeline 开发 | LR/RF/GBT 训练调参；RMSE/MAE/R² 评估；基线对比 | KMeans 聚类与簇画像；调度算法实现与评估；模型存 HDFS、结果写 MySQL | 模型优化；指标复核；配合前端接口字段 | PPT |
| 成员3（系统开发） | 搭 Flask + Vue 项目骨架 | Flask 基础接口（mock 数据）；前端大屏框架；地图组件 | 热力图、趋势分析页面；数据看板接口联调；站点详情页 | 预测分析页面；调度推荐页面（表格+弧线）；聚类与模型评估页面；OD 流向与数据质量页面 | 全链路联调；bug 修复；演示流程编排 | PPT |

**说明**：

- W1 三人共同完成集群搭建（对应课程《Hadoop安装和部署》），随后各回各线并行开发
- 接口契约以第 7 节 API 设计为准，成员3 在成员2 出结果前先用 mock 数据开发页面，互不阻塞
