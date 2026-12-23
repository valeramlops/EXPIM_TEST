from __future__ import annotations

import os
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from functools import lru_cache
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
SQL_DIR = PROJECT_ROOT / "sql"
SCHEMA_PATH = SQL_DIR / "schema.sql"
REPORTS_PATH = SQL_DIR / "reports.sql"
STATIC_DIR = PROJECT_ROOT / "static"
DEFAULT_DB_PATH = PROJECT_ROOT / "data" / "expim.db"


def get_db_path() -> Path:
    env_path = os.environ.get("EXPIM_DB_PATH")
    if env_path:
        return Path(env_path)
    return DEFAULT_DB_PATH


def get_connection(db_path: Path | None = None) -> sqlite3.Connection:
    target = db_path or get_db_path()
    target.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(target), isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA busy_timeout = 5000")
    return conn


@contextmanager
def transaction(conn: sqlite3.Connection) -> Iterator[sqlite3.Connection]:
    if conn.in_transaction:
        raise RuntimeError("Вложенная транзакция SQLite не поддерживается.")
    conn.execute("BEGIN IMMEDIATE")
    try:
        yield conn
        conn.execute("COMMIT")
    except Exception:
        if conn.in_transaction:
            conn.execute("ROLLBACK")
        raise


def init_schema(conn: sqlite3.Connection) -> None:
    schema_sql = SCHEMA_PATH.read_text(encoding="utf-8")
    conn.executescript(schema_sql)
    conn.execute("PRAGMA foreign_keys = ON")


@lru_cache(maxsize=1)
def load_named_queries(path: Path = REPORTS_PATH) -> dict[str, str]:
    text = path.read_text(encoding="utf-8")
    queries: dict[str, str] = {}
    current_name: str | None = None
    buffer: list[str] = []

    for raw_line in text.splitlines():
        stripped = raw_line.strip()
        if stripped.startswith("-- name:"):
            if current_name is not None:
                queries[current_name] = "\n".join(buffer).strip()
            name = stripped.removeprefix("-- name:").strip()
            if not name:
                raise ValueError("Обнаружен пустой заголовок -- name: в sql/reports.sql")
            if name in queries:
                raise ValueError(f"Дублирующееся имя SQL-запроса: {name}")
            current_name = name
            buffer = []
        elif current_name is not None:
            buffer.append(raw_line)

    if current_name is not None:
        queries[current_name] = "\n".join(buffer).strip()

    return queries
