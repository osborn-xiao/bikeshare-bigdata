-- ===== W2 占位版 =====
-- MySQL 建库建表。库名 bikesched，字符集 utf8mb4。
-- 成员1 在 W2 跑完 Spark 聚合后，需把 station_hour / calendar / station_info 也入库。
-- 成员2 在 W4 出聚类/调度结果后，需把 cluster_result / rebalance_plan / predict_result / model_eval 写入。

CREATE DATABASE IF NOT EXISTS bikesched DEFAULT CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
USE bikesched;

-- ---------- 1. 站点信息 ----------
DROP TABLE IF EXISTS station_info;
CREATE TABLE station_info (
  station_id   VARCHAR(32) PRIMARY KEY,    -- geohash 7 位编码，如 ws1234567
  lat          DOUBLE NOT NULL,            -- 中心纬度
  lng          DOUBLE NOT NULL,            -- 中心经度
  cluster_id   INT DEFAULT NULL,           -- KMeans 分簇（W4 填充）
  cluster_label VARCHAR(32) DEFAULT NULL,  -- 簇语义标签（W4 填充）
  capacity     INT DEFAULT 50,             -- 虚拟站点容量（估算）
  total_trips  BIGINT DEFAULT 0,           -- 全窗口累计行程数
  INDEX idx_cluster (cluster_id)
) ENGINE=InnoDB;

-- ---------- 2. 站点 × 小时 聚合表 ----------
DROP TABLE IF EXISTS station_hour;
CREATE TABLE station_hour (
  station_id   VARCHAR(32) NOT NULL,
  dt_hour      DATETIME NOT NULL,
  rentals      INT DEFAULT 0,
  returns      INT DEFAULT 0,
  net_flow     INT DEFAULT 0,
  PRIMARY KEY (station_id, dt_hour),
  INDEX idx_hour (dt_hour),
  INDEX idx_station (station_id)
) ENGINE=InnoDB;

-- ---------- 3. 日历表 ----------
DROP TABLE IF EXISTS calendar;
CREATE TABLE calendar (
  date         DATE PRIMARY KEY,
  weekday      TINYINT NOT NULL,           -- 1=Monday ... 7=Sunday
  is_weekend   TINYINT(1) NOT NULL,
  is_holiday   TINYINT(1) NOT NULL,
  season       VARCHAR(8) NOT NULL
) ENGINE=InnoDB;

-- ---------- 4. 预测结果 ----------
DROP TABLE IF EXISTS predict_result;
CREATE TABLE predict_result (
  station_id      VARCHAR(32) NOT NULL,
  dt_hour         DATETIME NOT NULL,
  model           VARCHAR(16) NOT NULL,    -- lr / rf / gbt
  target          VARCHAR(16) NOT NULL,    -- rentals / returns
  pred_value      INT DEFAULT NULL,
  actual_value    INT DEFAULT NULL,
  PRIMARY KEY (station_id, dt_hour, model, target),
  INDEX idx_model (model),
  INDEX idx_dt (dt_hour)
) ENGINE=InnoDB;

-- ---------- 5. 调度清单 ----------
DROP TABLE IF EXISTS rebalance_plan;
CREATE TABLE rebalance_plan (
  plan_date       DATE NOT NULL,
  from_station    VARCHAR(32) NOT NULL,
  to_station      VARCHAR(32) NOT NULL,
  bike_num        INT NOT NULL,
  gap             INT DEFAULT NULL,        -- 目标站缺口
  distance_km     DOUBLE DEFAULT NULL,
  INDEX idx_plan_date (plan_date),
  INDEX idx_from (from_station),
  INDEX idx_to (to_station)
) ENGINE=InnoDB;

-- ---------- 6. 聚类结果 ----------
DROP TABLE IF EXISTS cluster_result;
CREATE TABLE cluster_result (
  station_id    VARCHAR(32) PRIMARY KEY,
  cluster_id    INT NOT NULL,
  cluster_label VARCHAR(32) DEFAULT NULL,
  INDEX idx_cluster (cluster_id)
) ENGINE=InnoDB;

-- ---------- 7. 模型评估 ----------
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

-- ---------- 8. 清洗统计（数据质量报告页用）----------
DROP TABLE IF EXISTS clean_stat;
CREATE TABLE clean_stat (
  rule_name    VARCHAR(48) PRIMARY KEY,
  hit_count    BIGINT NOT NULL,
  remark       VARCHAR(256) DEFAULT NULL
) ENGINE=InnoDB;

-- ===== 占位插入：后续用 Python 批量导入替换 =====
-- 成员2 在 W3/W4 出结果后，建议用 MySQL Connector 或 pandas.to_sql 批量写入。
-- 成员1 在 W2 跑完 MapReduce 后，clean_stat 的 hit_count 从 Hadoop 计数器（组名 BikeClean）取值。
