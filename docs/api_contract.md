# Flask REST API 契约

> 成员3（后端 Flask + 前端 Vue）请先照此接口定义开发。
> 成员2（算法：预测 / KMeans）与成员1（数据工程：骑行社区 / 两套调度）在各自结果产出后按实际数据填充返回字段。
> 所有接口返回 JSON，`Content-Type: application/json`。
> 所有时间字段统一 ISO 8601：`2021-05-01T08:00:00`。

## 接口与数据负责人

| 接口 | 数据源表 | 数据提供方 |
|---|---|---|
| §1 `/api/stations` | `station_info` | 成员1 已入库；`cluster_id / cluster_label` 由成员2 回填 |
| §2 `/api/overview` | `station_hour` / `clean_stat` | 成员1 已入库 |
| §3 `/api/heatmap` | `station_hour` | 成员1 已入库 |
| §4 `/api/trend` | `station_hour` | 成员1 已入库 |
| §5 `/api/predict` | `predict_result` | 成员2 |
| §6 `/api/model/eval` | `model_eval` | 成员2 |
| §7 `/api/cluster?method=geo` | `cluster_result` | 成员2 |
| §7 `/api/cluster?method=flow` | `station_community` / `community_eval` | **成员1（已入库，可直接联调）** |
| §8 `/api/rebalance` | `rebalance_plan` / `rebalance_eval` | **成员1**（2021-06-30 真实数据已入库，默认 `model=lr`） |
| §9 `/api/station/detail` | `station_info` / `station_hour` + `predict_result` | 成员1 + 成员2 |
| §10 `/api/od/top` | `od_flow` | 成员1 已入库 |
| §11 `/api/data/quality` | `clean_stat` | 成员1 已入库 |
| §12 `/api/search`（W6 增强 F2，**已实现** 2026-11-01） | Elasticsearch `bikesched_station_hour` / `bikesched_od` / `bikesched_od_hour` | **成员1 整项**（ES 部署 / 同步 / 接口 / 页面） |
| §13 `/api/station/diagnose`（W6 增强 F4，待实现） | `predict_result` / `rebalance_plan` | **成员3 整项**（SQL 直查现有表，口径见本节注记） |
| §14 `/api/station/similar`、`/api/cluster?method=embedding`（W6 增强 F1，待实现） | `station_similar` / `station_embedding_2d` | **成员2 整项**（embedding / 入库 / 接口） |
| §15 `/api/model/analysis`（W6 增强 F5，待实现） | `model_importance` / `model_error` | **成员2 整项**（重训导出 / 建表导入 / 接口） |

## ⚠️ 数据限制与口径约定（成员3 必须先读）

以下是数据工程环节的硬限制，**mock 数据和接口返回必须遵守，否则前端展示会出现逻辑矛盾**：

| 限制项 | 说明 | 对前端的影响 |
|---|---|---|
| **无会员类型** | 原始数据 `COM_ID` 字段缺失率 ≈ 100%，清洗后只保留了行程与站点，**没有 member_type（会员/单次）字段** | plan.md 原定"会员/单次占比饼图"无法实现 → 建议改为 **工作日/周末占比** 或 **高峰/平峰时段占比** |
| **虚拟站点** | 站点由 geohash 7 位编码生成（≈150m 网格），不是真实车桩/行政站点；热点 Top 5000，坐标为网格中心 | 地图渲染按 geohash 中心打点即可，不要追求真实车桩位置；"capacity（车队容量）"字段为空，调度模块先用估算值或暂不展示 |
| **时间窗口** | 骑行数据 2021-04-10 00:00 → **2021-07-01 07:00**（末日仅采到 07:00，07:00~23:00 无行程） | 任何涉及"最近一天/末日"的接口要注意末天只有 7 小时数据 |
| **数据规模** | 清洗后总行程数 **126,648,608 行**（不是 1.38 亿）；站点 5000 个；OD 流向表只存 Top 500 | mock 数值请按这个量级编造，避免联调时前后端对不上 |
| **net_flow 方向** | `station_hour.net_flow = rentals - returns`（**正值=净流出，负值=净流入**），MySQL 表注释有误已修正 | 趋势接口 / 热力图展示净流向时注意方向别写反 |
| **total_trips 与 trend 口径差** | `overview.total_trips` = 清洗后全量行程 **126,648,608**；而 trend / heatmap / 站点类接口基于 `station_hour`（仅 Top 5000 热点站），其租出合计 **93,768,680**、还回合计 **91,299,888**（约覆盖全量的 74%） | 联调时 trend 日聚合总和 ≠ total_trips 是**预期现象**，不是 bug；如要一致，overview 可改读 station_hour 口径 |
| **W4 前 cluster 字段为空** | `station_info.cluster_id / cluster_label / capacity` 在 W4 聚类回填前均为 **NULL** | 前端对 null 要有兜底展示（如"未聚类"），不要假设必有值 |

---

## 展示名约定（站点怎么显示给用户）

站点是 geohash 虚拟网格，`station_id`（如 `ws10k2m`）只是技术标识，**不能直接作为用户可见主名**；`station_info.name` 目前为空（原始数据没有站名）。各页面按下表生成展示名：

| 场景 | 展示效果 | 生成规则 | 归属 |
|---|---|---|---|
| 站点列表 / 地图气泡 / 详情页标题 | `热点站点 0001` | 按 `total_trips` 全站降序排名，4 位补零；写入 `/api/stations` 的 `display_name` | 成员3 后端查询时生成，不存表 |
| 聚类页 / 社区页 | `通勤居住区-03`、`社区_07-12` | `cluster_label` / `community_label` + 簇内 `total_trips` 降序序号（2 位）；写入 `/api/cluster` 的 `station_clusters[].display_name` | 标签由成员2（KMeans）/ 成员1（Louvain）产出，成员3 拼序号 |
| 调度页 | `缺口站 A012`、`富余站 B007` | 缺口站按 `gap` 降序编 A001 起；富余站按缺口量绝对值降序编 B001 起；写入 `/api/rebalance` 的 `gap_list[].role_label` | 成员3 生成；`gap` 定义与调度脚本一致 |

- `station_id` 只出现在 tooltip / 详情页"技术信息"栏，与经纬度并列。
- 标签为空（成员2 聚类未完成）时统一显示 `未聚类`；`community_id = -1` 显示 `孤立站点`，不参与编号。
- 同一站点在不同页面展示名不同是**预期设计**；`display_name` 不是全局唯一 ID，不能跨页面复用。

---

## 统一响应包装

```json
{
  "code": 0,
  "msg": "ok",
  "data": { ... }
}
```

非 0 表示错误：`code != 0` 时 `msg` 为错误描述，`data` 可能为空。

---

## 1. 站点列表

`GET /api/stations`

**Query**：无

**Response.data**：数组，每个元素
```json
{
  "station_id": "28dfk0m",
  "display_name": "热点站点 0001",
  "lat": 22.6539,
  "lng": 114.0065,
  "cluster_id": 2,
  "cluster_label": "通勤居住区",
  "capacity": null,
  "total_trips": 12345
}
```

> `station_id` 为 7 位 geohash 字符串（本项目约定），不是 9 位示例占位符；**不要把它当用户可见主名**，主名用 `display_name`。
> `display_name` 由后端按 `total_trips` 全站降序实时生成：`"热点站点 " + LPAD(ROW_NUMBER() OVER (ORDER BY total_trips DESC, station_id ASC), 4, '0')`，不落库。
> `cluster_id` / `cluster_label` 在 W4 聚类回填前为 `null`；`capacity` 始终为 `null`（原始数据无车队容量），前端需兜底。

---

## 2. 运营总览

`GET /api/overview`

**Response.data**：
```json
{
  "total_trips": 126648608,
  "active_stations": 5000,
  "peak_hour": 8,
  "peak_trips": 187432,
  "date_range": ["2021-04-10", "2021-07-01"]
}
```

> `peak_trips` = 峰值小时全系统行程数（station_hour 按 dt_hour 汇总后取 max，~18 万量级；日均约 114 万，峰值小时约占 16%）。不要写成日总量级。`peak_hour` 为峰值所在小时（0-23，实测早高峰 8 时）。

---

## 3. 热力图

`GET /api/heatmap?hour=8&date=2021-06-15`

**Query**：
- `hour`：0-23（必填）
- `date`：具体日期（可选，默认取观测窗口内**该小时的日均租还总量**——即窗口内每天该小时的 rentals+returns 平均）

**Response.data**：数组，每个元素
```json
{
  "station_id": "28dfk0m",
  "lat": 22.6539,
  "lng": 114.0065,
  "demand": 1234
}
```

> - `demand` = rentals + returns，**单位是"辆次/小时"**。
> - **口径说明**：本表基于 `station_hour`（仅 Top 5000 热点站点），不是全市全量行程。
> - 如果传 `date`，展示那天指定小时的瞬时需求量；不传则展示典型小时（日均）。

---

## 4. 趋势分析

`GET /api/trend?granularity=day`

**Query**：`granularity` = day | week | month（可选，默认 day）

**Response.data**：数组
```json
[
  {"label": "2021-05-01", "rentals": 820000, "returns": 815000, "net_flow": 5000},
  ...
]
```

week 时 label 形如 `2021-W18`，month 形如 `2021-05`。

> ⚠️ **口径说明**：本接口从 `station_hour` 汇总，是**Top 5000 热点站点**的合计（约覆盖全量的 74%，93,768,680 / 126,648,608）。`api/overview.total_trips` 是清洗后全量行程数 126,648,608。两者不相等是预期现象，**不是 bug**。
> 如果要全市全量趋势，需要另行聚合 DWD 全量明细（当前未实现）。

---

## 5. 需求预测曲线

`GET /api/predict?station_id=28dfk0m&model=lr`

**Query**：`station_id`（必填）| `model` = lr | rf | gbt（可选，默认 **lr**——成员2 测试集上 LR 两个目标的 RMSE/R² 均最优，见 §6）

**Response.data**：
```json
{
  "station_id": "28dfk0m",
  "model": "lr",
  "predictions": [
    {"dt_hour": "2021-06-28T08:00:00", "pred_rentals": 123, "pred_returns": 98, "actual_rentals": 118, "actual_returns": 102},
    {"dt_hour": "2021-06-28T09:00:00", "pred_rentals": 87, "pred_returns": 105, "actual_rentals": 91, "actual_returns": 110},
    ...
  ]
}
```

predictions 覆盖**测试集最近 7 天 × 24 小时**。⚠️ **时间边界注意**：最后一个完整自然日是 2021-06-30，2021-07-01 只有 00:00~07:00 共 8 小时观测数据。因此测试集应限定在 `2021-06-24 ~ 2021-06-30`（7 个完整日），**不要把末日不完整数据混入测试集**。实际覆盖小时数 = 7 × 24 = 168 小时（不是 7 × 24 + 8 = 176）。actual 仅测试集回填，未来日期 actual 为 null。

> ⚠️ **存储结构注意**：MySQL `predict_result` 是**长表**（每行一个 target：`station_id, dt_hour, model, target(rentals|returns), pred_value, actual_value`）。后端需按 `station_id+dt_hour+model` **pivot 成宽表**后再返回本接口结构。

---

## 6. 模型评估对比

`GET /api/model/eval`

**Response.data**：数组（每模型 × 每 target 一条，共 3 模型 × 2 target = 6 条）。下方为**已入库的真实指标**（2021-06-24~06-30 测试集，滚动一步回测）：
```json
[
  {"model": "lr",  "target": "rentals", "rmse": 6.7204, "mae": 3.4322, "r2": 0.7677},
  {"model": "lr",  "target": "returns", "rmse": 6.4586, "mae": 3.1937, "r2": 0.8010},
  {"model": "rf",  "target": "rentals", "rmse": 7.3551, "mae": 3.4673, "r2": 0.7217},
  {"model": "rf",  "target": "returns", "rmse": 7.3004, "mae": 3.2973, "r2": 0.7457},
  {"model": "gbt", "target": "rentals", "rmse": 7.1532, "mae": 3.4050, "r2": 0.7368},
  {"model": "gbt", "target": "returns", "rmse": 7.2406, "mae": 3.2715, "r2": 0.7499}
]
```

与 MySQL `model_eval` 表一一对应（主键 `model + target`，另有 `train_seconds` 字段可选返回）。前端按 `target` 分组展示。

---

## 7. 聚类结果

`GET /api/cluster?method=geo`

**Query**：`method`（可选，默认 `geo`）

| 取值 | 数据来源 | 含义 |
|---|---|---|
| `geo` | `cluster_result` | KMeans 按「经纬度 + 24 小时需求分布 + 净流出率」划分的**地理簇** |
| `flow` | `station_community` | 按 OD 骑行流向建图做社区发现得到的**骑行社区** |

**数据提供方**：`geo` → 成员2（KMeans）；`flow` 及模块度 / 社区内流量占比 → **成员1**（Louvain，`ml/community_detection.py` 产出，已入库可联调）。

> ⚠️ `station_community` 中 `community_id = -1`（`community_label = "孤立站点"`）表示该站**不在关系网内**（无有效骑行边或边权低于阈值），不是正常社区。`flow` 图层的 `clusters` 里会出现 `cluster_id = -1` 这一项，前端应单独着色或过滤，不要当作社区画像参与排名。

**Response.data**：
```json
{
  "method": "flow",
  "k": 18,
  "modularity": 0.8353,
  "intra_flow_ratio": 0.9352,
  "clusters": [
    {"cluster_id": 0, "label": "社区_00", "center_lat": 22.53, "center_lng": 114.03, "station_count": 1230},
    {"cluster_id": 1, "label": "社区_01", ...}
  ],
  "station_clusters": [
    {"station_id": "28dfk0m", "display_name": "社区_01-03", "cluster_id": 1},
    ...
  ]
}
```

> `k` 为簇数（`flow` 时即社区数）；`modularity` / `intra_flow_ratio` 仅 `flow` 返回，取自 `community_eval`（`geo` 时可为 `null`）。
> `station_clusters[].display_name` = 簇标签 + 簇内热度序号（`cluster_label` 用于 `geo`、`community_label` 用于 `flow`），序号按簇内 `total_trips` 降序、2 位补零（`社区_01-03`）；`community_id = -1` 的孤立站点直接显示 `孤立站点`，不编号；标签为空时显示 `未聚类-01` 这类兜底名。
> 上面 `k` / `modularity` / `intra_flow_ratio` 为 VM 实测的 `flow` 值；`clusters` 内各簇的 `station_count` 是示例数值，实际按表统计。
> ⚠️ `geo` 的 `k` 由成员2 选 K 决定（KMeans），与 `flow` 的 18 个社区没有对应关系。
> ⚠️ 两种 `method` 的 `cluster_id` **各自编号、互不通用**：前端切换图层时必须整份替换数据，不能拿 `geo` 的 `cluster_id` 去匹配 `flow` 的簇画像。
> 前端「聚类分析」页提供图层切换：地理簇 vs 骑行社区，用于对比「地理上相邻但互不往来」与「地理上相距但骑行强关联」两种情况。

> **W6 增强扩展（F3，待实现）**：`clusters[]` 每项新增 `ai_label`（如"居住通勤簇"）、`ai_description`（一句话画像）、`ai_tags`（特征词数组，如 `["通勤","潮汐"]`）。数据读 `cluster_ai_label` 表（**成员3 整项**：`ml/llm_cluster_labels.py` 产出，`--provider template` 为规则模板兜底，无 Key 也有值）；该表无数据时三个字段返回 `null`，前端隐藏 AI 徽章即可，不影响现有渲染。

---

## 8. 调度清单

`GET /api/rebalance?date=2021-06-30&plan_type=optimal`

**Query**：
- `date`（可选，默认 **2021-06-30**——数据窗口最后一个完整自然日；2021-07-01 只有 00~07 时数据，不宜作为默认）
- `plan_type`（可选，默认 `optimal`）
  - `greedy`：就近贪心配对，缺口站逐个找最近的富余站（基线方案）
  - `optimal`：最小费用流全局求解，一次性算出总里程最短、缺口覆盖最多的调运方案

**数据提供方**：**成员1**——`ml/rebalance_optimal.py` 一次算出两套方案与对比指标，写入 `rebalance_plan` / `rebalance_eval`；`predict_result` 已入库，2021-06-30 两套方案已出真实数据（默认模型 `lr`）。

**Response.data**：
```json
{
  "plan_date": "2021-06-30",
  "plan_type": "optimal",
  "total_orders": 142,
  "total_bikes": 312,
  "total_distance_km": 128.4,
  "gap_total": 420,
  "gap_covered": 372,
  "gap_coverage": 0.886,
  "rebalance_list": [
    {"from_station": "28dfk0m", "to_station": "28dfk0n", "bike_num": 5, "gap": 12, "distance_km": 0.87},
    ...
  ],
  "gap_list": [
    {"station_id": "28dfk0n", "gap": 12, "role": "shortage", "role_label": "缺口站 A012", "covered": 5},
    {"station_id": "28dfk0m", "gap": -8, "role": "surplus", "role_label": "富余站 B001", "covered": 8},
    ...
  ],
  "comparison": [
    {"plan_type": "greedy",  "total_orders": 156, "total_bikes": 312, "total_distance_km": 151.2, "gap_coverage": 0.780},
    {"plan_type": "optimal", "total_orders": 142, "total_bikes": 312, "total_distance_km": 128.4, "gap_coverage": 0.886}
  ]
}
```

> 下方为**结构示例（数值为 mock）**，实际读 `rebalance_eval`：成员2 的预测就绪后由成员1 跑 `ml/rebalance_optimal.py` 一次写入两套方案。
> 两套方案共用**同一个富余池与同一个 3 km 调运上限**，差异只体现在**分配方式**（调度单数、总里程、缺口覆盖率），这三项由 `rebalance_eval` 表提供。**`total_bikes` 两套方案不保证相同**：就近贪心受配对关系限制，可能用不满富余池（VM 实测 2021-06-30 / model=lr：greedy 76,128 辆 / optimal 80,391 辆），因此上方 mock 示例中两行 `total_bikes` 相等仅代表结构，实际以表为准。
> `total_distance_km` 是**调运周转量**：`Σ(调运车数 × 线路里程)`，单位为车·公里；不是线路条数×距离。
> 响应字段与表的映射：`gap_coverage` ← `rebalance_eval.coverage_rate`，`comparison` 由该表 `greedy` / `optimal` 两行拼出。
> `gap` 口径统一为：`gap(s) = 预测租出量 − 预测还入量`（当日聚合），正值表示缺车。两套方案必须用同一个 `gap` 向量，否则对比无意义。
> `gap_list` 是**站点级**清单（包含未被覆盖的缺口站）：`role` = `shortage` / `surplus`；`gap` 与 `plan_type` 无关，`covered` 随方案变化。排序为缺口站在前（按 `gap` 降序）、富余站在后（按缺口量绝对值降序）；`role_label` 的 A/B 编号各自独立、每次按当日数据重排。
> `gap_list` 由后端生成：按 `date` + 当前模型从 `predict_result` 聚合 `Σ(rentals − returns)`，阈值 5 与 `ml/rebalance_optimal.py` 保持一致；`covered` 从 `rebalance_plan` 按 `plan_type` 汇总。自检：`gap_total` 应等于 `rebalance_eval.gap_total`，不一致以表为准并检查日期 / 模型过滤。
> 前端「调度推荐」页用 `plan_type` 切换方案；表格展示 `gap_list`（`role_label` 作为站点名）；页面下方用条形图并排展示 `comparison` 的三项指标。

---

## 9. 单站详情

`GET /api/station/detail?station_id=28dfk0m`

**Query**：`station_id`（必填）

**Response.data**：
```json
{
  "station": {
    "station_id": "28dfk0m",
    "display_name": "热点站点 0001",
    "lat": 22.6539, "lng": 114.0065,
    "cluster_id": 1, "cluster_label": "通勤居住区",
    "capacity": null
  },
  "history_trend": [
    {"dt": "2021-06-21", "rentals": 1320, "returns": 1280},
    ...
  ],
  "predict_curve": [
    {"dt_hour": "2021-06-28T08:00:00", "pred_rentals": 123, "pred_returns": 98},
    ...
  ],
  "load": {"current_stock": 35, "safe_min": 15, "safe_max": 45}
}
```

> ⚠️ `station.capacity` 恒为 `null`；`load`（当前库存/安全线）原始数据不存在，由后端基于 `net_flow` 累计估算（无真实库存字段），前端按估算值展示即可。
> `predict_curve` 读取 `predict_result` 长表后 pivot（同 §5 说明）。

---

## 10. Top OD 流向

`GET /api/od/top?limit=10`

**Query**：`limit`（可选，默认 10，最大 **500**——`od_flow` 表共存 Top 500）

**Response.data**：数组
```json
[
  {"from_station": "28dfk0m", "to_station": "28dfk0n", "trip_count": 2340, "distance_km": 1.2},
  ...
]
```

> 实现：直接 `SELECT * FROM od_flow ORDER BY trip_count DESC LIMIT ?`。实测 Top1 约 2.1 万单、距离 ~1km；`from_station = to_station`（原地借还）是合法记录，前端可选择过滤或单独标注。

---

## 11. 数据质量报告

`GET /api/data/quality`

**Response.data**（以下为 **W2 实测真实值**，mock 也必须用这组数字，禁止再编造）：
```json
{
  "raw_total": 129003055,
  "clean_total": 126648608,
  "keep_rate": 0.9818,
  "rules": [
    {"rule": "skip_header",           "hit_count": 82},
    {"rule": "malformed_field_count", "hit_count": 0},
    {"rule": "missing_user_id",       "hit_count": 0},
    {"rule": "coord_parse_error",     "hit_count": 0},
    {"rule": "coord_out_of_range",    "hit_count": 121130},
    {"rule": "time_parse_error",      "hit_count": 0},
    {"rule": "duration_out_of_range", "hit_count": 1747070},
    {"rule": "duplicate_trip",        "hit_count": 486165}
  ]
}
```

> - `raw_total` 含 82 行表头；纯数据行 129,002,973。`keep_rate = clean_total / 129002973 ≈ 0.98175`。
> - `rule` 字段与 MapReduce 计数器（组名 `BikeClean`）同名。**注意**：`duplicate_trip` 是最终去重数 486,165，不是 combiner+reducer 两级计数器直接相加（两者相加会重复统计跨 mapper 的重复 key，见 `etl/mapreduce/collect_counters.py` 注释）。
> - 后端实现：直接 `SELECT rule_name, hit_count FROM clean_stat`（W2 已由 `etl/mapreduce/collect_counters.py --from-report` 入库），无需重算。规则名与本契约严格一致。

---

## 12. 数据检索（W6 增强 F2，**已实现** 2026-11-01）

`GET /api/search?q=早高峰&type=hour&page=1&size=20`

**Query**：
- `q`（必填）：关键词，支持站点展示名 / 站点 ID / 时间词（见下）
- `type`（可选，默认 `hour`）：`hour` 站点小时记录 / `od` OD 流向
- `page` / `size`（可选，默认 1 / 20，size 最大 100）

**时间词词典**（后端 `search_dict.py` 映射为 ES range/term filter）：`早高峰`→dt_hour 7~9 时、`晚高峰`→17~19 时、`工作日`→is_weekend=0、`周末`→is_weekend=1。

**数据源**：Elasticsearch 索引 `bikesched_station_hour`（约 869 万文档，`station_hour` 全量）、`bikesched_od`（500 文档）与 `bikesched_od_hour`（Top500 站对 × 小时，527,442 文档，`etl/spark/agg_od_hour.py` 产出 / `sql/add_od_flow_hour.sql` 入库）；**成员1 整项负责**（ES 部署、索引、同步 `etl/es/sync_to_es.py`、接口、Search 页）。ES 经 SSH 隧道 9200 访问。

**Response.data**：
```json
{
  "total": 1234,
  "took_ms": 12,
  "hits": [
    {"type": "hour", "station_id": "28dfk0m", "display_name": "热点站点 0001",
     "dt_hour": "2021-06-15T08:00:00", "rentals": 25, "returns": 18, "net_flow": 7,
     "highlight": {"display_name": ["<em>热点站点</em> 0001"]}},
    ...
  ]
}
```

> - `type=od` 时 hit 字段为 `from_station / to_station / trip_count / distance_km`（+ 高亮）。
> - **OD 时间维度（2026-11-01 追加）**：`type=od` 且 `q` 含时间词/日期时，改在 `bikesched_od_hour` 上按时段聚合——`hits` 仍为站对级行，`trip_count` = 所选时段内行程合计，`total` = 匹配站对数；`q` 无时间词时维持 `bikesched_od` 全窗口语义不变。数据管线：DWD 行程明细 broadcast join Top500 对 → 站对×小时聚合（`etl/spark/agg_od_hour.py`）。
> - 排序 BM25 相关度；`highlight` 是字段→片段数组的映射，`<em>` 标签前端渲染红色。
> - **此接口不做 mock 兜底**：ES 不可用时返回 `code=1, msg="ES 不可用"`（HTTP 503），前端显示错误态——搜索没有可替代的本地实现，mock 徽标机制不适用。
> - `display_name` 与 §展示名约定 一致（同步时按 `total_trips` 排名生成）。

---

## 13. 站点即时诊断（W6 增强 F4，**待实现**，契约先行登记）

`GET /api/station/diagnose?station_id=28dfk0m&date=2021-06-30&model=lr`

**Query**：`station_id`（必填）；`date`（可选，默认 2021-06-30）；`model`（可选，默认 `lr`，lr|rf|gbt）。

**数据提供方**：**成员3 整项**（SQL 直查现有表，不依赖他人新写代码）。口径以本节注记为准：`gap = Σ预测租出 − Σ预测还入`、阈值 5、调运半径 3 km，与仓库内 `ml/rebalance_optimal.py` 逐字一致——保证"单站诊断"与"批量调度"同一套口径，答辩被问到一致性时这是加分点；自检：`gap_total` 应等于 `rebalance_eval.gap_total`。

**Response.data**：
```json
{
  "station_id": "28dfk0m",
  "display_name": "热点站点 0001",
  "model": "lr",
  "date": "2021-06-30",
  "curve": [
    {"dt_hour": "2021-06-30T00:00:00", "pred_rentals": 3, "pred_returns": 5},
    ...
  ],
  "gap_total": 12,
  "role": "shortage",
  "covered": true,
  "donors": [
    {"station_id": "28dfk0n", "display_name": "热点站点 0233", "distance_km": 0.41, "surplus": 31},
    ...
  ]
}
```

> - `curve` 为该站当日 24 小时预测曲线（读 `predict_result`，同 §5 口径）。
> - `gap_total = Σ(pred_rentals − pred_returns)`；`role`：`> +5` → `shortage`（缺车）、`< −5` → `surplus`（富余）、之间 → `balanced`。阈值与调度脚本一致（5）。
> - `covered`：该站当日是否已被 `rebalance_plan` 覆盖（按 date + model 查）。
> - `donors`：仅 `role=shortage` 时非空——3 km 内当日预测富余站按距离升序 Top3，`surplus` 为该站当日可调出量（绝对值）。
> - 全 SQL 查表，要求 < 2s；`station_id` 无预测数据时返回 `code=1, msg="该日期无预测"`。

---

## 14. 相似站点与嵌入散点（W6 增强 F1，**待实现**，契约先行登记）

### 14a. `GET /api/station/similar?station_id=28dfk0m&top=10`

**Query**：`station_id`（必填）；`top`（可选，默认 10，最大 50）。

**数据提供方**：**成员2 整项**——GCN（降级 Node2Vec）embedding 产出、相似度 Top10 预计算与入库（表 `station_similar(station_id, rank, similar_station_id, score)`）、接口实现均为同一人。

**Response.data**：
```json
[
  {"station_id": "28dfk0n", "display_name": "热点站点 0233", "score": 0.9812},
  ...
]
```

> `score` 为 embedding 余弦相似度，∈ [−1, 1]，按降序返回；查表秒回，无实时计算。

### 14b. `GET /api/cluster?method=embedding`（§7 的第三个图层）

**Response.data**：
```json
{
  "method": "embedding",
  "points": [
    {"station_id": "28dfk0m", "display_name": "热点站点 0001", "x": 3.21, "y": -1.87, "cluster_id": 1},
    ...
  ]
}
```

> - 5000 点全量返回（64 维嵌入经 PCA 降到 2 维，表 `station_embedding_2d(station_id, x, y)`，成员2 入库）。
> - `cluster_id` 沿用 **geo（KMeans）** 编号体系用于着色；散点布局反映的是**骑行关系远近**，与地图位置无对应——前端需注明"嵌入视图（PCA 2 维）"，坐标轴不标经纬度。

---

## 15. 模型分析（W6 增强 F5，**待实现**，契约先行登记）

`GET /api/model/analysis`

**数据提供方**：**成员2 整项**——重训后导出 importance / 分组误差 CSV → `sql/add_model_analysis.sql` 建表导入（新表 `model_importance(model, feature, importance)` / `model_error(model, group_type, group, mae, n)`）→ 接口实现，同一人完成。

**Response.data**：
```json
{
  "importance": [
    {"model": "lr", "feature": "lag_1h", "importance": 0.62},
    ...
  ],
  "error_breakdown": [
    {"model": "lr", "group_type": "hour", "group": "8", "mae": 4.1, "n": 840000},
    {"model": "lr", "group_type": "weekend", "group": "工作日", "mae": 3.3, "n": 6000000},
    {"model": "lr", "group_type": "flow_quantile", "group": "Q4", "mae": 5.9, "n": 2100000},
    ...
  ]
}
```

> - F5 已落地时，`importance` 与 `error_breakdown` 每行均包含 `target=rentals|returns`，表主键同样保留 target；每模型每目标独立分析。
> - `importance`：LR 为标准化输入对应的系数绝对值归一化，RF/GBT 为原生 feature importance；每模型每目标 Top15。
> - `group_type` 枚举：`hour`（0~23）/ `weekend`（工作日|周末）/ `flow_quantile`（站点流量四分位 Q1~Q4）；`n` 为该组样本数。
> - 两表均空时前端隐藏两张图（不 mock），`model_eval` 指标仍从 §6 读取。
> - 新增表尚未创建/数据库不可用时返回 HTTP 503，不返回假指标。`/api/sources.enhancements` 单列 similar / embedding / model_analysis 可用状态。
> - 训练截止统一为 `<2021-06-17 00:00`；26个扩展预测特征，图节点画像27维。流量四分位仅用训练站点均值，平局按station_id排序。

---

## Mock 开发约定（成员3 用）

接口返回字段定义固定如上表。成员3 在成员2 出真实结果前，可自行 mock 同结构的假数据（日期、站点ID、数值可随机但字段名和类型必须一致）。mock 数据建议放在 `backend/mock/` 目录，w5 联调时统一切换到真实数据库。
注意：§1~§11 的真实数据**已全部入库**（`predict_result` / `model_eval` / `cluster_result` / `station_community` / `community_eval` / `rebalance_plan` / `rebalance_eval`），2026-10-30 验收 `mock_count=0`，9 个页面全部 `db`；§12~§15 为 W6 增强，实现前维持现有 mock / 错误态行为即可。
