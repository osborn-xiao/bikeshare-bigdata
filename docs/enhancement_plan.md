# W6 答辩补强计划：五项功能增强

> 目标：对标优秀作业案例（微博项目 = GCN 好友发现 + 三路推荐 + HBase/ES 搜索 + LLM 应用），
> 在现有「预测 → 聚类 → 调度」管线之上补齐 5 个功能模块。
> 原则：**不动已有 9 个页面的现有功能**，所有增强以"新增页面 / 新增卡片 / 新增接口"方式叠加，改坏了随时可回退。
> 排期：**2026-11-01（周日）~ 11-07（周六）**，与 W6 PPT 周并行。每项都标了主责人，配合方式见第七节分工矩阵。
> 更新：2026-10-31 分工修订——**三人机器互不相通，一个功能整项只归一个人**（该功能的数据、脚本、接口、前端全由同一人完成，避免跨人拆分）；**F3 LLM 归成员3，不分配给成员1**。F1/F2/F5 沿用：F1+F5 → 成员2，F2 → 成员1。D0 已提前完成。

---

## 〇、总览

| # | 功能 | 用户能看到什么 | 主责（整项含接口与前端） | 预估工作量 | 优先级 |
|---|------|--------------|------|-----------|--------|
| F1 | GNN 图神经网络：相似站点推荐 + 嵌入可视化 | 输入站点 → 返回骑行模式最相似的 Top10 站点；聚类页新增嵌入散点图 | **成员2** | 2.5 天 | ★★★（技术含金量最高） |
| F2 | Elasticsearch 搜索模块 | 新增"搜索"页：关键词毫秒级检索站点/时段/OD 记录，模糊匹配 + 分页 + 高亮 | **成员1** | 2 天 | ★★★（独立新技术点） |
| F3 | LLM 自动生成簇画像标签 | 聚类页每个簇/社区显示 AI 生成的中文画像（如"居住区通勤簇：早 8 点租出均值 25.7 辆/站"） | **成员3** | 0.5~1 天 | ★★★（成本最低、演示效果好） |
| F4 | 站点即时诊断（在线交互） | 站点详情页点"诊断"→ 实时返回未来 24h 曲线 + 缺口结论 + 调车建议清单 | **成员3** | 1.5 天 | ★★（演示闭环） |
| F5 | 特征扩展 + 误差分析 | 模型评估页新增特征重要性图 + 分时段误差图；文档解释"为什么 LR 优于 RF/GBT" | **成员2** | 1.5 天 | ★★★（答辩防守必备） |
| ~~D0~~ | ~~结果入库~~ | ~~前端 5 个 mock 页面全部翻绿~~ | **✅ 已提前完成（10-30）**：成员2 结果已导入 VM，`mock_count=0`，9 个页面全部 `db` | — | 已闭环 |

> 依赖关系：D0 已完成 → F4 直接可做；F1/F3/F5 相互独立；F2 独立。
> 负载核算：成员1 = F2 ≈ 2 天 + **W6 集成回归与合并仲裁**；成员2 = F1 2.5 天 + F5 1.5 天 ≈ **4 天**（两项都是算法核心，无法外移，是最重的一人）；成员3 = F3 0.5~1 天 + F4 1.5 天 ≈ 2~2.5 天。
> **git 协作约定**（机器互不相通）：各自在本地克隆上开发整项功能后合并；共享文件（`backend/app.py`、前端路由、`api_contract.md`）只改自己功能对应的区块——五项功能各自新增独立接口函数 / 独立 .vue 文件或卡片区块，冲突预期最小。
> 砍单顺序（时间不够时从后往前砍）：F5 的 POI 特征（已确认砍，见第六节）→ F4 的"任意日期重推理"stretch → F1 的 GCN 换 Node2Vec 降级（成员2 自行切换，风险最低）。

---

## 一、D0：成员2 结果入库（✅ 已完成，仅存档）

**实际完成情况（2026-10-30）**：
- `data_packages/w5_ml_results/` 已通过 `load_results.sql` 导入 **VM 线上库**：`predict_result` 5,040,000 行 / `model_eval` 6 行 / `cluster_result` 5000 行 / `station_community` 5000 行 / `community_eval` 2 行（flow+geo）/ `rebalance_plan` 5,493 行 / `rebalance_eval` 2 行
- 验收通过：`/api/sources` 返回 `mock_count: 0`，9 个页面全部 `db`（LR 默认模型、聚类 geo/flow、调度两方案对比均已实测）
- 顺手完成：`station_hour` 两个覆盖索引 `idx_dt_rh` / `idx_station_dt_rh`（否则总览/趋势/热力图对 8,685,665 行全表聚合要 2~5 分钟、前端 120s 超时），已写进 `load_results.sql` 末尾
- ⚠️ 环境事实：**本机 WSL 库起不来**（VMware 与 Hyper-V 冲突，`HCS_E_SERVICE_NOT_AVAILABLE`），本机开发/演示统一走 **SSH 隧道**：`ssh -N -L 3307:127.0.0.1:3306 hadoop@192.168.223.136`，后端 `BIKESCHED_DB_PORT=3307`。**虚拟机必须开机**，否则所有接口 500

---

## 二、F1：GNN 相似站点推荐 + 嵌入可视化

### 功能描述（用户视角）
1. **站点详情页**新增"相似站点"卡片：展示当前站点的 Top10 相似站点（展示名 + 相似度分数），含义是"骑行时空模式最接近的站点"——运营上可用于参照补车策略。
2. **聚类分析页**新增"嵌入视图"图层切换项：全部 5000 站点按 GNN 学到的 64 维嵌入做 PCA 降到 2 维画散点，颜色沿用地理簇着色——能直观看出"骑行关系远近"与"地理远近"的差异。

### 分工（整项归成员2：数据管道、模型、入库、接口、前端一人完成）
| 环节 | 说明 |
|---|---|
| 图构建脚本（`/dws/station_edge` → 无向加权图，w≥3，去自环） | 复用 `community_detection.py` 的同款构图逻辑（成员2 直接读仓库代码） |
| 节点初始特征（27维：坐标2+小时分布24+净流出率1） | 从 `cluster_result` + 站点网格坐标 + dense 表训练期均值拼出 |
| GCN 两层（隐藏 64 维，重构 24h 画像，MSE）训练 + 评估 | 训练窗口 < 2021-06-17 00:00（与预测切分一致）；产出 64 维 embedding + 评估数字 |
| 降级预案：Node2Vec / 谱聚类出 64 维 embedding | PyG 装不上或不收敛即切换，功能展示不变，答辩话术改"图表示学习" |
| 相似度 Top10 预计算 + PCA 2D + `sql/add_gnn.sql` 入库 | 全 SQL/numpy 后处理 |
| 接口 + 前端（相似卡片 / 嵌入图层） | 契约 §14 已预登记，复用现有 ChartBox / MockBadge 机制 |

### 技术方案
- **图构建**：节点 = 5000 个热点站点；边 = OD 有向流（HDFS `/dws/station_edge`，1,854,916 对），无向化 `w(a,b) = trips(a→b) + trips(b→a)`，过滤 `w < 3` 的偶发边（与 community_detection.py 口径一致，约 78.4 万条无向边）。
- **模型**：两层 GCN（隐藏 64 维），训练目标 = 从图结构+初始特征**重构站点的 24h 需求画像**（MSE，监督信号来自 dense 表的训练期均值，截止 < 2021-06-17 00:00）。第二层输出64维，再接24维解码器。边表为全窗口静态图，不能将同图检索指标称为未来联系预测效果。
- **相似度**：embedding 余弦相似度 Top10，全量预计算写入 MySQL（5000 × 10 行），前端查表即秒回。
- **评估指标**（答辩用，成员2 出数字）：Top10 相似站点的**平均真实 OD 流量** vs 全局随机站点的平均 OD 流量（应显著更高）；Top10 落在同一直接 OD 邻居集合的比例。
- **可视化**：embedding PCA 2 维 → CSV（station_id, x, y, cluster_id）。

### 交付物（全部成员2）
| 类型 | 路径 | 说明 |
|---|---|---|
| 图构建脚本 | `ml/gnn_graph_build.py` | 边表 + 节点特征 CSV，输出 `data_packages/gnn_results/` |
| 训练脚本 | `ml/gnn_station_graph.py` | `--stage train/export`，读图与特征，输出 embedding CSV |
| 单元测试 | `ml/test_gnn_graph.py` | 边权对称、过滤、相似度矩阵归一化断言 |
| 建表导入 | `sql/add_gnn.sql` | `station_similar(station_id, rank, similar_station_id, score)`；`station_embedding_2d(station_id, x, y)` |
| API + 前端 | 契约见 api_contract.md **§14（已预登记）** | StationDetail.vue 相似卡片；Cluster.vue 第三个图层（复用 ChartBox / MockBadge 机制） |

### 环境与风险
- **建图输入已就绪**：全量有向 OD 边 1,854,916 对已随 `station_edge.zip`（11 MB）分发给成员2（2026-10-31 从 VM HDFS 导出，`etl/spark/export_station_edge.py` 可复现）；节点特征用 `station_hour_dense_parquet.zip` + `weather_hour.csv`（此前已发）。
- WSL 内安装 CPU 版：`pip install torch --index-url https://download.pytorch.org/whl/cpu` + `torch_geometric`（约 300MB，用国内镜像）。
- **降级预案由成员2 自行切换**（见上表）：PyG 装不上或训练不收敛 → Node2Vec / 谱聚类顶上，答辩话术改为"图表示学习"。

---

## 三、F2：Elasticsearch 搜索模块

### 功能描述（用户视角）
新增第 10 个页面「数据检索」：
- 搜索框输入关键词（站点展示名 / 站点 ID / "早高峰" / 日期），毫秒级返回匹配结果；
- 支持中文模糊匹配（IK 分词）、按相关度排序（BM25）、结果分页、关键词高亮；
- 两种检索对象：**站点小时记录**（station_hour × station_info 联合）与 **OD 流向 Top500**；
- 支持简单中文时间词映射："早高峰"→ 7~9 时、"晚高峰"→ 17~19 时、"工作日"→ is_weekend=0 过滤。

### 技术方案
- **部署**：VM Ubuntu 安装 ES 8.x（tar 包，`-Xms1g -Xmx1g`，与 Hadoop/Spark/MySQL 共存；端口 9200 只绑内网）。装 IK 分词器插件（版本必须与 ES 完全一致）。
- **演示拓扑（重要）**：本机后端经 **SSH 隧道 9200 → VM 9200** 访问 ES（与 MySQL 3307 隧道同模式）；演示时两条隧道都必须在。VM 内存不足则 heap 降 512m。
- **索引设计**：
  - `bikesched_station_hour`：约 **869 万文档**（`station_hour` 全量 8,685,665 行；不是稠密表的 988 万——无行程小时不同步），字段 `station_id, display_name, dt_hour, rentals, returns, net_flow, weekday, is_weekend`；`display_name` 用 `ik_max_word`（索引）/`ik_smart`（搜索）；`_id = station_id|dt_hour` 幂等写入。
  - `bikesched_od`：500 文档，全字段。
- **同步管线**：`etl/es/sync_to_es.py`（Python elasticsearch 客户端 + bulk，5000/批），数据源用 `etl/spark/export_dws.py` 已导出的平铺 CSV；展示名在同步时按契约规则（热点站点 0001 序号）生成，与 API 口径一致。
- **查询**：`query_string` + range filter（时段/工作日）+ highlight；"早高峰"等词典映射放后端 `search_dict.py`。

### 交付物
| 类型 | 路径 | 负责 | 说明 |
|---|---|---|---|
| 同步脚本 | `etl/es/sync_to_es.py` | 成员1 | 幂等，可全量/增量（按 dt_hour 范围） |
| 索引模板 | `etl/es/index_template.json` | 成员1 | mapping + analyzer 配置 |
| API + 前端 | `GET /api/search` + `Search.vue`（第 10 页） | 成员1 | 契约见 api_contract.md **§12（已预登记）** |
| 文档 | `docs/es_deploy.md` | 成员1 | 安装步骤、内存参数、隧道拓扑、常见坑 |

> **追加（2026-11-01，成员1，已实现）**：OD 流向增加时间维度——新增 `etl/spark/agg_od_hour.py`
> （DWD 明细 broadcast join Top500 对 → 站对×小时聚合，527,442 行）、MySQL 表 `od_flow_hour`
> （`sql/add_od_flow_hour.sql`）、ES 索引 `bikesched_od_hour`；`type=od` 且 q 含时间词/日期时
> 按时段聚合返回（trip_count = 时段内行程合计，语义见契约 §12 追注），Search 页时间词快捷
> 按钮对 OD 生效并显示"已按所选时段聚合"。起因：OD 表为全窗口聚合无时间字段，时间词在
> OD 检索下恒为 0 条。

### 风险与预案
- VM 内存不足（Hadoop+Spark+MySQL+ES 同机）：ES heap 降 512m 且只索引 station_hour 的**工作日高峰时段子集**（约 300 万文档）；
- IK 插件装不上：退回 `standard` 分词器，中文按字匹配（功能仍可演示，答辩少一个技术点）。

---

## 四、F3：LLM 自动生成簇画像标签（整项归成员3）

### 功能描述（用户视角）
聚类分析页：地理簇（4 个）与骑行社区（18 个）的名称不再是"簇 0 / 社区 3"，而是 AI 生成的中文画像标签 + 一句话描述 + 特征词（如 `居住通勤簇 | 早 8 点租出均值 25.7 辆/站，晚高峰还车集中 | 通勤、潮汐、居住区`）。鼠标悬停或侧边卡片展示。

### 技术方案
- **输入**（喂给大模型的 JSON）：每个簇的 24h 租还均值曲线、站点数、经纬度包围盒、Top5 站点、工作日/周末曲线差异（数据全部来自现有 cluster_profiles / station_community，无需新算）。
- **调用**：`ml/llm_cluster_labels.py`，OpenAI 兼容接口（环境变量 `LLM_BASE_URL / LLM_API_KEY / LLM_MODEL`，通义/文心/GPT 任一；Key 由成员3 自备，与成员1/2 无依赖）；Prompt 要求只输出 JSON `{label, description, tags[]}`；逐簇调用 + 重试 2 次 + JSON 解析失败降级。
- **落库**：`cluster_ai_label(method VARCHAR(8), cluster_id INT, label VARCHAR(64), description VARCHAR(255), tags VARCHAR(255), model VARCHAR(64), generated_at DATETIME)`，脚本幂等（先删后写），SQL 进 `sql/add_ai_label.sql`。
- **降级预案（无 API Key 也能演示）**：内置规则模板生成器——按早/晚峰值小时和净流出率从 6 个预置画像模板中匹配（通勤居住型 / 商务办公型 / 交通枢纽型 / 生活服务型 / 游憩型 / 均衡型），照样"自动生成"，答辩时说明规则版与 LLM 版并存。

### 交付物（全部成员3）
| 类型 | 路径 | 说明 |
|---|---|---|
| 脚本 | `ml/llm_cluster_labels.py` | `--method geo\|flow --provider llm\|template` |
| 建表导入 | `sql/add_ai_label.sql` | + 示例数据 |
| API | `/api/cluster` 返回体扩展 `ai_label / ai_description / ai_tags` | 契约已写入 api_contract.md §7 扩展注记 |
| 前端 | Cluster.vue 簇列表与雷达图标题接入 AI 标签 | 无 Key 时页面照常（用模板标签） |

---

## 五、F4：站点即时诊断（在线推理交互）

### 功能描述（用户视角）
站点详情页新增「即时诊断」卡片：选站点 + 选日期（默认 2021-06-30）+ 选模型（默认 lr），点"诊断"：
1. 实时绘出该站**未来 24h 预测租/还曲线**（数据来自 predict_result，本就存在）；
2. 给出**缺口结论**：`gap = Σ预测租出 − Σ预测还入`，> +5 = 缺车（红）、< −5 = 富余（蓝）、之间 = 正常潮汐（灰）；
3. 缺车时**当场给出调车建议**：按 haversine 距离列出 3km 内的富余站 Top3（站名 + 距离 + 可调辆数），并标注该站是否已被当日 `rebalance_plan` 覆盖；
4. 全程 < 2 秒，答辩现场随机点站演示。

### 技术方案（整项归成员3，SQL 直查现有表）
- 预测曲线直接查 `predict_result`（同 §5 口径）；gap 与 donors 全部 SQL 实现，**口径以契约 §13 注记为准**：`gap = Σ预测租出 − Σ预测还入`、阈值 5、调运半径 3 km，与 `ml/rebalance_optimal.py` 逐字一致（该脚本在仓库里，成员3 直接对照）。
- 一致性自检（答辩加分点）：诊断返回的 `gap_total` 应等于 `rebalance_eval.gap_total`；单站 `covered` 与 `rebalance_plan` 能对上。
- **可选 stretch**：若想复用批量调度代码，可把 gap/配对逻辑抽成纯函数 `ml/rebalance_core.py`（谁做谁维护，非交付必需）；成员2 侧的"训练好的 Pipeline 持久化 + 任意日期重推理"同属 stretch，时间富余再做。

### 交付物（全部成员3）
| 类型 | 路径 | 说明 |
|---|---|---|
| API + 前端 | `GET /api/station/diagnose` + StationDetail.vue 诊断卡片 | 契约见 api_contract.md **§13（已预登记）**；曲线复用 Predict 组件画法，donors 表格 + 状态色 |

---

## 六、F5：特征扩展 + 误差分析

### 功能描述（用户视角）
模型评估页新增两张图：
1. **特征重要性 Top15**（RF/GBT 原生 importance + LR 系数绝对值，分模型 tab）；
2. **分时段误差**：按小时 / 按工作日周末 / 按站点流量分位，展示各模型 MAE 曲线——支撑答辩结论"哪个模型在高峰时段更稳"。
3. 重训后若 R² 提升，指标表自动更新（model_eval 表）。

### 技术方案（特征清单，全部零外部依赖）
| 新特征 | 定义 | 预期作用 |
|---|---|---|
| hour_sin / hour_cos | sin(2πh/24), cos(2πh/24) | 让线性模型学会小时周期 |
| dow_sin / dow_cos | 同上，周期 7 | 周内周期 |
| rain_flag | precip ≥ 0.5mm/h | 雨天抑制骑行 |
| temp_3h_mean / precip_3h_sum | 天气滚动聚合 | 平滑瞬时噪声 |
| rentals_roll24_mean | 过去 24h 租出滚动均值（shift 1） | 比单点 lag_1h 更稳的水平项 |
| pre_holiday | 前 1/2 天是节假日的标记 | 节前出行模式（日历表 is_holiday 已有） |
| ~~POI 密度~~ | ~~OSM 每格网 POI 数~~ | **已确认砍**：时间窗口内无法保证抓取/对齐质量，答辩不提 |

### 误差归因分析（答辩问题的正面回答）
在 `docs/model_analysis.md` 中给出结论段（成员2 撰写），需覆盖：
- lag_1h/24h 特征与目标近似线性关系 → 线性模型已接近该特征集的表达上限；
- 实际训练732万行，验证/测试各84万行；按流量分位检查误差，但不能仅凭测试误差断言树模型过拟合；
- 特征重要性图证明 lag 与"当前小时"主导 → 说明"本任务上树模型没有学到线性之外的交互"。
（以实际跑出的图为准修正措辞，不要先写结论再凑数。）

### 交付物
| 类型 | 路径 | 负责 | 说明 |
|---|---|---|---|
| 管线改造 | `ml/demand_pipeline.py` | 成员2 | feature_frame() 加特征；train() 后导出 importance 与分组误差到 `model_importance.csv` / `model_error_breakdown.csv`；单测补 lag/滚动特征无泄漏断言 |
| 建表导入 | `sql/add_model_analysis.sql`（新表 `model_importance` / `model_error` + 导入） | 成员2 | 独立脚本，不要往 add_ml_results.sql 里追加（那里面 TRUNCATE 着 504 万行大表） |
| API + 前端 | `GET /api/model/analysis` + ModelEval.vue 两张图 | 成员2 | 契约见 api_contract.md **§15（已预登记）** |
| 文档 | `docs/model_analysis.md` | 成员2 | 归因结论 |

---

## 七、分工矩阵（2026-10-31 修订版：一个功能整项归一人）

| 任务 | 成员1（数据工程） | 成员2（算法） | 成员3（系统开发） |
|---|---|---|---|
| ~~D0 结果入库~~ | ✅ 已完成 | — | ✅ 已验收（9 页全 db） |
| F1 GNN | — | **整项**：图构建 → GCN/Node2Vec → 相似度入库 → PCA → 接口 → 前端卡片/图层 | — |
| F2 ES | **整项**：VM 装 ES+IK → 建索引 → 同步 → /api/search → Search.vue → es_deploy.md | — | — |
| F3 LLM | — | — | **整项**：脚本/prompt/模板兜底 → 入库 → 接口字段 → 展示（Key 自备） |
| F4 即时诊断 | — | — | **整项**：SQL 口径 → diagnose 接口 → 诊断卡片 |
| F5 特征+误差 | — | **整项**：特征 → 重训 → 建表导入 → 接口 → 两张图 → 归因文档 | — |
| 集成与交付 | **主责**：全量回归（10 页）、合并冲突仲裁、演示环境（SSH 隧道）、PPT 主笔 | 协助演示材料 | 演示彩排与串联 |
| 文档同步 | es_deploy.md | model_analysis.md | api_contract §12~§15 按实际返回微调 |

> 负载：成员2 ≈ 4 天（F1+F5 都是算法核心，无法外移，最重）；成员1 ≈ 2 天 + 集成回归；成员3 ≈ 2~2.5 天。
> **git 协作**：三人各自克隆开发整项功能；共享文件只动自己区块（五项功能的接口函数、.vue 文件/卡片区块、SQL 文件互不重叠）。

## 八、7 天排期（2026-11-01 ~ 11-07）

| 天（日期） | 成员1 | 成员2 | 成员3 |
|---|---|---|---|
| D1（11-01 周日） | VM 装 ES + IK 插件；写索引模板 | F1 图构建脚本 + 节点特征 → GCN 环境与训练启动 | F4 诊断卡片骨架；F3 模板兜底脚本先行 |
| D2（11-02 周一） | F2 索引 station_hour 全量同步（869 万文档）+ 增量 | F1 训练收敛；相似度预计算 + PCA 导出；add_gnn.sql 入库 | F4 /api/station/diagnose 联调 |
| D3（11-03 周二） | F2 /api/search + Search.vue + 压测 + es_deploy.md | F1 评估数字；相似卡片 + 嵌入图层接口与前端 | F3 LLM 调用版 + 入库 + 前端展示 |
| D4（11-04 周三） | 开始全量回归（10 个页面） | F5 特征扩展 + 重训启动 | F4 诊断卡片完成；缓冲 |
| D5（11-05 周四） | 回归收尾 / 合并仲裁 | F5 importance/误差导出 + add_model_analysis.sql + /api/model/analysis + 两图 | 缓冲 / 契约按实际返回微调 |
| D6（11-06 周五） | 缓冲 / 修 bug | model_analysis.md 定稿 | 演示流程彩排 |
| D7（11-07 周六） | 答辩材料（PPT 主笔） | 答辩材料支持 | 演示串联（见第九节） |

## 九、答辩演示串联（新功能怎么讲）

1. **数据质量页**（真实 8.6M 行、1.26 亿行程清洗）→ 讲数据工程硬实力；
2. **总览 → 热力图**（真实数据飞转）→ 规模展示；
3. **模型评估页**：先看 6 组模型指标，再点新加的**特征重要性 + 分时段误差**，正面回答"为什么 LR 最好"（F5）；
4. **预测页**真实曲线（默认 lr，168 小时回测）→ 体现"写入即切换"的工程机制；
5. **站点详情页**：现场随机选站点 → 点「即时诊断」→ 2 秒出结论和调车建议（F4）→ 再点「相似站点」看 GNN 推荐（F1）；
6. **调度页**：greedy vs optimal 真实对比（里程 -13.9%、覆盖率 +3.59pp）；
7. **聚类页**：切"地理簇 / 骑行社区 / GNN 嵌入"三个图层（F1），看 AI 生成的簇画像标签（F3）；
8. **搜索页**：输入"早高峰"回车，ES 毫秒级返回 + 高亮（F2）——收尾在"海量数据毫秒可查"。

一句话串词："我们不止做了大屏，而是把**预测-诊断-优化**做成了可交互的闭环，并用 GNN、ES、LLM 三种当前主流技术补全了图学习、检索与智能化三块能力。"

## 十、统一约定（写代码前必读）

- **git 协作（三人机器互不相通）**：一个功能整项（数据/脚本/SQL/接口/前端）由一个人在自己的克隆上完成再合并；共享文件只改自己功能对应的区块（新增独立接口函数、独立 .vue 或卡片区块、独立 SQL 文件），改前先 `git pull`；
- 所有新表进 `bikesched` 库，建表脚本风格对齐 `sql/migrate_w4.sql`（可重复执行）；**新结果表一律独立 SQL 文件**（add_gnn / add_ai_label / add_model_analysis），不要往 add_ml_results.sql 里追加（那里面 TRUNCATE 着 504 万行大表）；
- 所有新接口契约**已于 2026-10-31 预登记**进 `docs/api_contract.md` §12~§15（§7 加 AI 标签扩展注记），动手前先读对应小节；
- 时间切分一律沿用成员2 口径（见 `docs/member2_run.md`）：lag 预热 2021-04-10 起 168 小时；训练 < **2021-06-17 00:00**；验证 **06-17 00:00 ~ 06-23 23:00**；测试 **06-24 00:00 ~ 06-30 23:00（168 小时）**；**2021-07-01（仅 0~7 时）不参与任何训练/评估**；
- 站点展示名一律由后端实时生成（契约 §展示名约定），F2 同步 ES 时同样遵守（热点站点 0001 序号）；
- 新脚本都要能 `--stage`/幂等重跑，输出统一进 `data_packages/<feature>_results/` 并附 SHA256 清单（对齐 member2_results 的交付格式）；
- 前端每个新数据区块带 MockBadge 徽标，接入 `/api/sources` 页面清单；
- **演示环境**：本机前后端 + SSH 隧道（3307→VM MySQL 已通；9200→VM ES 演示日新开）；VM 关机 = 全站 500，演示日提前开机预热（趋势/热力图首查 1~3 分钟冷缓存）。
