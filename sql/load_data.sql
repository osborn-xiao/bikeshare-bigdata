-- 将 /home/hadoop/export 下的 CSV 批量导入 bikesched 库
-- 执行：mysql -u bike -pbike123456 --local-infile=1 --default-character-set=utf8mb4 bikesched < load_data.sql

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
