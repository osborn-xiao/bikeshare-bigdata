#!/usr/bin/env bash
# MapReduce 清洗 + 去重作业启动脚本（在虚拟机内执行）
#
# 用法：
#   bash run_clean.sh pilot   # 用 2 天数据（0412/0413）端到端验证
#   bash run_clean.sh full    # 全量 82 天
#
# 注意：MapReduce 的输出目录不能预先存在，脚本会先删除目标目录
set -e

MODE=${1:-pilot}

export HADOOP_HOME=/usr/local/hadoop
export JAVA_HOME=/usr/lib/jvm/jdk1.8.0_503
export PATH=$PATH:$HADOOP_HOME/bin:$HADOOP_HOME/sbin

STREAM_JAR=$(ls "$HADOOP_HOME"/share/hadoop/tools/lib/hadoop-streaming-*.jar | head -1)
BASE=/user/hadoop/bikeshare
SCRIPT_DIR=$(cd "$(dirname "$0")" && pwd)

if [ "$MODE" = "pilot" ]; then
  INPUT_ARGS="-input $BASE/input/orders_20210412.csv -input $BASE/input/orders_20210413.csv"
  OUT=$BASE/dwd_pilot
  REDUCES=2
else
  INPUT_ARGS="-input $BASE/input"
  OUT=$BASE/dwd
  REDUCES=4
fi

echo ">> 模式=$MODE  输出=$OUT  streaming jar=$STREAM_JAR"
hdfs dfs -rm -r -f "$OUT" >/dev/null 2>&1 || true

hadoop jar "$STREAM_JAR" \
  -D mapreduce.job.name="bikeshare-clean-dedup-$MODE" \
  -D mapreduce.job.reduces="$REDUCES" \
  -files "$SCRIPT_DIR/mapper_clean.py,$SCRIPT_DIR/combiner_dedup.py,$SCRIPT_DIR/reducer_dedup.py" \
  $INPUT_ARGS \
  -output "$OUT" \
  -mapper "python3 mapper_clean.py" \
  -combiner "python3 combiner_dedup.py" \
  -reducer "python3 reducer_dedup.py"

echo ">> 作业结束，输出目录：$OUT"
hdfs dfs -ls "$OUT"
echo ">> 结果预览："
hdfs dfs -cat "$OUT"/part-* 2>/dev/null | head -5
