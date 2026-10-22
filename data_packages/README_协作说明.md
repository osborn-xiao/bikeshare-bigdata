# 数据分发包 · 协作说明

> 成员1 发布时间：2026-10-22
> VM 全量 ETL + Spark 聚合已完成，数据已导出到本地，**成员2/3 无需访问成员1的VM**，全程在各自电脑上开发即可。

***

## 分发包内容

```
data_packages/
├── README_协作说明.md                ← 本文件
├── bikesched_mysql_dump.zip          ← 46 MB，成员3 需要（含 7 张表，含天气表）
├── station_hour_dense_parquet.zip    ← 52 MB，成员2 需要
└── weather_hour.csv                  ← 83 KB，成员2 需要（1976 小时天气，特征 join 用）
```

GitHub 仓库（<https://github.com/osborn-xiao/bikeshare-bigdata）里没有这两个> zip（超过 100MB 限制），请从微信群获取。

***

## 成员3（Flask + Vue）

### 你需要什么

- **bikesched\_mysql\_dump.zip**（46 MB，解压得到 `bikesched_full_data.sql`）
- 本地装一个 MySQL（XAMPP / MySQL Installer 都行）
- clone 仓库

### 安装步骤

```bash
# 1) clone 仓库
git clone https://github.com/osborn-xiao/bikeshare-bigdata.git
cd bikeshare-bigdata

# 2) 建库 + 建表结构（仓库里自带）
mysql -u root -e "CREATE DATABASE bikesched DEFAULT CHARSET utf8mb4;"
mysql -u root bikesched < sql/create_tables.sql

# 3) 导真实数据
#    把 bikesched_mysql_dump.zip 解压到 sql/ 目录，得到 bikesched_full_data.sql
unzip bikesched_mysql_dump.zip -d sql/
mysql -u root bikesched < sql/bikesched_full_data.sql

# 4) 验证
mysql -u root bikesched -e "SELECT COUNT(*) FROM station_hour;"
# 应返回 8685665
```

### 11 个接口依赖清单

| 接口                    | 读哪张表                                            | 当前数据状态         |
| --------------------- | ----------------------------------------------- | -------------- |
| `/api/stations`       | station\_info                                   | ✅ 5000 行       |
| `/api/overview`       | station\_hour（聚合）+ clean\_stat                  | ✅              |
| `/api/heatmap`        | station\_hour                                   | ✅ 8,685,665 行  |
| `/api/trend`          | station\_hour                                   | ✅              |
| `/api/predict`        | predict\_result                                 | ⏳ 等成员2（先 mock） |
| `/api/model/eval`     | model\_eval                                     | ⏳ 等成员2（先 mock） |
| `/api/cluster`        | cluster\_result + station\_info 回填              | ⏳ 等成员2（先 mock） |
| `/api/rebalance`      | rebalance\_plan                                 | ⏳ 等成员2（先 mock） |
| `/api/station/detail` | station\_info + station\_hour + predict\_result | 基础 ✅，预测 ⏳      |
| `/api/od/top`         | od\_flow                                        | ✅ 500 行        |
| `/api/data/quality`   | clean\_stat                                     | ✅ 10 条规则       |

### 开发要点

- 接口契约唯一真相源：`docs/api_contract.md`（字段、口径、mock 数据规则全在这里）
- 数据库连接：本地 `localhost:3306`，库名 `bikesched`，你的 MySQL root 密码
- 本地 MySQL 就是数据源
- 成员2 出结果后，他会把 4 张结果表的 Parquet commit 到仓库 `data_packages/` 下，你 pull 仓库后 pandas 读出来 `to_sql` 进本地 MySQL 就行

***

## 成员2（Spark 算法）

### 你需要什么

- **station\_hour\_dense\_parquet.zip**（52 MB，解压得到整个 `station_hour_dense/` 目录，含 80 个 parquet 分片文件）
- **weather\_hour.csv**（83 KB，1976 小时天气，直接和 dense 表按 dt\_hour join 做特征）
- 本地装 Spark（`winget install Apache.Spark` 或手动下 <https://spark.apache.org/downloads.html）>
- 本地装 JDK 11 / 17
- clone 仓库

### 安装步骤

```bash
# 1) clone
git clone https://github.com/osborn-xiao/bikeshare-bigdata.git
cd bikeshare-bigdata

# 2) 解压 dense 表（注意：是整个目录，不要解成单个文件）
#    Windows 资源管理器右键 → 全部解压 到 data_packages/
#    解压后目录结构：data_packages/station_hour_dense/part-00000....snappy.parquet 等

# 3) 验证能读（Python）
from pyspark.sql import SparkSession
spark = SparkSession.builder.master("local[*]").appName("bikeshare").getOrCreate()

dense = spark.read.parquet("data_packages/station_hour_dense/")
dense.count()   # 应该打印 9880000

dense.show(3)   # 看前 3 行，应该有 station_id / dt_hour / rentals / returns / net_flow

# 4) 读天气 CSV 并 join（天气特征：temp / humidity / precipitation / wind / weather_level）
weather = spark.read.option("header", True).option("inferSchema", True).csv("data_packages/weather_hour.csv")
weather.count()  # 应该打印 1976

enriched = dense.join(weather, on="dt_hour", how="left")
# join 后 enriched 就带了 5 列天气特征，注意 weather 是全市单点（同小时所有站相同），
# 只能作全局控制变量，非站点级特征（详见 docs/plan.md §4.5）
```

### 你的工作产物

训练完后，请把结果 Parquet commit 到仓库 `data_packages/` 下：

```python
# 训练完 4 张结果表，各 coalesce(1) 成一个文件，方便队友读
predict_result.coalesce(1).write.mode("overwrite").parquet("data_packages/predict_result")
model_eval.coalesce(1).write.mode("overwrite").parquet("data_packages/model_eval")
cluster_result.coalesce(1).write.mode("overwrite").parquet("data_packages/cluster_result")
rebalance_plan.coalesce(1).write.mode("overwrite").parquet("data_packages/rebalance_plan")

# 另外回填 station_info 的 cluster_id / cluster_label
# 更新逻辑可以写进 etl/spark/ 下的脚本，或者在 Flask 启动时做
```

### 开发要点

- 接口契约（字段名、target 取值、时间边界）：`docs/api_contract.md`
- 建表 SQL（你要写的 4 张结果表 + 已有表的 schema）：`sql/create_tables.sql`
- **时间边界**：原始数据 2021-04-10 00:00 → 2021-07-01 07:00（末日只采到 07:00）
- **天气特征（W3 已接入）**：weather\_hour.csv 与 dense 表按 `dt_hour` join，特征列 `temp / humidity / precipitation / wind / weather_level`（weather\_level：0晴/1多云阴雾/2雨/3大雨雷暴）。天气是全市单点数据，同小时所有站点取值相同，只能作全局控制变量
- **测试集应限定在 2021-06-24 \~ 2021-06-30**（7 个完整自然日，168 小时），不要混入末日不完整的 07-23 时
- **target 字段**：predict\_result 和 model\_eval 里 target 取值 `rentals` 或 `returns`，每行一个目标（长表设计）

***

## 数据指标速查

| 指标                      | 值                                   | 说明                          |
| ----------------------- | ----------------------------------- | --------------------------- |
| 清洗前原始记录                 | 129,003,055 行（含 82 表头）              | <br />                      |
| 清洗后保留                   | 126,648,608 行                       | 保留率 98.18%                  |
| 稀疏 station\_hour        | 8,685,665 行                         | 83 个自然日，5000 站点             |
| 稠密 station\_hour\_dense | 9,880,000 行                         | 5000 × 1976 小时（末日截断到 07:00） |
| station\_info           | 5,000 行                             | 热点 Top 5000 站点              |
| od\_flow                | 500 行                               | Top 500 OD 流向               |
| clean\_stat             | 10 条规则                              | 数据质量报告页读取                   |
| weather\_hour 天气表       | 1,976 行                             | open-meteo 逐小时，与 dense 窗口对齐 |
| 时间窗口                    | 2021-04-10 00:00 → 2021-07-01 07:00 | 末日仅 8 小时观测                  |

***

## 问题找谁

| 问题类型                    | 负责人                                             |
| ----------------------- | ----------------------------------------------- |
| API 字段含义 / 口径 / mock 数据 | 先看 docs/api\_contract.md，不清楚找成员1                |
| 数据库表 schema             | sql/create\_tables.sql                          |
| ETL 重跑 / 数据修复 / VM 问题   | 成员1                                             |
| Spark 训练 / 模型 / 算法问题    | 成员2                                             |
| Flask API / Vue 前端问题    | 成员3                                             |
| 成员2 还没出结果，前端想先用真实测试     | 先用 mock，契约里有示例值，等成员2 push 结果表后 pull + LOAD DATA |

