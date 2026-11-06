USE bikesched;
CREATE TABLE IF NOT EXISTS model_importance (
 model VARCHAR(16),target VARCHAR(16),feature VARCHAR(64),importance DOUBLE,
 PRIMARY KEY(model,target,feature)
);
CREATE TABLE IF NOT EXISTS model_error (
 model VARCHAR(16),target VARCHAR(16),group_type VARCHAR(32),`group` VARCHAR(32),mae DOUBLE,n BIGINT,
 PRIMARY KEY(model,target,group_type,`group`)
);
-- This script never modifies predict_result/model_eval.
START TRANSACTION;
DELETE FROM model_importance;
LOAD DATA LOCAL INFILE 'data_packages/model_analysis_results/model_importance.csv'
INTO TABLE model_importance CHARACTER SET utf8mb4 FIELDS TERMINATED BY ','
OPTIONALLY ENCLOSED BY '"' LINES TERMINATED BY '\n' IGNORE 1 LINES
(model,target,feature,importance);
DELETE FROM model_error;
LOAD DATA LOCAL INFILE 'data_packages/model_analysis_results/model_error_breakdown.csv'
INTO TABLE model_error CHARACTER SET utf8mb4 FIELDS TERMINATED BY ','
OPTIONALLY ENCLOSED BY '"' LINES TERMINATED BY '\n' IGNORE 1 LINES
(model,target,group_type,`group`,mae,n);
COMMIT;
