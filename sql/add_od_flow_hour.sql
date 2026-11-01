-- ===== W6 F2 增强：OD 流向小时聚合表（Top500 站对 × 小时行程数）=====
-- 产出：etl/spark/agg_od_hour.py（spark-submit，详见文件头注释）
-- 用途：检索页 /api/search 的 OD 分支支持时间词（早高峰/晚高峰/工作日/周末/日期），
--       语义 = 所选时段内各站对的行程合计；ES 索引 bikesched_od_hour 由本表同步。
-- 执行方式（VM 上，CSV 就绪后）：
--   mysql -u bike -pbike123456 --local-infile=1 bikesched < sql/add_od_flow_hour.sql
-- 口径：站对范围与 od_flow 完全一致（全窗口 Top500 有向对）；dt_hour 为出发小时。

USE bikesched;

CREATE TABLE IF NOT EXISTS od_flow_hour (
  from_station VARCHAR(16) NOT NULL COMMENT '起点站（Top500 对内）',
  to_station   VARCHAR(16) NOT NULL COMMENT '终点站（Top500 对内）',
  dt_hour      DATETIME    NOT NULL COMMENT '小时时间片（出发小时）',
  trip_count   INT         NOT NULL DEFAULT 0 COMMENT '该对在该小时的行程数',
  PRIMARY KEY (from_station, to_station, dt_hour),
  KEY idx_dt_hour (dt_hour)
) ENGINE=InnoDB COMMENT='OD 流向小时聚合（Top500 站对 × 小时，W6 F2）';

TRUNCATE TABLE od_flow_hour;
LOAD DATA LOCAL INFILE '/home/hadoop/export/od_flow_hour.csv'
INTO TABLE od_flow_hour
FIELDS TERMINATED BY ',' OPTIONALLY ENCLOSED BY '"'
LINES TERMINATED BY '\n'
IGNORE 1 LINES
(from_station, to_station, dt_hour, trip_count, @distance);

SELECT COUNT(*) AS od_flow_hour_rows FROM od_flow_hour;
SELECT from_station, to_station, dt_hour, trip_count FROM od_flow_hour ORDER BY trip_count DESC LIMIT 5;
