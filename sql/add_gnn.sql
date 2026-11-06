USE bikesched;
CREATE TABLE IF NOT EXISTS station_similar (
 station_id VARCHAR(16) NOT NULL, `rank` INT NOT NULL,
 similar_station_id VARCHAR(16) NOT NULL, score DOUBLE NOT NULL,
 PRIMARY KEY(station_id,`rank`), UNIQUE KEY pair_unique(station_id,similar_station_id)
);
CREATE TABLE IF NOT EXISTS station_embedding_2d (
 station_id VARCHAR(16) PRIMARY KEY, x DOUBLE NOT NULL,y DOUBLE NOT NULL
);
-- Execute from repository root; CSVs are client-local files. Only these new tables are replaced.
START TRANSACTION;
DELETE FROM station_similar;
LOAD DATA LOCAL INFILE 'data_packages/gnn_results/station_similar.csv'
INTO TABLE station_similar CHARACTER SET utf8mb4 FIELDS TERMINATED BY ','
OPTIONALLY ENCLOSED BY '"' LINES TERMINATED BY '\n' IGNORE 1 LINES
(station_id,`rank`,similar_station_id,score);
DELETE FROM station_embedding_2d;
LOAD DATA LOCAL INFILE 'data_packages/gnn_results/station_embedding_2d.csv'
INTO TABLE station_embedding_2d CHARACTER SET utf8mb4 FIELDS TERMINATED BY ','
OPTIONALLY ENCLOSED BY '"' LINES TERMINATED BY '\n' IGNORE 1 LINES
(station_id,x,y,@cluster_id);
COMMIT;
