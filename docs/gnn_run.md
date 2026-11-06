# F1：静态骑行图上的相似站点

输入为成员1的 `station_edge.zip`、既有 `station_hour_dense/` 和已交付的5000站点 `cluster_result`。
无需访问成员1虚拟机即可训练；数据库导入和实际页面验收需要本机可用的 MySQL。

```powershell
$clusterCsv=(Get-ChildItem artifacts/member2_full/cluster_result -Filter '*.csv').FullName
python ml/gnn_graph_build.py --edges 'D:\5th semester\bigdata\station_edge.zip' --clusters $clusterCsv
python ml/gnn_station_graph.py --dense data_packages/station_hour_dense
python ml/test_gnn_graph.py
```

依赖：numpy、pandas、pyarrow、scipy、torch（CPU可用）。脚本只使用PyTorch稀疏矩阵，不需要PyG。
`gnn_station_graph.py --stage export` 重新加载已有 `gcn.pt` 导出；默认训练200轮，固定种子42，验证重构误差30轮无改善提前停止。

节点特征27维：2个网格中心坐标、24小时归一化需求画像、1个净流出率。
画像与标准化严格使用 `<2021-06-17 00:00` 的记录，坐标由原项目相同的geohash解码得到。
图是全观测窗口汇总的无向加权静态图：去自环，双向相加后保留权重≥3的边，保留5000节点。
两层GCN为27→64→64，第一层ReLU，64维嵌入后接24维线性解码器重构小时画像。
固定20%节点的重构损失用于选择检查点；所有节点的特征与图结构参与消息传播，属于传导式表示学习。
重构验证不是未知节点泛化验证，也不是未来OD预测；画像本身作为输入，不能将重构MSE解释为需求预测误差。

实际全量构图：1,854,916条有向边，删除5000条自环；784,207条无向边，无孤立节点。
实际200轮结果：画像重构MSE约0.00025055，均值画像基线约0.00037788；验证MSE约0.00024126。
Top10的平均过滤后无向OD权重412.13，随机非自身站点为5.78；直接邻居比例95.734%，随机为6.17%。
这些指标都在参与建图的同一张图上计算，不能声称未来联系预测准确率。

输出在 `data_packages/gnn_results/`：

- adjacency.npz、stations.csv、graph_audit.json：图与节点顺序。
- gcn.pt、preprocessing.npz：模型和训练期缩放参数。
- station_embedding.csv：5000×64嵌入。
- station_similar.csv：50000行，逐站10条，排除自身；余弦相似度分数降序。
- station_embedding_2d.csv：5000条PCA二维点，含原geo簇号；坐标不是经纬度。
- evaluation.json、SHA256.json：评估和文件校验。

在仓库根目录、使用有写入权限的数据库账号执行 `sql/add_gnn.sql`，只替换两张新表的内容。
接口为 `/api/station/similar`、`/api/cluster?method=embedding`；站点详情有相似卡片，聚类页有独立嵌入视图开关。
`/api/sources` 的 enhancements 中可查看新增结果是否已导入。
