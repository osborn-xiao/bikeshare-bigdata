#!/usr/bin/env bash
# HDFS 数据完整性校验（VM Ubuntu 中执行）
# 检查点：文件数=82 / 副本数=1 / 总大小≈15.4GB / 无损坏块
#
# 用法：bash scripts/check_hdfs.sh

set -e

HDFS_BASE="/user/hadoop/bikeshare"
INPUT="$HDFS_BASE/input"

export HADOOP_HOME=/usr/local/hadoop
export PATH=$PATH:$HADOOP_HOME/bin:$HADOOP_HOME/sbin

echo "===== 1. 文件数与总大小 ====="
hdfs dfs -count "$INPUT"
# 期望输出：   82   82   16580250499  /user/hadoop/bikeshare/input/
#              ^^^^ ^^^^  ^^^^^^^^^^  ~15.4 GB

echo ""
echo "===== 2. 总大小（人类可读）====="
hdfs dfs -du -s -h "$INPUT"

echo ""
echo "===== 3. 副本数抽样校验 ====="
# 抽 5 个文件，确认副本数都是 1
samples=(
  "orders_20210410.csv"
  "orders_20210501.csv"
  "orders_20210515.csv"
  "orders_20210601.csv"
  "orders_20210630.csv"
)
for s in "${samples[@]}"; do
  rep=$(hdfs dfs -stat "%r" "$INPUT/$s")
  if [ "$rep" != "1" ]; then
    echo "  ❌ $s 副本数=$rep （期望 1）"
  else
    echo "  ✅ $s 副本数=1"
  fi
done

echo ""
echo "===== 4. HDFS 块健康度 ====="
hdfs fsck "$INPUT" -files -blocks | tail -20
# 关键信息：Total blocks / Under replicated blocks / Corrupt blocks
# 期望 Under replicated = 0, Corrupt = 0

echo ""
echo "===== 5. 磁盘使用概览 ====="
hdfs dfsadmin -report 2>/dev/null | head -30

echo ""
echo "===== 6. df 检查 VM 本地磁盘 ====="
df -h /usr/local/hadoop/tmp/dfs 2>/dev/null || df -h /

echo ""
echo "校验完成。"
