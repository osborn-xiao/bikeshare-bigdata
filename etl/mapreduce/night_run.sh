#!/bin/bash
# 夜跑一键链：全量清洗 → pilot聚合验证 → 全量聚合（串行，任一步失败即停止）
# 用法：
#   1. 把整个仓库 clone 到 VM（例如 ~/bikeshare-bigdata/）
#   2. cd ~/bikeshare-bigdata
#   3. nohup bash etl/mapreduce/night_run.sh > /tmp/night_run.log 2>&1 &
#
# 注意：该脚本严禁并发运行多个实例，否则会互相删除对方输出目录导致数据损坏

set -e

# 根据脚本自身位置计算仓库根目录（night_run.sh 在 etl/mapreduce/ 下）
SCRIPT_DIR=$(cd "$(dirname "$0")" && pwd)
REPO_ROOT=$(cd "$SCRIPT_DIR/../.." && pwd)

RUN_CLEAN="$SCRIPT_DIR/run_clean.sh"
AGG_SPARK="$REPO_ROOT/etl/spark/agg_station_hour.py"

export HADOOP_HOME=/usr/local/hadoop
export PATH=$PATH:$HADOOP_HOME/bin:$HADOOP_HOME/sbin

echo "仓库根: $REPO_ROOT"
echo "run_clean.sh: $RUN_CLEAN"
echo "agg_station_hour.py: $AGG_SPARK"

echo "=== [$(date '+%F %T')] 阶段1/3: 全量82天清洗 (MapReduce, 约2小时) ==="
bash "$RUN_CLEAN" full

echo "=== [$(date '+%F %T')] 阶段2/3: pilot聚合验证 (2天数据, 约10分钟) ==="
spark-submit --master "local[*]" --driver-memory 2g "$AGG_SPARK" \
    hdfs://localhost:9000/user/hadoop/bikeshare/dwd_pilot \
    hdfs://localhost:9000/user/hadoop/bikeshare/dws_pilot

echo "=== [$(date '+%F %T')] 阶段3/3: 全量聚合 station_hour/calendar/station_info (约30-60分钟) ==="
spark-submit --master "local[*]" --driver-memory 3g "$AGG_SPARK" \
    hdfs://localhost:9000/user/hadoop/bikeshare/dwd \
    hdfs://localhost:9000/user/hadoop/bikeshare/dws

echo "=== ALL_DONE $(date '+%F %T') ==="
