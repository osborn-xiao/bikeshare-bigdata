# Flask REST API 契约

> 成员3（后端 Flask + 前端 Vue）请先照此接口定义开发。
> 成员2（算法）在 W3/W4 出结果后按实际数据填充返回字段。
> 所有接口返回 JSON，`Content-Type: application/json`。
> 所有时间字段统一 ISO 8601：`2021-05-01T08:00:00`。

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
  "lat": 22.6539,
  "lng": 114.0065,
  "cluster_id": 2,
  "cluster_label": "通勤居住区",
  "capacity": null,
  "total_trips": 12345
}
```

> `station_id` 为 7 位 geohash 字符串（本项目约定），不是 9 位示例占位符。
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

`GET /api/predict?station_id=28dfk0m&model=gbt`

**Query**：`station_id`（必填）| `model` = lr | rf | gbt（可选，默认 gbt）

**Response.data**：
```json
{
  "station_id": "28dfk0m",
  "model": "gbt",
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

**Response.data**：数组（每模型 × 每 target 一条，共 3 模型 × 2 target = 6 条）
```json
[
  {"model": "lr",  "target": "rentals", "rmse": 23.4, "mae": 18.2, "r2": 0.71},
  {"model": "lr",  "target": "returns", "rmse": 21.8, "mae": 16.9, "r2": 0.73},
  {"model": "rf",  "target": "rentals", "rmse": 15.1, "mae": 11.3, "r2": 0.89},
  {"model": "rf",  "target": "returns", "rmse": 14.6, "mae": 10.8, "r2": 0.90},
  {"model": "gbt", "target": "rentals", "rmse": 12.8, "mae": 9.5,  "r2": 0.92},
  {"model": "gbt", "target": "returns", "rmse": 12.1, "mae": 9.1,  "r2": 0.93}
]
```

与 MySQL `model_eval` 表一一对应（主键 `model + target`，另有 `train_seconds` 字段可选返回）。前端按 `target` 分组展示。

---

## 7. 聚类结果

`GET /api/cluster`

**Response.data**：
```json
{
  "k": 4,
  "clusters": [
    {"cluster_id": 0, "label": "全天均衡枢纽", "center_lat": 22.53, "center_lng": 114.03, "station_count": 1230},
    {"cluster_id": 1, "label": "早出晚归通勤居住", ...},
    {"cluster_id": 2, "label": "早进晚出商务办公", ...},
    {"cluster_id": 3, "label": "高校与年轻生活区", ...}
  ],
  "station_clusters": [
    {"station_id": "28dfk0m", "cluster_id": 1},
    ...
  ]
}
```

---

## 8. 调度清单

`GET /api/rebalance?date=2021-06-30`

**Query**：`date`（可选，默认 **2021-06-30**——数据窗口最后一个完整自然日；2021-07-01 只有 00~07 时数据，不宜作为默认）

**Response.data**：
```json
{
  "plan_date": "2021-06-30",
  "total_orders": 156,
  "total_bikes": 312,
  "gap_coverage": 0.78,
  "rebalance_list": [
    {"from_station": "28dfk0m", "to_station": "28dfk0n", "bike_num": 5, "gap": -12, "distance_km": 0.87},
    ...
  ]
}
```

---

## 9. 单站详情

`GET /api/station/detail?station_id=28dfk0m`

**Query**：`station_id`（必填）

**Response.data**：
```json
{
  "station": {
    "station_id": "28dfk0m",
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

> ⚠️ `station.capacity` 恒为 `null`；`load`（当前库存/安全线）原始数据不存在，由 W4 调度模块基于 net_flow 累计推算或给出估算值，前端按估算值展示即可。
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

## Mock 开发约定（成员3 用）

接口返回字段定义固定如上表。成员3 在成员2 出真实结果前，可自行 mock 同结构的假数据（日期、站点ID、数值可随机但字段名和类型必须一致）。mock 数据建议放在 `backend/mock/` 目录，w5 联调时统一切换到真实数据库。
