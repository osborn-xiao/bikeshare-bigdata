# Elasticsearch 部署与运维（W6 F2 · 成员1）

> 目标拓扑：**ES 跑在 VM（hadoop@192.168.223.136）本机 127.0.0.1:9200，本机后端经 SSH 隧道访问**，
> 与 MySQL 3307 隧道同一模式。版本 **8.19.23**，IK 中文分词插件 **8.19.23**（必须与 ES 版本完全一致）。
> 一键安装（VM 内，幂等）：`bash etl/es/install_es.sh`

## 1. 下载与安装（VM 内）

| 包 | 来源 | 备注 |
|---|---|---|
| elasticsearch-8.19.23-linux-x86_64.tar.gz | `artifacts.elastic.co` 官方直链 | 目录页 404 不代表文件不可下，**具体文件直链实测可下**（~650MB，wget -c 可断点续传） |
| elasticsearch-analysis-ik-8.19.23.zip | `release.infinilabs.com/analysis-ik/stable/` | GitHub release 资产与 Maven 上都拿不到（404/超时），infinilabs 官方发布服务器实测可达；**文件名是 elasticsearch-analysis-ik-*，不是 analysis-ik-*** |

安装脚本做的事（全部幂等，重跑只补缺失步骤）：
1. 下载两个包到 `/home/hadoop/downloads/`（已存在跳过）；
2. 解压到 `/home/hadoop/elasticsearch-8.19.23/`，软链 `/home/hadoop/es`；
3. 写 `config/elasticsearch.yml`：**绑定 127.0.0.1**（开发模式，不强制 bootstrap 检查——VM 的
   `vm.max_map_count=65530` 且无 sudo 也没关系）、单节点、关安全 TLS、数据/日志在
   `/home/hadoop/es-data|es-logs`；
4. **heap 512m**：写 `config/jvm.options.d/heap.options`。⚠️ 不要用 sed 改 `jvm.options`——
   ES 8 自带的堆行全是注释，默认会吃 50% 内存（≈4G），VM 上会挤死 Hadoop/MySQL；
5. 安装 IK 插件（`elasticsearch-plugin install --batch file://…zip`）。

## 2. 启动 / 停止 / 自检（VM 内）

```bash
# 启动（后台 daemon）
/home/hadoop/es/bin/elasticsearch -d -p /home/hadoop/es-data/es.pid

# 自检
wget -qO- http://127.0.0.1:9200 | grep cluster_name   # → "bikesched"
wget -qO- http://127.0.0.1:9200/_cat/plugins          # → node-1 analysis-ik 8.19.23

# 停止
kill $(cat /home/hadoop/es-data/es.pid)

# 索引行数
wget -qO- 'http://127.0.0.1:9200/_cat/indices?v'
```

内存现状：VM 7.9G，Hadoop+Spark+MySQL 常驻 ~3.5G，ES heap 512m + 堆外 ≈ 800M，安全。
如果演示日内存紧张：只保留 ES + MySQL（Hadoop 不需要起，ES 数据在本地盘）。

## 3. 数据同步（VM 内）

数据源 = `etl/spark/export_dws.py` 导出的平铺 CSV（`/home/hadoop/export/`，station_hour.csv 307MB）；
OD 时间维度的 `od_flow_hour.csv` 由 `etl/spark/agg_od_hour.py` 单独产出（Top500 站对 × 小时，
527,442 行，MySQL 表 `od_flow_hour` 同步入库见 `sql/add_od_flow_hour.sql`）。

```bash
python3 etl/es/sync_to_es.py --index od            # 先同步 OD Top500（秒级）
python3 etl/es/sync_to_es.py --index hour --limit 50000   # 冒烟 5 万行
python3 etl/es/sync_to_es.py --index hour --recreate      # 全量 868.6 万行（30~60 分钟）
python3 etl/es/sync_to_es.py --index hour --since 2021-06-15   # 增量
python3 etl/es/sync_to_es.py --index od_hour       # OD 小时聚合（检索页 OD 时间词用）
python3 etl/es/sync_to_es.py --check               # 行数 + 样例核对
```

- 依赖：`python3 -m pip install --user "elasticsearch>=8.12,<9" pandas`
- 幂等：`_id = station_id|dt_hour`（hour）/ `from|to|dt_hour`（od_hour），重跑覆盖写；`--recreate` 先删后建
- 全量时脚本自动 `refresh_interval=-1` 加速，结束恢复 30s
- 展示名同步时按契约生成（total_trips 降序 → 热点站点 0001），与后端 `_stations_rows()` 同口径
- 8.19.23 全量实测：**约 15 分钟**（8,685,665 文档、0 错误，770MB 索引体积，2 核 VM）

## 4. 本机访问（SSH 隧道）

```bash
ssh -N -L 3307:127.0.0.1:3306 -L 9200:127.0.0.1:9200 hadoop@192.168.223.136
```

一条命令开两条隧道；后端读环境变量 `BIKESCHED_ES_URL`（默认 `http://127.0.0.1:9200`）。
后端缺 ES 客户端时 `pip install "elasticsearch>=8.12,<9"`（已写进 backend/requirements.txt）。

`/api/search` **不做 mock 兜底**（契约 §12）：ES 不可用返回 `code=1, msg="ES 不可用"` + HTTP 503，
前端 Search 页显示错误态——ES 不可达 ≠ 页面崩，其余 9 页完全不受影响（ES 客户端懒加载）。

## 5. 常见坑（都踩过）

| 坑 | 处理 |
|---|---|
| elastic.co 官网/目录页打不开 | 直接 wget 具体文件直链，实测可达；或用华为镜像（8.x 只到 8.9.x，IK 配套版本受限，不推荐） |
| IK 装了但分词器报 `analyzer [ik_max_word] not found` | 插件版本必须与 ES **完全一致**（8.19.23 配 8.19.23）；`_cat/plugins` 核对 |
| ES 启动后内存暴涨 | 检查 `config/jvm.options.d/heap.options` 是否生效（`wget -qO- 'http://127.0.0.1:9200/_nodes/jvm?filter_path=nodes.*.jvm.mem'`） |
| `elasticsearch-plugin list` 输出警告 JAVA_HOME | 无害：ES 用自带 JDK，系统的 Java 8 被忽略 |
| 批量同步中途断了 | 直接重跑同命令，`_id` 幂等覆盖；全量重跑建议加 `--recreate` |
| 安装脚本"无声消失" | 老 bug 已修：jvm.options 里堆行是注释导致 sed 空转 + grep 校验退出码 1 被 `set -e` 杀；现为 jvm.options.d 方案 |
