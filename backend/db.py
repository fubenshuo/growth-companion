"""
会话持久化层。

原来 SESSIONS 是一个进程内的 dict，重启 uvicorn 就清空。
这里换成 SQLite（标准库自带 sqlite3，不用额外装依赖），
每次读写都开一个短连接，MVP 阶段的并发量完全够用。

对外暴露的函数尽量贴近原来 dict 的用法（get / 写入 / 更新），
这样 main.py 里的改动可以降到最小。
"""
import json
import os
import sqlite3
from datetime import datetime, timezone

DB_PATH = os.getenv(
    "SESSIONS_DB_PATH",
    os.path.join(os.path.dirname(os.path.abspath(__file__)), "sessions.db"),
)


def _connect() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db() -> None:
    """建表，幂等，可以每次启动都调用。"""
    conn = _connect()
    try:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS sessions (
                session_id TEXT PRIMARY KEY,
                topic_id   TEXT NOT NULL,
                round      INTEGER NOT NULL,
                history    TEXT NOT NULL,
                finished   INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS user_profiles (
                user_id    TEXT PRIMARY KEY,
                profile    TEXT NOT NULL DEFAULT '{}',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            """
        )
        conn.commit()
    finally:
        conn.close()


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def create_session(session_id: str, topic_id: str, round_num: int, history: list, finished: bool) -> None:
    conn = _connect()
    try:
        now = _now()
        conn.execute(
            """
            INSERT INTO sessions (session_id, topic_id, round, history, finished, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (session_id, topic_id, round_num, json.dumps(history, ensure_ascii=False), int(finished), now, now),
        )
        conn.commit()
    finally:
        conn.close()


def get_session(session_id: str) -> dict | None:
    conn = _connect()
    try:
        row = conn.execute(
            "SELECT topic_id, round, history, finished FROM sessions WHERE session_id = ?",
            (session_id,),
        ).fetchone()
    finally:
        conn.close()
    if row is None:
        return None
    return {
        "topic_id": row["topic_id"],
        "round": row["round"],
        "history": json.loads(row["history"]),
        "finished": bool(row["finished"]),
    }


def update_session(session_id: str, round_num: int, history: list, finished: bool) -> None:
    conn = _connect()
    try:
        conn.execute(
            """
            UPDATE sessions
            SET round = ?, history = ?, finished = ?, updated_at = ?
            WHERE session_id = ?
            """,
            (round_num, json.dumps(history, ensure_ascii=False), int(finished), _now(), session_id),
        )
        conn.commit()
    finally:
        conn.close()


# ── 用户画像（跨会话记忆）──

def get_profile(user_id: str) -> dict:
    """获取用户画像，不存在则返回空 dict。"""
    conn = _connect()
    try:
        row = conn.execute(
            "SELECT profile FROM user_profiles WHERE user_id = ?", (user_id,)
        ).fetchone()
    finally:
        conn.close()
    if row is None:
        return {}
    return json.loads(row["profile"])


def upsert_profile(user_id: str, profile: dict) -> None:
    """创建或更新用户画像。"""
    conn = _connect()
    try:
        now = _now()
        conn.execute(
            """
            INSERT INTO user_profiles (user_id, profile, created_at, updated_at)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(user_id) DO UPDATE SET profile = ?, updated_at = ?
            """,
            (user_id, json.dumps(profile, ensure_ascii=False), now, now,
             json.dumps(profile, ensure_ascii=False), now),
        )
        conn.commit()
    finally:
        conn.close()
