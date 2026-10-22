#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""从 Hadoop Streaming 作业的 ApplicationMaster 日志或 CLI 计数器读取 BikeClean 组计数器，
汇总为 clean_stat 表需要的 {rule_name, hit_count, remain_count} 三元组，最后 INSERT INTO bikesched.clean_stat。

数据质量报告 (docs/data_quality_report.md §2) 的真实统计口径：

计数器（BikeClean 组）               说明                     hit_count
---------------------------------   ---------------------   ---------
skip_header                         mapper_clean.py 表头跳过       82
malformed_field_count               mapper_clean.py 字段数异常      0
missing_user_id                     mapper_clean.py USER_ID 为空    0
coord_parse_error                   mapper_clean.py 坐标解析失败    0
coord_out_of_range                  mapper_clean.py 坐标越界  121,130
time_parse_error                    mapper_clean.py 时间解析失败    0
duration_out_of_range               mapper_clean.py 时长异常  1,747,070
dup_removed_in_combiner             combiner 局部去重              ?
dup_removed_in_reducer              reducer 全局去重               ?

remain_count = 上一步 remain - 本步 hit

用法：
    # 方式 A：把固定的实测值直接写入（最快，W2 已跑通，后续复跑用它）
    #   python3 collect_counters.py --from-report

    # 方式 B：跑完 run_clean.sh 全量清洗作业后，从 yarn app history 读取计数器
    #   python3 collect_counters.py --from-history <application_id>

    # 方式 C：跑完 run_clean_stat.sh（map-only）后，但只能拿到 mapper 侧计数器，
    #         没有 reducer 去重数，不推荐
"""
import argparse
import subprocess
import sys

MYSQL_USER = "bike"
MYSQL_PASS = "bike123456"
MYSQL_DB = "bikesched"
MYSQL_HOST = "localhost"

# ====== W2 实测值（来自 docs/data_quality_report.md §2）======
# MapReduce 的 Hadoop 计数器（BikeClean 组）里去重有两级：
#   - dup_removed_in_combiner（combiner 局部去重，跨 mapper 重复 key 可能仍会到 reducer）
#   - dup_removed_in_reducer （reducer 全局去重）
# GPT P0-3 警告：两者直接相加会重复统计，所以 clean_stat 不拆分两级。
# 这里用"最终去重数 486,165"作为一个统一的 duplicate_trip 规则写入。
# 规则名 duplicate_trip 与 api_contract.md §11 对齐，成员3 按契约查数据库能直接取到。
REPORT_STATS = [
    ("total_input",                129003055, 129003055),
    ("skip_header",                       82, 129002973),
    ("malformed_field_count",              0, 129002973),
    ("missing_user_id",                    0, 129002973),
    ("coord_parse_error",                  0, 129002973),
    ("coord_out_of_range",           121130, 128881843),
    ("time_parse_error",                   0, 128881843),
    ("duration_out_of_range",       1747070, 127134773),
    ("duplicate_trip",               486165, 126648608),   # 最终去重数，不拆 combiner+reducer
    ("final_kept",                         0, 126648608),
]


def _build_sql(rows):
    """生成 TRUNCATE + INSERT 语句"""
    sql_parts = ["TRUNCATE TABLE clean_stat;"]
    sql_parts.append("INSERT INTO clean_stat (rule_name, hit_count, remain_count) VALUES")
    tuples = ["('%s', %d, %d)" % (name, hit, rem) for name, hit, rem in rows]
    sql_parts.append(",\n".join(tuples) + ";")
    return "\n".join(sql_parts)


def _exec_mysql(sql: str) -> None:
    cmd = [
        "mysql",
        "-u", MYSQL_USER, "-p" + MYSQL_PASS,
        "--default-character-set=utf8mb4",
        MYSQL_DB,
        "-e", sql,
    ]
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        print("❌ MySQL 执行失败:", result.stderr)
        sys.exit(1)
    print("✅ clean_stat 写入完成")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--from-report", action="store_true",
                        help="使用 W2 实测值（来自 data_quality_report.md）")
    parser.add_argument("--from-history", metavar="APP_ID",
                        help="从 YARN application history 读取计数器（需要完整 app_id）")
    args = parser.parse_args()

    if args.from_report:
        sql = _build_sql(REPORT_STATS)
        print(">> 使用 W2 实测值写入 clean_stat：")
        for name, hit, rem in REPORT_STATS:
            print("   %-26s hit=%-12d remain=%d" % (name, hit, rem))
        _exec_mysql(sql)
        return

    if args.from_history:
        # TODO: 如果后续需要从 YARN history 自动采集，在这里实现
        # 核心命令：hadoop job -counter <job_id> BikeClean <rule_name>
        # 或从 application_<timestamp>_<id> 的 AM 日志 grep reporter:counter
        print("⚠️ --from-history 模式尚未实现；请先用 --from-report 写入实测值")
        sys.exit(1)

    parser.print_help()


if __name__ == "__main__":
    main()
