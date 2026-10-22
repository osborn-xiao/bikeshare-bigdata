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

-- ---------- 8. 调度清单（W4 写入）----------
DROP TABLE IF EXISTS rebalance_plan;
CREATE TABLE rebalance_plan (
  plan_date       DATE NOT NULL,
  from_station    VARCHAR(16) NOT NULL,
  to_station      VARCHAR(16) NOT NULL,
  bike_num        INT NOT NULL,
  gap             INT DEFAULT NULL,        -- 目标站缺口
  distance_km     DOUBLE DEFAULT NULL,
  KEY idx_plan_date (plan_date),
  KEY idx_from (from_station),
  KEY idx_to (to_station)
) ENGINE=InnoDB;

-- ---------- 9. 聚类结果（W4 写入）----------
DROP TABLE IF EXISTS cluster_result;
CREATE TABLE cluster_result (
  station_id    VARCHAR(16) PRIMARY KEY,
  cluster_id    INT NOT NULL,
  cluster_label VARCHAR(32) DEFAULT NULL,
  KEY idx_cluster (cluster_id)
) ENGINE=InnoDB;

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

-- ---------- 11. 应用账号（供 Flask 后端使用）+ 批量导入开关 ----------
CREATE USER IF NOT EXISTS 'bike'@'localhost' IDENTIFIED BY 'bike123456';
GRANT ALL PRIVILEGES ON bikesched.* TO 'bike'@'localhost';
FLUSH PRIVILEGES;
SET GLOBAL local_infile = 1;

-- ===== 数据导入 =====
-- 5 张已产出表用 sql/load_data.sql 批量导入（CSV 由 etl/spark/export_dws.py 从 HDFS 导出）；
-- clean_stat 由清洗统计作业入库；od_flow 也可单独用 sql/add_od_flow.sql 增量入库（不 TRUNCATE 他表）。
-- W3/W4 结果表（predict_result / rebalance_plan / cluster_result / model_eval）由成员2 用
-- MySQL Connector 或 pandas.to_sql 写入。
