-- 增量脚本：仅新增 station_community / community_eval 两张表（不触碰已部署的其他表）
-- 执行条件：已跑完 ml/community_detection.py，CSV 在 /home/hadoop/export/
-- 执行：mysql -u bike -pbike123456 --local-infile=1 --default-character-set=utf8mb4 bikesched < add_community.sql

USE bikesched;

CREATE TABLE IF NOT EXISTS station_community (
  station_id      VARCHAR(16) NOT NULL,
  community_id    INT NOT NULL,
  community_label VARCHAR(32) DEFAULT NULL,
  PRIMARY KEY (station_id),
  KEY idx_community (community_id)
) ENGINE=InnoDB COMMENT='按骑行流向划分的站点社区（与 cluster_result 互为对照图层；community_id=-1 表示不在关系网内的孤立站点）';

CREATE TABLE IF NOT EXISTS community_eval (
  method           VARCHAR(8) NOT NULL COMMENT 'geo=地理聚类 / flow=网络社区',
  community_count  INT DEFAULT NULL,
  modularity       DOUBLE DEFAULT NULL COMMENT '该划分在 OD 图上的模块度（越高说明社区内连接越紧密）',
  intra_flow_ratio DOUBLE DEFAULT NULL COMMENT '社区内部骑行量占总骑行量的比例',
  station_count    INT DEFAULT NULL,
  PRIMARY KEY (method)
) ENGINE=InnoDB COMMENT='两种站点划分在同一张 OD 图上的质量对比';

TRUNCATE TABLE station_community;
TRUNCATE TABLE community_eval;

LOAD DATA LOCAL INFILE '/home/hadoop/export/station_community.csv'
INTO TABLE station_community
FIELDS TERMINATED BY ',' OPTIONALLY ENCLOSED BY '"'
LINES TERMINATED BY '\n'
IGNORE 1 LINES
(station_id, community_id, community_label);

LOAD DATA LOCAL INFILE '/home/hadoop/export/community_eval.csv'
INTO TABLE community_eval
FIELDS TERMINATED BY ',' OPTIONALLY ENCLOSED BY '"'
LINES TERMINATED BY '\n'
IGNORE 1 LINES
(method, community_count, modularity, intra_flow_ratio, station_count);

SELECT COUNT(*) AS station_community_rows FROM station_community;
SELECT * FROM community_eval;
