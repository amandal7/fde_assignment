import os
import sqlite3
from pathlib import Path

def get_db_path() -> str:
    env_path = os.getenv("KESTREL_DB_PATH")
    if env_path and Path(env_path).exists():
        return env_path

    candidates = [
        Path("data/kestrel_ops.db"),
        Path("../data/kestrel_ops.db"),
        Path("../FDE_Assignment_Pack_Kestrel_v1.1/data/kestrel_ops.db"),
        Path.home() / "Downloads/FDE_Assignment_Pack_Kestrel_v1.1/data/kestrel_ops.db",
    ]
    for p in candidates:
        if p.exists():
            return str(p)

    for pattern in ("*/kestrel_ops.db", "*/*/kestrel_ops.db", "*/*/*/kestrel_ops.db"):
        for found in Path("..").glob(pattern):
            return str(found)

    raise FileNotFoundError(
        "kestrel_ops.db not found. Set KESTREL_DB_PATH=/path/to/kestrel_ops.db"
    )

def get_conn() -> sqlite3.Connection:
    db_path = get_db_path()
    conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    return conn
