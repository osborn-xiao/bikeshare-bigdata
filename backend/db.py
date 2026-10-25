import contextlib

import pymysql
from pymysql.cursors import DictCursor

from config import DB


@contextlib.contextmanager
def _conn():
    conn = pymysql.connect(cursorclass=DictCursor, autocommit=True,
                           connect_timeout=8, **DB)
    try:
        yield conn
    finally:
        conn.close()


def query(sql, args=None):
    """执行查询，返回 list[dict]。每请求独立连接，避免跨线程共享。

    注意：args 为空时绝不能传 ()/[] 给 pymysql——会触发 % 格式化，
    导致 DATE_FORMAT('%Y-%m') 等语句报 "not enough arguments"。
    """
    with _conn() as conn, conn.cursor() as cur:
        if args:
            cur.execute(sql, args)
        else:
            cur.execute(sql)
        return cur.fetchall()


def table_exists(table):
    rows = query(
        "SELECT COUNT(*) c FROM information_schema.tables "
        "WHERE table_schema = DATABASE() AND table_name = %s", (table,))
    return rows[0]["c"] > 0
