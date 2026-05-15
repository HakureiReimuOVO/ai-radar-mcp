from __future__ import annotations

import os
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Tuple

from .models import RadarItem


def default_state_path(state_path: Optional[str] = None) -> Path:
    return Path(state_path or os.getenv("AI_RADAR_STATE_DB") or "data/seen_items.sqlite").expanduser()


def _connect(state_path: Optional[str] = None) -> sqlite3.Connection:
    path = default_state_path(state_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS seen_items (
            id TEXT PRIMARY KEY,
            source_type TEXT NOT NULL,
            source_name TEXT NOT NULL,
            title TEXT NOT NULL,
            url TEXT NOT NULL,
            published_at TEXT,
            first_seen_at TEXT NOT NULL,
            last_seen_at TEXT NOT NULL,
            seen_count INTEGER NOT NULL DEFAULT 1
        )
        """
    )
    conn.execute("CREATE INDEX IF NOT EXISTS idx_seen_items_source_type ON seen_items(source_type)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_seen_items_url ON seen_items(url)")
    return conn


def apply_incremental_state(
    items: Iterable[RadarItem],
    *,
    only_new: bool,
    mark_seen: bool,
    state_path: Optional[str] = None,
) -> Tuple[List[RadarItem], Dict[str, object]]:
    item_list = list(items)
    if not item_list:
        return [], _meta(state_path, 0, 0, only_new, mark_seen)

    now = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    conn = _connect(state_path)
    try:
        existing_ids = {
            row[0]
            for row in conn.execute(
                f"SELECT id FROM seen_items WHERE id IN ({','.join('?' for _ in item_list)})",
                [item.id for item in item_list],
            )
        }

        returned: List[RadarItem] = []
        new_count = 0
        duplicate_count = 0
        for item in item_list:
            is_new = item.id not in existing_ids
            item.is_new = is_new
            if is_new:
                new_count += 1
            else:
                duplicate_count += 1
            if is_new or not only_new:
                returned.append(item)

        if mark_seen:
            for item in item_list:
                if item.id in existing_ids:
                    conn.execute(
                        """
                        UPDATE seen_items
                        SET last_seen_at = ?, seen_count = seen_count + 1
                        WHERE id = ?
                        """,
                        (now, item.id),
                    )
                else:
                    conn.execute(
                        """
                        INSERT INTO seen_items (
                            id, source_type, source_name, title, url, published_at,
                            first_seen_at, last_seen_at, seen_count
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 1)
                        """,
                        (
                            item.id,
                            item.source_type,
                            item.source_name,
                            item.title,
                            item.url,
                            item.published_at,
                            now,
                            now,
                        ),
                    )
            conn.commit()

        return returned, _meta(state_path, new_count, duplicate_count, only_new, mark_seen)
    finally:
        conn.close()


def reset_seen_items(state_path: Optional[str] = None, source_type: Optional[str] = None) -> Dict[str, object]:
    conn = _connect(state_path)
    try:
        if source_type:
            cursor = conn.execute("DELETE FROM seen_items WHERE source_type = ?", (source_type,))
        else:
            cursor = conn.execute("DELETE FROM seen_items")
        conn.commit()
        return {"state_path": str(default_state_path(state_path)), "deleted": cursor.rowcount, "source_type": source_type}
    finally:
        conn.close()


def seen_stats(state_path: Optional[str] = None) -> Dict[str, object]:
    conn = _connect(state_path)
    try:
        rows = conn.execute(
            "SELECT source_type, COUNT(*), MAX(last_seen_at) FROM seen_items GROUP BY source_type ORDER BY source_type"
        ).fetchall()
        total = conn.execute("SELECT COUNT(*) FROM seen_items").fetchone()[0]
        return {
            "state_path": str(default_state_path(state_path)),
            "total": total,
            "by_source_type": [
                {"source_type": row[0], "count": row[1], "last_seen_at": row[2]}
                for row in rows
            ],
        }
    finally:
        conn.close()


def _meta(state_path: Optional[str], new_count: int, duplicate_count: int, only_new: bool, mark_seen: bool) -> Dict[str, object]:
    return {
        "incremental": {
            "enabled": True,
            "state_path": str(default_state_path(state_path)),
            "only_new": only_new,
            "mark_seen": mark_seen,
            "new_count": new_count,
            "duplicate_count": duplicate_count,
        }
    }
