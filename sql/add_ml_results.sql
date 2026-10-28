-- 增量脚本：导入成员2 的算法结果（predict_result / model_eval / cluster_result）
-- 执行条件：3 个 CSV 已上传到 /home/hadoop/export/，且已跑过 sql/migrate_w4.sql 确保结果表存在
-- 执行：mysql -u bike -pbike123456 --local-infile=1 --default-character-set=utf8mb4 bikesched < add_ml_results.sql
-- 注意：只 TRUNCATE 这 3 张结果表，不触碰 station_hour / station_info / od_flow 等基础数据

USE bikesched;

-- ---------- 1. 预测结果（5,040,000 行，长表）----------
TRUNCATE TABLE predict_result;

LOAD DATA LOCAL INFILE '/home/hadoop/export/predict_result.csv'
INTO TABLE predict_result
FIELDS TERMINATED BY ',' OPTIONALLY ENCLOSED BY '"'
LINES TERMINATED BY '\n'
IGNORE 1 LINES
(station_id, dt_hour, model, target, pred_value, actual_value);

-- ---------- 2. 模型评估（6 行）----------
TRUNCATE TABLE model_eval;

LOAD DATA LOCAL INFILE '/home/hadoop/export/model_eval.csv'
INTO TABLE model_eval
FIELDS TERMINATED BY ',' OPTIONALLY ENCLOSED BY '"'
LINES TERMINATED BY '\n'
IGNORE 1 LINES
(model, target, rmse, mae, r2, train_seconds);

-- ---------- 3. 聚类结果（5000 行）----------
TRUNCATE TABLE cluster_result;

LOAD DATA LOCAL INFILE '/home/hadoop/export/cluster_result.csv'
INTO TABLE cluster_result
FIELDS TERMINATED BY ',' OPTIONALLY ENCLOSED BY '"'
LINES TERMINATED BY '\n'
IGNORE 1 LINES
(station_id, cluster_id, cluster_label);

-- ---------- 4. 回填 station_info 的簇字段 ----------
UPDATE station_info AS s
JOIN cluster_result AS c ON c.station_id = s.station_id
SET s.cluster_id = c.cluster_id,
    s.cluster_label = c.cluster_label;

-- ---------- 5. 校验 ----------
SELECT COUNT(*) AS predict_rows,
       COUNT(DISTINCT station_id) AS stations,
       COUNT(DISTINCT dt_hour) AS hours,
       COUNT(DISTINCT model) AS models
FROM predict_result;

SELECT COUNT(*) AS model_eval_rows FROM model_eval;
SELECT COUNT(*) AS cluster_rows FROM cluster_result;

SELECT COUNT(*) AS station_info_clustered
FROM station_info
WHERE cluster_id IS NOT NULL;
