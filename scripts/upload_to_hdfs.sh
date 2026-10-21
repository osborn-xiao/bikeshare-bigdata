#!/usr/bin/env bash
# 把 collector/raw_csv/ 下的 82 个 CSV 逐个 HDFS put 到 /user/hadoop/bikeshare/input/
# 用法：
#   1. 先把 collector/raw_csv/ 目录同步到 VM 的某个本地路径（共享文件夹 / scp / WinSCP）
#   2. 修改下面 RAW_LOCAL 为 VM 中的本地路径
#   3. bash scripts/upload_to_hdfs.sh
#
# 注意：14GB 原始文件不要通过 SSH 直接传输到 HDFS，建议在共享文件夹或本地拷贝后再 put。

set -e

# ====== 需要你改的两个路径 ======
HDFS_INPUT="/user/hadoop/bikeshare/input"          # HDFS 目标目录
RAW_LOCAL="$HOME/bikeshare_raw_csv"                # VM 中本地 raw_csv 目录
# ==============================

export HADOOP_HOME=/usr/local/hadoop
export PATH=$PATH:$HADOOP_HOME/bin:$HADOOP_HOME/sbin

if [ ! -d "$RAW_LOCAL" ]; then
  echo "ERROR: $RAW_LOCAL 不存在，请先把 collector/raw_csv/ 同步到 VM 本地"
  exit 1
fi

echo "==> 创建 HDFS 目录 $HDFS_INPUT"
hdfs dfs -mkdir -p "$HDFS_INPUT"

echo "==> 逐个 put（已存在的自动跳过）"
count=0
for f in "$RAW_LOCAL"/orders_*.csv; do
  fname=$(basename "$f")
  if hdfs dfs -test -e "$HDFS_INPUT/$fname"; then
    echo "  skip  $fname (已存在)"
  else
    echo "  put   $fname"
    hdfs dfs -put "$f" "$HDFS_INPUT/"
  fi
  count=$((count + 1))
done

echo ""
echo "==> 完成，共处理 $count 个文件"
echo "==> 校验："
hdfs dfs -count "$HDFS_INPUT"
hdfs dfs -du -s -h "$HDFS_INPUT"
