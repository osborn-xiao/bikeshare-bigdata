-- 将 /home/hadoop/export 下的 CSV 批量导入 bikesched 库
-- 执行：mysql -u bike -pbike123456 --local-infile=1 --default-character-set=utf8mb4 bikesched < load_data.sql
--
-- ⚠️  本脚本是"全量初始化"脚本，会 TRUNCATE 以下表：
--        station_hour, station_info, hotspot_stations, calendar, od_flow
--      其中 station_info 的 cluster_id / cluster_label / capacity 三列
--      是成员2 在 W4 聚类环节回填的，本脚本会把它们一并清零（恢复 NULL）。
--
--      如果成员2 已经回填了聚类结果或写入了 predict_result / rebalance_plan /
--      cluster_result / model_eval，执行本脚本前必须：
--        1) 确认不需要保留这些下游结果（或先备份）
--        2) 明确这是"全库重建"场景，不是日常补充数据
--
-- 日常补充/增量：请用 sql/add_od_flow.sql（仅处理 od_flow 单表，不 TRUNCATE 他表）。
-- 只改某张表时，手动写单表 LOAD DATA 语句，不要跑本脚本。

USE bikesched;

TRUNCATE TABLE station_hour;
TRUNCATE TABLE station_info;
TRUNCATE TABLE hotspot_stations;
TRUNCATE TABLE calendar;
TRUNCATE TABLE od_flow;

LOAD DATA LOCAL INFILE '/home/hadoop/export/station_hour.csv'
INTO TABLE station_hour
FIELDS TERMINATED BY ',' OPTIONALLY ENCLOSED BY '"'
LINES TERMINATED BY '\n'
IGNORE 1 LINES
(station_id, dt_hour, rentals, returns, net_flow);

LOAD DATA LOCAL INFILE '/home/hadoop/export/station_info.csv'
INTO TABLE station_info
FIELDS TERMINATED BY ',' OPTIONALLY ENCLOSED BY '"'
LINES TERMINATED BY '\n'
IGNORE 1 LINES
(station_id, lat, lng, total_trips);

LOAD DATA LOCAL INFILE '/home/hadoop/export/hotspot_stations.csv'
INTO TABLE hotspot_stations
FIELDS TERMINATED BY ',' OPTIONALLY ENCLOSED BY '"'
LINES TERMINATED BY '\n'
IGNORE 1 LINES
(station_id, trips);

LOAD DATA LOCAL INFILE '/home/hadoop/export/calendar.csv'
INTO TABLE calendar
FIELDS TERMINATED BY ',' OPTIONALLY ENCLOSED BY '"'
LINES TERMINATED BY '\n'
IGNORE 1 LINES
(`date`, weekday, is_weekend, is_holiday, season);

LOAD DATA LOCAL INFILE '/home/hadoop/export/od_flow.csv'
INTO TABLE od_flow
FIELDS TERMINATED BY ',' OPTIONALLY ENCLOSED BY '"'
LINES TERMINATED BY '\n'
IGNORE 1 LINES
(from_station, to_station, trip_count, distance_km);

SELECT 'station_hour' AS tbl, COUNT(*) AS rows_cnt FROM station_hour
UNION ALL SELECT 'station_info', COUNT(*) FROM station_info
UNION ALL SELECT 'hotspot_stations', COUNT(*) FROM hotspot_stations
UNION ALL SELECT 'calendar', COUNT(*) FROM calendar
UNION ALL SELECT 'od_flow', COUNT(*) FROM od_flow;
