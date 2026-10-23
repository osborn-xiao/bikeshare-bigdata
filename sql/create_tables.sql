-- ===== bikesched 建库建表（与虚拟机线上部署一致，W2 实测版）=====
-- 执行方式：sudo mysql < create_tables.sql
-- 注意：本脚本含 DROP TABLE，仅用于全新环境初始化；虚拟机已有数据时切勿重复执行！
--       如需新增字段请用 ALTER TABLE。

CREATE DATABASE IF NOT EXISTS bikesched DEFAULT CHARACTER SET utf8mb4 COLLATE utf8mb4_general_ci;
USE bikesched;

-- ---------- 1. 站点信息（cluster_id / cluster_label / capacity 由 W4 聚类环节回填）----------
DROP TABLE IF EXISTS station_info;
CREATE TABLE station_info (
  station_id    VARCHAR(16) NOT NULL COMMENT 'geohash7 虚拟站点编号',
  name          VARCHAR(64)  DEFAULT NULL COMMENT '站点名称（虚拟站点用“站点_<geohash>”）',
  lat           DECIMAL(10,6) DEFAULT NULL COMMENT '中心纬度',
  lng           DECIMAL(10,6) DEFAULT NULL COMMENT '中心经度',
  cluster_id    INT           DEFAULT NULL COMMENT '所属簇（W4 回填）',
  cluster_label VARCHAR(32)   DEFAULT NULL COMMENT '簇语义标签（W4 回填）',
  capacity      INT           DEFAULT NULL COMMENT '车队容量（暂为空）',
  total_trips   BIGINT        DEFAULT 0 COMMENT '窗口内累计行程数',
  PRIMARY KEY (station_id)
) ENGINE=InnoDB COMMENT='虚拟站点信息';

-- ---------- 2. 站点×小时租还量（核心表，预测与热力图数据源）----------
DROP TABLE IF EXISTS station_hour;
CREATE TABLE station_hour (
  station_id VARCHAR(16) NOT NULL COMMENT 'geohash7 虚拟站点编号',
  dt_hour    DATETIME    NOT NULL COMMENT '小时时间片',
  rentals    INT         NOT NULL DEFAULT 0 COMMENT '租出量',
  returns    INT         NOT NULL DEFAULT 0 COMMENT '还回量',
  net_flow   INT         NOT NULL DEFAULT 0 COMMENT '净流出 = rentals - returns（正值=车辆净流出，负值=净流入）',
  PRIMARY KEY (station_id, dt_hour),
  KEY idx_dt_hour (dt_hour)
) ENGINE=InnoDB COMMENT='站点×小时租还量';

-- ---------- 3. 热点站点排名 ----------
DROP TABLE IF EXISTS hotspot_stations;
CREATE TABLE hotspot_stations (
  station_id VARCHAR(16) NOT NULL,
  trips      BIGINT NOT NULL DEFAULT 0,
  PRIMARY KEY (station_id)
) ENGINE=InnoDB COMMENT='热点站点排名';

-- ---------- 4. 日历维度（weekday 采用 Spark dayofweek 约定：1=周日 ... 7=周六）----------
DROP TABLE IF EXISTS calendar;
CREATE TABLE calendar (
  `date`      DATE     NOT NULL,
  weekday     TINYINT  DEFAULT NULL COMMENT '1=周日 ... 7=周六',
  is_weekend  TINYINT  DEFAULT NULL,
  is_holiday  TINYINT  DEFAULT NULL,
  season      VARCHAR(4) DEFAULT NULL,
  PRIMARY KEY (`date`)
) ENGINE=InnoDB COMMENT='日期维度表';

-- ---------- 5. 清洗统计（数据质量报告页读取，W2 已入库）----------
DROP TABLE IF EXISTS clean_stat;
CREATE TABLE clean_stat (
  rule_name    VARCHAR(64) NOT NULL COMMENT '清洗规则名',
  hit_count    BIGINT      NOT NULL DEFAULT 0 COMMENT '命中/剔除条数',
  remain_count BIGINT      DEFAULT NULL COMMENT '该步之后剩余条数',
  PRIMARY KEY (rule_name)
) ENGINE=InnoDB COMMENT='清洗规则统计';

-- ---------- 6. OD 流向 Top（由 etl/spark/agg_od_flow.py 产出，供 /api/od/top）----------
DROP TABLE IF EXISTS od_flow;
CREATE TABLE od_flow (
  from_station VARCHAR(16) NOT NULL,
  to_station   VARCHAR(16) NOT NULL,
  trip_count   BIGINT      NOT NULL DEFAULT 0,
  distance_km  DOUBLE      DEFAULT NULL COMMENT '两 geohash 中心间 haversine 距离',
  PRIMARY KEY (from_station, to_station),
  KEY idx_trip_count (trip_count)
) ENGINE=InnoDB COMMENT='OD 流向 Top 500';

-- ---------- 7. 预测结果（W3 成员2 写入）----------
DROP TABLE IF EXISTS predict_result;
CREATE TABLE predict_result (
  station_id      VARCHAR(16) NOT NULL,
  dt_hour         DATETIME NOT NULL,
  model           VARCHAR(16) NOT NULL,    -- lr / rf / gbt
  target          VARCHAR(16) NOT NULL,    -- rentals / returns
  pred_value      INT DEFAULT NULL,
  actual_value    INT DEFAULT NULL,
  PRIMARY KEY (station_id, dt_hour, model, target),
  KEY idx_model (model),
  KEY idx_dt (dt_hour)
) ENGINE=InnoDB;

-- ---------- 8. 调度清单（W4 成员1 写入；两套方案并存）----------
DROP TABLE IF EXISTS rebalance_plan;
CREATE TABLE rebalance_plan (
  plan_date       DATE NOT NULL,
  plan_type       VARCHAR(8) NOT NULL DEFAULT 'greedy' COMMENT 'greedy=就近贪心配对 / optimal=最小费用流全局最优',
  from_station    VARCHAR(16) NOT NULL,
  to_station      VARCHAR(16) NOT NULL,
  bike_num        INT NOT NULL,
  gap             INT DEFAULT NULL,        -- 目标站缺口（正值=缺车）
  distance_km     DOUBLE DEFAULT NULL,
  PRIMARY KEY (plan_date, plan_type, from_station, to_station),
  KEY idx_plan_date (plan_date),
  KEY idx_from (from_station),
  KEY idx_to (to_station)
) ENGINE=InnoDB COMMENT='调度清单（贪心 / 最优 两套方案）';

-- ---------- 8b. 调度方案对比指标（W4 写入，供前端并排展示两套方案）----------
DROP TABLE IF EXISTS rebalance_eval;
CREATE TABLE rebalance_eval (
  plan_date         DATE NOT NULL,
  plan_type         VARCHAR(8) NOT NULL,
  gap_total         INT DEFAULT NULL COMMENT '当日总缺口（缺车站缺口之和）',
  gap_covered       INT DEFAULT NULL COMMENT '实际调入覆盖的缺口量',
  coverage_rate     DOUBLE DEFAULT NULL COMMENT '缺口覆盖率 = gap_covered / gap_total',
  total_orders      INT DEFAULT NULL COMMENT '调度单数',
  total_bikes       INT DEFAULT NULL COMMENT '调度车辆总数',
  total_distance_km DOUBLE DEFAULT NULL COMMENT '调运里程合计（车·公里）= Σ(调运车数 × 线路里程)',
  PRIMARY KEY (plan_date, plan_type)
) ENGINE=InnoDB COMMENT='调度方案对比指标';

-- ---------- 9. 聚类结果（W4 写入；经纬度+需求曲线的 KMeans 划分）----------
DROP TABLE IF EXISTS cluster_result;
CREATE TABLE cluster_result (
  station_id    VARCHAR(16) PRIMARY KEY,
  cluster_id    INT NOT NULL,
  cluster_label VARCHAR(32) DEFAULT NULL,
  KEY idx_cluster (cluster_id)
) ENGINE=InnoDB COMMENT='地理聚类结果（KMeans）';

-- ---------- 9b. 站点网络社区（W4 成员1 写入；OD 骑行图上社区发现）----------
DROP TABLE IF EXISTS station_community;
CREATE TABLE station_community (
  station_id      VARCHAR(16) NOT NULL,
  community_id    INT NOT NULL,
  community_label VARCHAR(32) DEFAULT NULL,
  PRIMARY KEY (station_id),
  KEY idx_community (community_id)
) ENGINE=InnoDB COMMENT='按骑行流向划分的站点社区（与 cluster_result 互为对照图层；community_id=-1 表示不在关系网内的孤立站点）';

-- ---------- 9c. 分区质量对比（W4 成员1 写入；同一张 OD 图上比较两种划分）----------
DROP TABLE IF EXISTS community_eval;
CREATE TABLE community_eval (
  method           VARCHAR(8) NOT NULL COMMENT 'geo=地理聚类 / flow=网络社区',
  community_count  INT DEFAULT NULL,
  modularity       DOUBLE DEFAULT NULL COMMENT '该划分在 OD 图上的模块度（越高说明社区内连接越紧密）',
  intra_flow_ratio DOUBLE DEFAULT NULL COMMENT '社区内部骑行量占总骑行量的比例',
  station_count    INT DEFAULT NULL,
  PRIMARY KEY (method)
) ENGINE=InnoDB COMMENT='两种站点划分在同一张 OD 图上的质量对比';

-- ---------- 10. 模型评估（W3/W4 写入）----------
DROP TABLE IF EXISTS model_eval;
CREATE TABLE model_eval (
  model          VARCHAR(16) NOT NULL,
  target         VARCHAR(16) NOT NULL,     -- rentals / returns
  rmse           DOUBLE DEFAULT NULL,
  mae            DOUBLE DEFAULT NULL,
  r2             DOUBLE DEFAULT NULL,
  train_seconds  INT DEFAULT NULL,
  PRIMARY KEY (model, target)
) ENGINE=InnoDB;

-- ---------- 11. 天气维度表（W3 天气模块补充：open-meteo 历史气象 API，Asia/Shanghai 本地时间）----------
DROP TABLE IF EXISTS weather_hour;
CREATE TABLE weather_hour (
  dt_hour       DATETIME     NOT NULL COMMENT '小时时间片（本地时间，与骑行数据同口径）',
  temp          DECIMAL(5,2) DEFAULT NULL COMMENT '气温 ℃（2m）',
  humidity      TINYINT      DEFAULT NULL COMMENT '相对湿度 %（2m）',
  precipitation DECIMAL(6,2) DEFAULT NULL COMMENT '小时降水量 mm',
  wind          DECIMAL(6,2) DEFAULT NULL COMMENT '10m 风速 km/h',
  weather_code  SMALLINT     DEFAULT NULL COMMENT 'WMO 天气代码（open-meteo）',
  weather_level TINYINT      DEFAULT NULL COMMENT '0=晴/少云 1=多云/阴/雾 2=雨 3=大雨/雷暴',
  PRIMARY KEY (dt_hour)
) ENGINE=InnoDB COMMENT='逐小时天气表（1976 小时，与 station_hour_dense 观测窗口对齐）';

-- ---------- 12. 应用账号（供 Flask 后端使用）+ 批量导入开关 ----------
CREATE USER IF NOT EXISTS 'bike'@'localhost' IDENTIFIED BY 'bike123456';
GRANT ALL PRIVILEGES ON bikesched.* TO 'bike'@'localhost';
FLUSH PRIVILEGES;
SET GLOBAL local_infile = 1;

-- ===== 数据导入 =====
-- 6 张已产出表用 bash sql/load_data.sh 全量导入（守卫脚本，先校验 CSV 齐全才执行）；
-- clean_stat 由清洗统计作业入库；
-- od_flow 单表增量用 sql/add_od_flow.sql；weather_hour 单表增量用 sql/add_weather.sql（均不 TRUNCATE 他表）；
-- station_community / community_eval 由 ml/community_detection.py 产出 CSV 后用 sql/add_community.sql 导入。
-- 已用旧版脚本 / 旧 dump 初始化的库，用 sql/migrate_w4.sql 补 W4 表结构（rebalance_plan 重建，其余 IF NOT EXISTS）。
-- W3/W4 结果表由成员2 用 MySQL Connector 或 pandas.to_sql 写入：predict_result / model_eval /
-- cluster_result / station_info 簇字段；由成员1 写入：station_community / community_eval /
-- rebalance_plan / rebalance_eval（两套调度方案用 plan_type 区分）。
