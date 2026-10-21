#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""MapReduce 清洗作业 —— Reducer

按 key（USER_ID|START_TIME）去重，仅保留第一条，输出清洗后的行程明细：
    start_gh \t end_gh \t start_hour \t end_hour \t duration_sec
"""
import sys


def main() -> None:
    last_key = None
    for line in sys.stdin:
        line = line.rstrip("\r\n")
        if "\t" not in line:
            continue
        key, val = line.split("\t", 1)
        if key != last_key:
            last_key = key
            sys.stdout.write(val + "\n")
        else:
            sys.stderr.write("reporter:counter:BikeClean,dup_removed_in_reducer,1\n")


if __name__ == "__main__":
    main()
