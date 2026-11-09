# 成员2 F1/F5 结果下载

本目录直接随 Git 分支分发以下交付物，无需另找群文件。

- member1_import_3csv_latest.zip：本次26特征重训的精简入库包，仅包含 predict_result.csv（504万行）、model_eval.csv（6行）、cluster_result.csv（5000行）。聚类沿用原K=4，本次只重训预测。
- member2_w6_delivery.zip：F1/F5完整归档，包含GCN模型、5000条64维嵌入、5万条推荐、5000条二维坐标、扩展模型、90条重要性、180组误差、候选预测、SQL及生成时的源码快照。
- member2_w6_delivery.zip.sha256：完整归档的SHA256；包内SHA256.json记录各文件校验值。

给成员1更新原三表，使用第一个包。新增F1/F5功能的数据、模型与导入SQL位于第二个包，不能仅导入原三表就启用新功能。

完整归档生成于2026-11-04，其中源码是实验归档快照；开发和运行使用当前分支的最新代码，保留组员后续F3/F4及界面更新。
最新三表包已经与 artifacts/member2_extended_final 的验收通过结果逐文件哈希比对。

运行说明见 ../docs/member2_w6_run.md，实验分析见 ../docs/model_analysis.md。
新增结果的实际MySQL导入与页面联调仍待可用数据库账号确认；离线训练及校验已通过。
