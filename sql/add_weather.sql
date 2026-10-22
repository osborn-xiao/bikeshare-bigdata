-- 增量脚本：仅新增 weather_hour 天气表（不触碰已部署的 station_hour / station_info / hotspot_stations / calendar / clean_stat / od_flow）
-- 执行条件：已跑完 etl/spark/agg_weather_hour.py，CSV 在 /home/hadoop/export/weather_hour.csv
-- 执行：mysql -u bike -pbike123456 --local-infile=1 --default-character-set=utf8mb4 bikesched < add_weather.sql

USE bikesched;

CREATE TABLE IF NOT EXISTS weather_hour (
  dt_hour       DATETIME     NOT NULL COMMENT '小时时间片（本地时间，与骑行数据同口径）',
  temp          DECIMAL(5,2) DEFAULT NULL COMMENT '气温 ℃（2m）',
  humidity      TINYINT      DEFAULT NULL COMMENT '相对湿度 %（2m）',
  precipitation DECIMAL(6,2) DEFAULT NULL COMMENT '小时降水量 mm',
  wind          DECIMAL(6,2) DEFAULT NULL COMMENT '10m 风速 km/h',
  weather_code  SMALLINT     DEFAULT NULL COMMENT 'WMO 天气代码（open-meteo）',
  weather_level TINYINT      DEFAULT NULL COMMENT '0=晴/少云 1=多云/阴/雾 2=雨 3=大雨/雷暴',
  PRIMARY KEY (dt_hour)
) ENGINE=InnoDB COMMENT='逐小时天气表（1976 小时，与 station_hour_dense 观测窗口对齐）';

TRUNCATE TABLE weather_hour;

LOAD DATA LOCAL INFILE '/home/hadoop/export/weather_hour.csv'
INTO TABLE weather_hour
FIELDS TERMINATED BY ',' OPTIONALLY ENCLOSED BY '"'
LINES TERMINATED BY '\n'
IGNORE 1 LINES
(dt_hour, temp, humidity, precipitation, wind, weather_code, weather_level);

SELECT COUNT(*) AS weather_hour_rows,
       MIN(dt_hour) AS min_hour,
       MAX(dt_hour) AS max_hour
FROM weather_hour;
