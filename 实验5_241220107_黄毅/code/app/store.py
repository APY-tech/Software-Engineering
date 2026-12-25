"""SQLite 仓储：账号、会话令牌与业务记录。

数据文件放在环境变量 DATA_DIR 指定的目录（容器内为 /data），
使用唯一约束与 BEGIN IMMEDIATE 事务保证并发写入的原子性。
"""

from __future__ import annotations

import os
import sqlite3
from contextlib import contextmanager
from typing import Iterator

_SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS accounts (
    seq           INTEGER PRIMARY KEY AUTOINCREMENT,
    username      TEXT NOT NULL UNIQUE,
    display_name  TEXT NOT NULL,
    role          TEXT NOT NULL,
    status        TEXT NOT NULL,
    password_hash TEXT NOT NULL,
    is_initial    INTEGER NOT NULL DEFAULT 0,
    created_at    TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS tokens (
    token_hash  TEXT PRIMARY KEY,
    account_seq INTEGER NOT NULL REFERENCES accounts(seq) ON DELETE CASCADE,
    created_at  TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS items (
    seq        INTEGER PRIMARY KEY AUTOINCREMENT,
    value      INTEGER NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS item_details (
    item_seq INTEGER PRIMARY KEY REFERENCES items(seq) ON DELETE CASCADE,
    seller TEXT NOT NULL,
    name TEXT NOT NULL,
    category TEXT NOT NULL,
    description TEXT NOT NULL
);
CREATE TRIGGER IF NOT EXISTS default_item_details AFTER INSERT ON items
BEGIN
    INSERT INTO item_details VALUES
        (NEW.seq, '校园寄售处', '寄售商品 i' || NEW.seq, '其他', '由校园寄售处代售');
END;
INSERT OR IGNORE INTO item_details
    SELECT seq, '校园寄售处', '寄售商品 i' || seq, '其他', '由校园寄售处代售'
    FROM items WHERE NOT EXISTS
        (SELECT 1 FROM item_details WHERE item_seq = items.seq);
"""


class Store:
    """一个 SQLite 文件对应一个数据区。"""

    def __init__(self, data_dir: str) -> None:
        os.makedirs(data_dir, exist_ok=True)
        self.path = os.path.join(data_dir, "campustrade.db")
        self._init_schema()

    def connect(self) -> sqlite3.Connection:
        """每次请求新建连接，线程之间互不共享。"""
        conn = sqlite3.connect(self.path, timeout=10.0, isolation_level=None)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute("PRAGMA busy_timeout = 10000")
        return conn

    def _init_schema(self) -> None:
        conn = self.connect()
        try:
            conn.execute("PRAGMA journal_mode = WAL")
            conn.execute("PRAGMA synchronous = NORMAL")
            conn.executescript(_SCHEMA)
        finally:
            conn.close()

    @contextmanager
    def write(self) -> Iterator[sqlite3.Connection]:
        """写事务：BEGIN IMMEDIATE 先取写锁，并发请求在此串行化。"""
        conn = self.connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
            yield conn
            conn.execute("COMMIT")
        except BaseException:
            if conn.in_transaction:
                conn.execute("ROLLBACK")
            raise
        finally:
            conn.close()

    @contextmanager
    def read(self) -> Iterator[sqlite3.Connection]:
        """读事务：一条查询一个快照。"""
        conn = self.connect()
        try:
            conn.execute("BEGIN")
            yield conn
        finally:
            conn.execute("ROLLBACK")
            conn.close()

    def is_initialized(self) -> bool:
        """初始化标记已提交，或账号表已非空。"""
        with self.read() as conn:
            row = conn.execute(
                "SELECT value FROM meta WHERE key = 'initialized'").fetchone()
            if row is not None and row["value"] == "true":
                return True
            count = conn.execute("SELECT COUNT(*) FROM accounts").fetchone()[0]
            return count > 0
