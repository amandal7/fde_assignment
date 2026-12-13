import os
import sqlite3
from pathlib import Path

DEFAULT_DB = "/Users/ankushmandal1407/Downloads/FDE_Assignment_Pack_Kestrel_v1.1/data/kestrel_ops.db"

def get_db_path() -> str:
    env_path = os.getenv("KESTREL_DB_PATH")
    if env_path:
        return env_path
    if Path("data/kestrel_ops.db").exists():
        return "data/kestrel_ops.db"
    return DEFAULT_DB

def get_conn() -> sqlite3.Connection:
    db_path = get_db_path()
    if not Path(db_path).exists():
        raise FileNotFoundError(
            f"Database not found at '{db_path}'. Set KESTREL_DB_PATH=/path/to/kestrel_ops.db"
        )
    conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    return conn

