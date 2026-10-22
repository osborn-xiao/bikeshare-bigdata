#!/bin/bash
# 数据质量统计作业：对原始 82 天数据重跑 map-only 清洗规则
# 目的：收集 mapper_clean.py 上报的各规则计数器（BikeClean 组），供数据质量报告使用
# 注意：本作业不产生有效输出，输出目录仅作占位，任务完成后可删除
# 用法: bash run_clean_stat.sh
set -e

export PATH=/usr/local/hadoop/bin:/usr/local/hadoop/sbin:$PATH

OUT=/user/hadoop/bikeshare/clean_stat_tmp
hadoop fs -rm -r -f $OUT 2>/dev/null

hadoop jar /usr/local/hadoop/share/hadoop/tools/lib/hadoop-streaming-3.3.5.jar \
  -D mapreduce.job.name=bikeshare-clean-stat \
  -D mapreduce.job.reduces=0 \
  -files /home/hadoop/bikeshare_scripts/mapper_clean.py \
  -input /user/hadoop/bikeshare/input \
  -output "$OUT" \
  -mapper "python3 mapper_clean.py"
