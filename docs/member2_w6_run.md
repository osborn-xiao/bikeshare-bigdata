# 成员2 W6 交付与运行

F1 运行、模型解释和输出见 `docs/gnn_run.md`。F5最初22特征基线保留在 `artifacts/member2_full/`。
新增4特征：rain_flag（本小时实测降雨≥0.5）、temp_3h_mean、precip_3h_sum（此前3小时，不含当前）、pre_holiday。
pre_holiday表示项目ETL日历中假期块开始前1或2天；仅使用已知日历，不用未来需求或未来天气。
训练期均值和缩放器仅使用6月17日之前数据。天气是历史实测，评估仍为滚动一步历史回测。

```powershell
wsl -d Ubuntu-24.04 -- bash '/mnt/d/5th semester/bikeshare/scripts/run_member2_wsl.sh' --dense data_packages/station_hour_dense --weather '/mnt/d/5th semester/bigdata/数据文件/数据文件/weather_hour.csv' --stage train --extended --output artifacts/member2_extended_final --models artifacts/member2_extended_final/models
python ml/verify_model_analysis.py
python ml/finalize_enhancements.py
```

上述全量实验不覆盖旧模型/预测。仅使用验证集在相同候选网格上选参数；扩展无提升时也保留真实结果。
重要性按模型和target分开，LR取标准化系数绝对值归一化，树模型取原生重要性；每组Top15。
误差按hour/weekend/flow_quantile分组，训练期站点平均流量排序分位，固定平局顺序为station_id。
每模型每目标每种分组样本数合计840000；共180组误差、90条重要性。
`verify_model_analysis.py`从预测CSV独立流式重算MAE，不能用“文件存在”代替验收。

结果导出为 `data_packages/model_analysis_results/` 的平铺CSV，使用 `sql/add_model_analysis.sql` 独立导入。
F1使用 `sql/add_gnn.sql`。两份SQL均需从仓库根目录运行，数据库客户端需要local_infile能力。
只替换四张新增表，不改旧预测、评估、站点聚类或调度数据。
新CSV和脚本在同一台MySQL客户端电脑上；如果服务器禁用了local_infile，可用下方Python导入器批量写入。

接口：`/api/station/similar`、`/api/cluster?method=embedding`、`/api/model/analysis`。
新增区块读取真实结果；缺表时HTTP503并显示错误，两表存在但为空时不显示分析图。
`/api/sources.enhancements` 表示新表可用状态，不改变原页面source定义。

测试：`python ml/test_gnn_graph.py`、`python ml/test_demand_pipeline.py`、`python backend/test_member2.py`，前端`npm run build`。
接口测试替代不了真实MySQL联调，实库验收记录应另存并明确实际环境。
最终分发包为 `artifacts/member2_w6_delivery.zip`，含图、GCN检查点、嵌入、推荐、扩展模型与候选预测、分析结果及SQL。
