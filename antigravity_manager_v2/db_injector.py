from __future__ import annotations

import base64
import os
import sqlite3
from pathlib import Path

from .protobuf_utils import create_oauth_field, remove_field


def get_db_path(custom_path: str | None = None) -> Path:
    if custom_path:
        candidate = Path(custom_path)
        if candidate.exists():
            return candidate

    appdata = os.getenv("APPDATA")
    if not appdata:
        raise RuntimeError("无法获取 APPDATA 环境变量")
    return Path(appdata) / "Antigravity" / "User" / "globalStorage" / "state.vscdb"


def inject_token(
    access_token: str,
    refresh_token: str,
    expiry: int,
    db_path: str | None = None,
) -> str:
    path = get_db_path(db_path)
    if not path.exists():
        raise FileNotFoundError(f"未找到数据库: {path}")

    conn = sqlite3.connect(path)
    try:
        cursor = conn.cursor()
        cursor.execute(
            "SELECT value FROM ItemTable WHERE key = ?",
            ("jetskiStateSync.agentManagerInitState",),
        )
        row = cursor.fetchone()
        if not row:
            raise RuntimeError("未找到登录状态数据 (jetskiStateSync.agentManagerInitState)")

        current_data = row[0]
        blob = base64.b64decode(current_data)
        clean_data = remove_field(blob, 6)
        new_field = create_oauth_field(access_token, refresh_token, expiry)
        final_data = clean_data + new_field
        final_b64 = base64.b64encode(final_data).decode()

        cursor.execute(
            "UPDATE ItemTable SET value = ? WHERE key = ?",
            (final_b64, "jetskiStateSync.agentManagerInitState"),
        )
        cursor.execute(
            "INSERT OR REPLACE INTO ItemTable (key, value) VALUES (?, ?)",
            ("antigravityOnboarding", "true"),
        )
        conn.commit()
    finally:
        conn.close()

    return f"Token 注入成功！\n数据库: {path}"
