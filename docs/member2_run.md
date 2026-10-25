# 成员2：数据核查、特征工程、预测与聚类

## 输入和环境

主程序：`ml/demand_pipeline.py`，使用 PySpark DataFrame / ML Pipeline。
在已有 Ubuntu Spark 环境中用 spark-submit 运行最稳妥；本机验证版本为 PySpark 4.0.1（运行结果另见实际报告）。
输入为解压后的 `station_hour_dense/` 目录和 `weather_hour.csv`。不修改数据库。
站点坐标沿用 `etl/spark/agg_station_hour.py` 的 geohash 中心解码，不依赖站点名称或车桩容量。

```bash
spark-submit --master 'local[4]' --driver-memory 4g \
  ml/demand_pipeline.py \
  --dense data_packages/station_hour_dense \
  --weather data_packages/weather_hour.csv \
  --stage audit
```

无 Spark 时可先精确核查整个压缩包（需要 numpy、pandas、pyarrow）：

```bash
python ml/audit_package.py --package data_packages/station_hour_dense_parquet.zip \
  --weather data_packages/weather_hour.csv
```

## 小样本到全量

先保留按 station_id 排序的20个站点及其完整时间序列，运行六组模型和 KMeans：

```bash
spark-submit --master 'local[4]' --driver-memory 4g ml/demand_pipeline.py \
  --dense data_packages/station_hour_dense --weather data_packages/weather_hour.csv \
  --station-limit 20 --quick --k-values 2 3 4 \
  --output artifacts/smoke --models artifacts/smoke/models
```

全量去掉 `--station-limit` 和 `--quick`，使用独立输出目录，避免覆盖小样本记录。
默认每组尝试两组参数，仅使用验证集 RMSE 选择；不是大规模网格搜索。
支持 `--stage audit|features|train|cluster|all`；每种模式先核查输入。
`--models-to-train lr` 可只跑基线。`--models hdfs://localhost:9000/user/hadoop/bikeshare/models/member2`
可保存到 HDFS；`--output` 需为驱动端可访问的本地路径（含 JSON 实验记录）。

本机已配置项目内的 `.runtime`（PySpark）和 `.runtime-linux`（WSL NumPy/SciPy），不修改系统 Python。
Windows 缺少 Hadoop 原生库，完整读写使用 WSL Ubuntu-24.04，实际执行命令为：

```powershell
wsl -d Ubuntu-24.04 -- bash '/mnt/d/5th semester/bikeshare/scripts/run_member2_wsl.sh' --dense data_packages/station_hour_dense --weather '/mnt/d/5th semester/bigdata/数据文件/数据文件/weather_hour.csv' --output artifacts/member2_full --models artifacts/member2_full/models
```

`scripts/run_member2_wsl.sh` 固定使用4个本地核、4GB驱动内存、8个shuffle分区。
迁移到已有集群时直接使用上方 spark-submit 命令，不依赖本机 `.runtime`。

## 时间与评估口径

- 全部小时按 Asia/Shanghai 解析；源时间不当作 UTC 再转换。
- 训练：第一批168小时作为 lag 预热后，到6月16日23:00。
- 验证：6月17日00:00到6月23日23:00。
- 测试：6月24日00:00到6月30日23:00，每站168点；不使用7月1日标签。
- 所有 lag 按站点排序，滑动均值窗口为 `[-3,-1]`、`[-24,-1]`。
- 站点均值、StandardScaler 和 KMeans 只拟合6月17日前数据。模型选择后不再用验证集重训，保持统一训练截止点。
- 时间使用周期 sin/cos 和周末标记；不将原始站点字符串当连续数字。
- 不将当小时 rentals、returns、net_flow 放入特征向量。
- 历史 lag 使用此前已观测小时的真实值，属于**滚动一步历史回测**；跨小时测试真值会作为后续小时历史输入。
- 同小时天气是历史实测天气，属于已知天气条件下的回测；不是已验证可上线的天气预报输入。
- 预测截零，按 Spark round HALF_UP 取整数；验证选择和最终指标都在同样处理后的值上计算。
- RMSE/MAE/R² 为所有站点小时记录合并后的指标；常量标签导致 R² 不可定义时写空值。
- train_seconds 是该模型目标全部候选拟合及验证总耗时，不含最终测试评估和模型导出。

## 输出与交接

- `data_audit.json`：站点数、行数、唯一性、边界、非负整数、天气覆盖检查。
- `feature_manifest.json` / `split.json`：特征顺序和固定时间边界、各集合样本量。
- `tuning.json` / `selected_*.json`：验证指标和选择参数。
- `models/`：六个已拟合的 PipelineModel、训练站点均值、KMeans 及其缩放模型。
- `predict_result/`：CSV长表，六组全量总计5,040,000行。
- `model_eval/`：CSV六行。
- `cluster_result/`：CSV每站一行，可同时用于回填 station_info 的簇字段。
- `cluster_profiles/`：每簇24小时平均租还曲线。
- `cluster_selection.json`：各 K 的轮廓系数、训练代价（肘部法参考）、簇规模、特征与画像。

Spark CSV 输出为包含一个 `part-*.csv` 的目录，忽略 `_SUCCESS` 和校验文件。
小样本文件仅供验证流程，不能交给成员1作为全量结果。
全量交付前检查主键唯一、三模型和两目标齐全、实际值与源数据一致。

独立验收脚本逐条对比源 Parquet 的测试真值，检查主键和完整覆盖，并从导出CSV重新计算全部指标：

```bash
python ml/verify_results.py --dense data_packages/station_hour_dense --output artifacts/member2_full
```

验收结果写入输出目录的 `delivery_verification.json`。
全量验收通过后可生成便于发给成员1/3的结果包（含干净文件名的CSV、实验记录、回填SQL、SHA256）：

```bash
python ml/package_results.py --output artifacts/member2_full --zip artifacts/member2_delivery.zip
```

打包脚本拒绝小样本结果；训练模型保留在 `artifacts/member2_full/models/`，不混入CSV交接包。
20站点小样本已实际通过：20,160行预测、6行评估、20行聚类，真值与重算指标一致。
全量核查见 `artifacts/member2/package_audit.json`：9,880,000行、5000站、1976小时，无重复/缺失/负需求，天气完整。

K 默认候选4/6/8/10，以训练期轮廓系数最高者自动初选，最终应结合代价曲线、簇规模和画像人工复核。
每个聚类特征独立标准化：2个坐标、24个小时需求占比、1个净流出率；这意味着形状特征维度多于地理特征。
画像由早高峰7~9时和晚高峰17~19时净流向生成；阈值为日均租还总量的1%，不推断真实土地用途。
当前预测基线不依赖簇号，避免未选定 K 时阻塞模型；后续可增加训练期拟合的簇特征并做对照实验。

成员1导入三份CSV并回填 station_info 后：运行调度脚本及社区 geo 评估；成员3重启 Flask 清画像缓存并检查数据来源。
站点回填可使用 `sql/update_station_clusters.sql`，仅更新簇字段，不重建表。
调度使用滚动回测预测的当日聚合，应在演示中注明历史回测，不能声称是日初可获得的全天预测。

API与表结构以 `docs/api_contract.md`、`sql/create_tables.sql` 为准。
Spark ML参考：https://spark.apache.org/docs/latest/ml-classification-regression.html

## 2026-10-25 全量运行与验收结果

在本机 WSL Ubuntu-24.04 / Java17 / PySpark4.0.1 运行，训练集7,320,000行，验证与测试各840,000行。
22个预测输入特征；6组模型各比较2组参数。测试指标均以非负、取整后的最终导出值计算：

- LR 租车：RMSE 6.7204，MAE 3.4322，R² 0.7677。
- RF 租车：RMSE 7.3551，MAE 3.4673，R² 0.7217。
- GBT 租车：RMSE 7.1532，MAE 3.4050，R² 0.7368。
- LR 还车：RMSE 6.4586，MAE 3.1937，R² 0.8010。
- RF 还车：RMSE 7.3004，MAE 3.2973，R² 0.7457。
- GBT 还车：RMSE 7.2406，MAE 3.2715，R² 0.7499。

RMSE/MAE单位为辆次/站点小时。当前候选参数下，LR两个目标的测试RMSE最低；租车GBT的测试MAE略低。
不据此宣称模型家族的普遍优劣，也未根据测试分数重新调参。
租车验证RMSE为GBT 7.5108、LR 7.5204、RF 7.8506；还车为LR 7.4481、GBT 7.9159、RF 8.0297。
如果要根据本轮实验选择后续使用模型，应事先遵守验证集口径，而不追选测试集赢家。

KMeans候选为4、6、8、10，Spark默认平方欧氏距离轮廓系数分别为0.24365、0.12863、0.15272、0.16357。
选择候选中轮廓最高的K=4；簇0/1/2/3站点数为728/998/1706/1568，无特别小的簇。
K=10出现26站的小簇；训练代价随K增加下降，但未显示足以推翻轮廓与规模判断的明确拐点。
四簇平均需求峰值均在8时；簇0/2早高峰净流出、晚高峰净流入，簇1/3方向相反。
因此画像归为两类需求模式，簇号保留空间及全天曲线细分；不强行赋予四种不同的土地用途。
0.244的轮廓系数表示该分群仍有重叠，应作为探索性分区解释，不声称边界非常清晰。

独立验收 `artifacts/member2_full/delivery_verification.json` 已通过：
预测5,040,000行、主键唯一、168小时覆盖完整、actual_value逐条匹配源数据、全部指标重算一致、聚类5000行。
模型和缩放器保存在 `artifacts/member2_full/models/`，当前没有上传HDFS或写入MySQL。
全量Python计算与结果输出完成；运行途中调整外层shell日志配置曾导致其结束时EOF错误，
修正后的启动脚本已用 `--check-env` 独立通过语法和运行依赖检查，结果CSV另行完成上述全量验收。
