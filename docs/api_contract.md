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
  "station_id": "ws1234567",
  "lat": 22.6539,
  "lng": 114.0065,
  "cluster_id": 2,
  "cluster_label": "通勤居住区",
  "capacity": 50,
  "total_trips": 12345
}
```

---

## 2. 运营总览

`GET /api/overview`

**Response.data**：
```json
{
  "total_trips": 126648608,
  "active_stations": 5000,
  "peak_hour": 18,
  "peak_trips": 980000,
  "date_range": ["2021-04-10", "2021-07-01"]
}
```

---

## 3. 热力图

`GET /api/heatmap?hour=8`

**Query**：`hour` 0-23（可选，默认 8）

**Response.data**：数组，每个元素
```json
{
  "station_id": "ws1234567",
  "lat": 22.6539,
  "lng": 114.0065,
  "demand": 1234
}
```

demand = 该小时租车量 + 还车量。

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

---

## 5. 需求预测曲线

`GET /api/predict?station_id=ws1234567&model=gbt`

**Query**：`station_id`（必填）| `model` = lr | rf | gbt（可选，默认 gbt）

**Response.data**：
```json
{
  "station_id": "ws1234567",
  "model": "gbt",
  "predictions": [
    {"dt_hour": "2021-06-28T08:00:00", "pred_rentals": 123, "pred_returns": 98, "actual_rentals": 118},
    {"dt_hour": "2021-06-28T09:00:00", "pred_rentals": 87, "pred_returns": 105, "actual_rentals": 91},
    ...
  ]
}
```

predictions 覆盖测试集最近 7 天 × 24 小时。actual 仅测试集回填，未来日期 actual 为 null。

---

## 6. 模型评估对比

`GET /api/model/eval`

**Response.data**：数组
```json
[
  {"model": "lr",  "rmse": 23.4, "mae": 18.2, "r2": 0.71},
  {"model": "rf",  "rmse": 15.1, "mae": 11.3, "r2": 0.89},
  {"model": "gbt", "rmse": 12.8, "mae": 9.5,  "r2": 0.92}
]
```

每模型两条记录（rentals / returns），可按 `target` 字段区分。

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
    {"station_id": "ws1234567", "cluster_id": 1},
    ...
  ]
}
```

---

## 8. 调度清单

`GET /api/rebalance?date=2021-06-28`

**Query**：`date`（可选，默认最近一天）

**Response.data**：
```json
{
  "plan_date": "2021-06-28",
  "total_orders": 156,
  "total_bikes": 312,
  "gap_coverage": 0.78,
  "rebalance_list": [
    {"from_station": "ws1111111", "to_station": "ws2222222", "bike_num": 5, "gap": -12, "distance_km": 0.87},
    ...
  ]
}
```

---

## 9. 单站详情

`GET /api/station/detail?station_id=ws1234567`

**Query**：`station_id`（必填）

**Response.data**：
```json
{
  "station": {
    "station_id": "ws1234567",
    "lat": 22.6539, "lng": 114.0065,
    "cluster_id": 1, "cluster_label": "通勤居住区",
    "capacity": 50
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

---

## 10. Top OD 流向

`GET /api/od/top?limit=10`

**Query**：`limit`（可选，默认 10，最大 50）

**Response.data**：数组
```json
[
  {"from_station": "ws1111111", "to_station": "ws2222222", "trip_count": 2340, "distance_km": 1.2},
  ...
]
```

---

## 11. 数据质量报告

`GET /api/data/quality`

**Response.data**：
```json
{
  "raw_total": 138500000,
  "clean_total": 134200000,
  "keep_rate": 0.9688,
  "rules": [
    {"rule": "skip_header",         "hit_count": 82},
    {"rule": "malformed_field_count","hit_count": 1234},
    {"rule": "missing_user_id",     "hit_count": 5678},
    {"rule": "coord_out_of_range",  "hit_count": 45678},
    {"rule": "coord_parse_error",   "hit_count": 890},
    {"rule": "time_parse_error",    "hit_count": 2340},
    {"rule": "duration_out_of_range","hit_count": 8765}
  ]
}
```

rules[].hit_count 对应 MapReduce 作业中 Hadoop 计数器的值（组名 `BikeClean`）。

---

## Mock 开发约定（成员3 用）

接口返回字段定义固定如上表。成员3 在成员2 出真实结果前，可自行 mock 同结构的假数据（日期、站点ID、数值可随机但字段名和类型必须一致）。mock 数据建议放在 `backend/mock/` 目录，w5 联调时统一切换到真实数据库。
