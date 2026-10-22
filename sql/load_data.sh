#!/usr/bin/env bash
# ===== 全量导入守卫：先校验 CSV 齐全，再执行 load_data.sql =====
# 背景：load_data.sql 会先 TRUNCATE 再 LOAD DATA。若 CSV 缺失（例如成员2/3 本机没有
#       /home/hadoop/export 目录），TRUNCATE 已执行而导入失败 → 库被清空且无数据。
# 用法（VM Ubuntu，需在仓库根目录执行）：bash sql/load_data.sh
# ⛔ 成员2/3 请勿运行本脚本：你们只需导入 bikesched_full_data.sql，勿碰 ETL/导入脚本。

set -e
EXPORT_DIR=/home/hadoop/export
TABLES="station_hour station_info hotspot_stations calendar od_flow weather_hour"

MISSING=0
for t in $TABLES; do
  if [ ! -s "$EXPORT_DIR/$t.csv" ]; then
    echo "❌ 缺少 $EXPORT_DIR/$t.csv（不存在或为空）"
    MISSING=1
  fi
done

if [ "$MISSING" -ne 0 ]; then
  echo ""
  echo "为避免 TRUNCATE 后导入失败清空数据库，已中止执行。请先在 VM 上补齐 CSV："
  echo "  - 5 张基础表：spark-submit --master \"local[*]\" etl/spark/export_dws.py"
  echo "  - weather_hour：spark-submit --master \"local[*]\" etl/spark/agg_weather_hour.py（自带导出）"
  exit 1
fi

echo "✅ 6 个 CSV 校验通过，开始全量导入……"
mysql -u bike -pbike123456 --local-infile=1 --default-character-set=utf8mb4 bikesched < sql/load_data.sql
