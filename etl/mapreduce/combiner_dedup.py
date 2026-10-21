#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""MapReduce 清洗作业 —— Combiner

在 Map 端先做一次局部去重，缩小进入 Shuffle 的数据量。
输入/输出均为 "key\tvalue" 形式（与 Mapper 输出、Reducer 输入一致）。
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
            sys.stdout.write("%s\t%s\n" % (key, val))
        else:
            sys.stderr.write("reporter:counter:BikeClean,dup_removed_in_combiner,1\n")


if __name__ == "__main__":
    main()
