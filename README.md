# 共享单车需求预测与站点调度推荐系统

> 《大数据技术》综合案例实践 · 团队 3 人 · 6 周
> 数据源：深圳政府开放平台「共享单车企业每日订单表」（入库日期 20210410 ~ 20210630，共 82 天，约 1.4 亿条）

## 功能概述

用海量骑行记录**预测站点小时级租还需求**，**识别站点聚类画像**，并**自动生成站点间的车辆调度清单**，通过 Web 大屏可视化呈现。

核心问题：
| 问题 | 说明 |
|------|------|
| 需求预测 | 站点 × 未来小时 → 预测租车量 / 还车量（LR / RF / GBT） |
| 站点聚类 | KMeans 按时空需求模式分簇（通勤、商务、枢纽…） |
| 调度推荐 | 缺口站点与富余站点贪心配对，输出调运清单 |

## 系统架构

```
数据源(深圳政府API) ─▶ 数据采集(Python) ─▶ HDFS /user/hadoop/bikeshare/input/
                                                 │
                                          MapReduce 清洗去重
                                                 │
                                          Spark SQL 聚合 station_hour
                                                 │
                                          Spark MLlib 预测 + 聚类
                                                 │
                                            MySQL 结果库
                                                 │
                                          Flask REST API ─▶ Vue + ECharts 大屏
```

## 目录结构

```
bike-scheduling-system/          ← 本仓库根目录
├── README.md
├── docs/                        文档
│   ├── plan.md                      项目细化方案（架构、分工、6周排期）
│   ├── data_dictionary.md           数据字典（字段、质量、坐标系、入库分布）
│   ├── hdfs_layout.md               HDFS 目录规划与各层格式
│   ├── api_contract.md              Flask REST 接口契约（成员3 mock 用）
│   └── progress_handoff.md          项目进度交接（成员1 维护）
├── scripts/                     便捷脚本（在 VM Ubuntu 中运行）
│   ├── upload_to_hdfs.sh            本地 raw_csv → HDFS
│   └── check_hdfs.sh                校验 HDFS 文件数 / 副本 / 大小
├── sql/                         数据库
│   ├── create_tables.sql            MySQL 建库建表（含 W3 weather_hour）
│   ├── load_data.sql / load_data.sh 全量导入脚本 + 守卫
│   └── add_od_flow.sql / add_weather.sql  单表增量导入
├── collector/                   数据采集（Windows 本机运行）
│   ├── fetch_orders.py              批量抓取脚本
│   ├── fetch_weather.py             天气采集脚本（open-meteo，W3）
│   ├── probe_days.py                入库日期条数探测
│   ├── probe_result.csv             探测结果
│   └── weather_csv/                 天气实测 CSV（1,976 小时）
├── etl/                         ETL 代码
│   ├── mapreduce/                   MapReduce 清洗（W2）
│   │   ├── mapper_clean.py / combiner_dedup.py / reducer_dedup.py
│   │   ├── run_clean.sh   (pilot / full)
│   │   └── night_run.sh   (一键全链路)
│   └── spark/                       Spark SQL 聚合（W2 起）
│       ├── agg_station_hour.py          站点×小时 / 日历 / 站点信息聚合
│       ├── densify_station_hour.py      稠密补零表（供 lag 特征）
│       ├── agg_od_flow.py               OD 流向 Top 500
│       ├── agg_weather_hour.py          天气小时表（W3）
│       └── export_dws.py                HDFS → 平铺 CSV 导出
├── ml/                          机器学习与运筹（W3/W4：成员2 预测+KMeans，成员1 社区发现+调度）
├── backend/                     Flask REST API（成员3，W5）
├── frontend/                    Vue + ECharts（成员3，W5）
├── .gitignore
└── requirements.txt
```

## 三人分工

| 成员 | 职责 | 主要目录 |
|------|------|----------|
| 成员1（数据工程） | 数据采集、MapReduce 清洗、Spark 聚合、MySQL 入库、数据质量报告；站点骑行社区发现（Louvain）+ 两套调度方案（贪心 / 最小费用流） | collector/、etl/、ml/community_detection.py、ml/rebalance_optimal.py |
| 成员2（算法） | 特征工程、LR/RF/GBT 训练调参、KMeans 地理聚类与簇画像 | ml/ |
| 成员3（系统开发） | Flask 11 个接口、Vue 9 个页面（含调度页"优化版调度"方案切换与并排对比、聚类页"地理 / 骑行关系"图层切换）、前后端联调 | backend/、frontend/ |

## 开发计划

| 周次 | 里程碑 | 产出 |
|------|--------|------|
| W1 ✅ | 环境 + 数据就绪 | Hadoop/Spark 跑通；82 天数据入 HDFS /user/hadoop/bikeshare/input/ |
| W2 ✅ | 清洗 + 聚合 | MapReduce 清洗完成；station_hour / calendar / station_info 生成；数据质量报告 |
| W3 | 特征工程 + 预测 | LR/RF/GBT 训练调参；RMSE/MAE/R² 出数（成员2 待启动） |
| W4 ⏳ | 站点分区 + 调度 | 骑行社区（Louvain）与两套调度脚本已完成并入库；地理聚类（KMeans）待成员2 |
| W5 | Web 系统 | Flask 全接口；Vue 全页面；联调通过 |
| W6 | PPT + 答辩 | 项目 PPT、演示流程、仓库整理 |

## 快速开始（W1 已完成）

```bash
# 1. 数据采集（Windows）
python collector/fetch_orders.py

# 2. 上传 HDFS（VM Ubuntu）
bash scripts/upload_to_hdfs.sh

# 3. 校验（VM Ubuntu）
bash scripts/check_hdfs.sh
# 期望：Files=82  Size~15.4GB  Replication=1
```
