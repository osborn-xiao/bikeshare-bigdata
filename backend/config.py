import os

DB = {
    "host": os.getenv("BIKESCHED_DB_HOST", "127.0.0.1"),
    "port": int(os.getenv("BIKESCHED_DB_PORT", "3306")),
    "user": os.getenv("BIKESCHED_DB_USER", "bike"),
    "password": os.getenv("BIKESCHED_DB_PASSWORD", "bike123456"),
    "database": os.getenv("BIKESCHED_DB_NAME", "bikesched"),
    "charset": "utf8mb4",
}

# 契约固定口径（docs/api_contract.md）：清洗后全量行程数、观测窗口
TOTAL_TRIPS = 126_648_608
RAW_TOTAL = 129_003_055
DATA_WINDOW = ("2021-04-10", "2021-07-01")
# 数据窗口最后一个完整自然日；2021-07-01 仅 00~07 时有数据
LAST_FULL_DAY = "2021-06-30"
TEST_SET_DAYS = 7  # predict 覆盖最近 7 天 x 24 小时
