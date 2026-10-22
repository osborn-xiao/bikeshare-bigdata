-- 增量脚本：仅新增 od_flow 表（不触碰已部署的 station_hour / station_info / hotspot_stations / calendar / clean_stat）
-- 执行条件：已跑完 etl/spark/agg_od_flow.py + export_dws.py，CSV 在 /home/hadoop/export/od_flow.csv
-- 执行：mysql -u bike -pbike123456 --local-infile=1 --default-character-set=utf8mb4 bikesched < add_od_flow.sql

USE bikesched;

CREATE TABLE IF NOT EXISTS od_flow (
  from_station VARCHAR(16) NOT NULL,
  to_station   VARCHAR(16) NOT NULL,
  trip_count   BIGINT      NOT NULL DEFAULT 0,
  distance_km  DOUBLE      DEFAULT NULL COMMENT '两 geohash 中心间 haversine 距离',
  PRIMARY KEY (from_station, to_station),
  KEY idx_trip_count (trip_count)
) ENGINE=InnoDB COMMENT='OD 流向 Top 500';

TRUNCATE TABLE od_flow;

LOAD DATA LOCAL INFILE '/home/hadoop/export/od_flow.csv'
INTO TABLE od_flow
FIELDS TERMINATED BY ',' OPTIONALLY ENCLOSED BY '"'
LINES TERMINATED BY '\n'
IGNORE 1 LINES
(from_station, to_station, trip_count, distance_km);

SELECT COUNT(*) AS od_flow_rows FROM od_flow;
