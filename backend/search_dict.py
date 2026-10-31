"""搜索关键词解析（W6 F2，契约 docs/api_contract.md §12 时间词词典）。

把 q 里的中文时间词 / 日期拆出来变成 ES 过滤条件，剩余部分作为全文检索词：
    "早高峰"            → hours=[7,8,9]，text=""
    "早高峰 热点站点"    → hours=[7,8,9]，text="热点站点"
    "工作日 2021-06-15" → is_weekend=0，date=2021-06-15，text=""
词典与正则刻意保持最简——支持演示所需的四种时间词 + 单日日期，不做通用 NLU。
"""
import re

# 时间词 → dt_hour 允许的小时集合（契约 §12）
HOUR_WORDS = {
    "早高峰": [7, 8, 9],
    "晚高峰": [17, 18, 19],
}
# 周词 → is_weekend 取值
WEEK_WORDS = {
    "工作日": 0,
    "周末": 1,
}
DATE_RE = re.compile(r"\d{4}-\d{2}-\d{2}")


def parse_query(q):
    """解析关键词，返回 dict(text, hours, is_weekend, date)。

    hours: list[int] | None；is_weekend: 0/1/None；date: 'YYYY-MM-DD' | None。
    text 为去掉时间词/日期后的剩余关键词（已 strip，可为空串）。
    """
    text = q
    hours = is_weekend = date = None
    for word, h in HOUR_WORDS.items():
        if word in text:
            hours = h
            text = text.replace(word, " ")
    for word, w in WEEK_WORDS.items():
        if word in text:
            is_weekend = w
            text = text.replace(word, " ")
    m = DATE_RE.search(text)
    if m:
        date = m.group(0)
        text = text.replace(date, " ")
    return {"text": text.strip(), "hours": hours,
            "is_weekend": is_weekend, "date": date}
