-- W4 结构增量：把已部署的 bikesched 补齐到 create_tables.sql 的当前定义
-- 适用场景：虚拟机 / 成员3 本地库是用旧版 init_db.sql 或 bikesched_mysql_dump.sql 初始化的，
--          W3/W4 结果表（predict_result / model_eval / cluster_result / rebalance_plan…）尚未建；
--          不能重跑含 DROP 的建表脚本，故用本脚本增量补齐
-- 执行：mysql -u bike -pbike123456 --local-infile=1 --default-character-set=utf8mb4 bikesched < migrate_w4.sql
-- 幂等：可重复执行；除 rebalance_plan 外均为 CREATE TABLE IF NOT EXISTS，不动已入库的 station_hour 等数据

USE bikesched;

-- ---------- 0. W3/W4 结果表补齐（旧库可能完全没有这些表）----------
CREATE TABLE IF NOT EXISTS predict_result (
  station_id      VARCHAR(16) NOT NULL,
  dt_hour         DATETIME NOT NULL,
  model           VARCHAR(16) NOT NULL,    -- lr / rf / gbt
  target          VARCHAR(16) NOT NULL,    -- rentals / returns
  pred_value      INT DEFAULT NULL,
  actual_value    INT DEFAULT NULL,
  PRIMARY KEY (station_id, dt_hour, model, target),
  KEY idx_model (model),
  KEY idx_dt (dt_hour)
) ENGINE=InnoDB COMMENT='预测结果（长表）';

CREATE TABLE IF NOT EXISTS model_eval (
  model          VARCHAR(16) NOT NULL,
  target         VARCHAR(16) NOT NULL,     -- rentals / returns
  rmse           DOUBLE DEFAULT NULL,
  mae            DOUBLE DEFAULT NULL,
  r2             DOUBLE DEFAULT NULL,
  train_seconds  INT DEFAULT NULL,
  PRIMARY KEY (model, target)
) ENGINE=InnoDB COMMENT='模型评估';

CREATE TABLE IF NOT EXISTS cluster_result (
  station_id    VARCHAR(16) PRIMARY KEY,
  cluster_id    INT NOT NULL,
  cluster_label VARCHAR(32) DEFAULT NULL,
  KEY idx_cluster (cluster_id)
) ENGINE=InnoDB COMMENT='地理聚类结果（KMeans）';

-- 旧库的 station_info 只有 cluster_id / capacity，缺 cluster_label（W4 簇语义标签回填需要）
SET @has_label := (SELECT COUNT(*) FROM information_schema.columns
                   WHERE table_schema = 'bikesched' AND table_name = 'station_info'
                     AND column_name = 'cluster_label');
SET @stmt := IF(@has_label = 0,
  'ALTER TABLE station_info ADD COLUMN cluster_label VARCHAR(32) DEFAULT NULL COMMENT ''簇语义标签（W4 回填）'' AFTER cluster_id',
  'DO 0');
PREPARE s FROM @stmt; EXECUTE s; DEALLOCATE PREPARE s;

-- ---------- 1. 调度清单：旧结构无 plan_type / distance_km / 主键，原地 ALTER 无法补主键，直接重建 ----------
-- ⚠️ rebalance_plan 是 W4 结果表，此前从未写入数据；若已手工写入过调度结果，请先备份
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

-- ---------- 2. 调度方案对比指标 ----------
CREATE TABLE IF NOT EXISTS rebalance_eval (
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

-- ---------- 3. 骑行社区（Louvain）----------
CREATE TABLE IF NOT EXISTS station_community (
  station_id      VARCHAR(16) NOT NULL,
  community_id    INT NOT NULL,
  community_label VARCHAR(32) DEFAULT NULL,
  PRIMARY KEY (station_id),
  KEY idx_community (community_id)
) ENGINE=InnoDB COMMENT='按骑行流向划分的站点社区（与 cluster_result 互为对照图层；community_id=-1 表示不在关系网内的孤立站点）';

-- ---------- 4. 两种站点划分的质量对比 ----------
CREATE TABLE IF NOT EXISTS community_eval (
  method           VARCHAR(8) NOT NULL COMMENT 'geo=地理聚类 / flow=网络社区',
  community_count  INT DEFAULT NULL,
  modularity       DOUBLE DEFAULT NULL COMMENT '该划分在 OD 图上的模块度（越高说明社区内连接越紧密）',
  intra_flow_ratio DOUBLE DEFAULT NULL COMMENT '社区内部骑行量占总骑行量的比例',
  station_count    INT DEFAULT NULL,
  PRIMARY KEY (method)
) ENGINE=InnoDB COMMENT='两种站点划分在同一张 OD 图上的质量对比';

SELECT table_name FROM information_schema.tables
WHERE table_schema = 'bikesched'
  AND table_name IN ('predict_result', 'model_eval', 'cluster_result', 'rebalance_plan',
                     'rebalance_eval', 'station_community', 'community_eval');
