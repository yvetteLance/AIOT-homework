"""SQLite persistence for Lab 7 (meetings, translations, lifelogs, bench_runs)."""
from __future__ import annotations

import json
import sqlite3
import threading
import time
from pathlib import Path


class RecordStore:
    def __init__(self, db_path: str | Path):
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self) -> None:
        with self._lock, self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS meetings (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    title TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    duration_ms INTEGER NOT NULL DEFAULT 0,
                    asr_engine TEXT NOT NULL,
                    transcript TEXT NOT NULL,
                    summary TEXT NOT NULL,
                    decisions_json TEXT NOT NULL,
                    actions_json TEXT NOT NULL,
                    keywords_json TEXT NOT NULL,
                    degraded INTEGER NOT NULL DEFAULT 0
                );
                CREATE TABLE IF NOT EXISTS translations (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    created_at TEXT NOT NULL,
                    source_lang TEXT NOT NULL,
                    target_lang TEXT NOT NULL,
                    source_text TEXT NOT NULL,
                    target_text TEXT NOT NULL,
                    asr_engine TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS lifelogs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    created_at TEXT NOT NULL,
                    raw_text TEXT NOT NULL,
                    title TEXT NOT NULL,
                    category TEXT NOT NULL,
                    tags_json TEXT NOT NULL,
                    mood TEXT NOT NULL,
                    actions_json TEXT NOT NULL,
                    asr_engine TEXT NOT NULL,
                    degraded INTEGER NOT NULL DEFAULT 0
                );
                CREATE TABLE IF NOT EXISTS bench_runs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    created_at TEXT NOT NULL,
                    device TEXT NOT NULL,
                    platform TEXT NOT NULL,
                    engine TEXT NOT NULL,
                    kind TEXT NOT NULL,
                    item_id TEXT NOT NULL,
                    ref_text TEXT NOT NULL,
                    text TEXT NOT NULL,
                    first_ms REAL NOT NULL,
                    total_ms REAL NOT NULL,
                    audio_ms REAL NOT NULL,
                    bytes INTEGER NOT NULL,
                    cer REAL,
                    rtf REAL,
                    notes TEXT NOT NULL DEFAULT ''
                );
                """
            )

    @staticmethod
    def _now_iso() -> str:
        return time.strftime("%Y-%m-%d %H:%M:%S", time.localtime())

    # ---- meetings ----
    def insert_meeting(
        self,
        title: str,
        duration_ms: int,
        asr_engine: str,
        transcript: str,
        summary: str,
        decisions: list,
        actions: list,
        keywords: list,
        degraded: bool,
    ) -> dict:
        created = self._now_iso()
        with self._lock, self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO meetings
                (title, created_at, duration_ms, asr_engine, transcript, summary, decisions_json, actions_json, keywords_json, degraded)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    title,
                    created,
                    int(duration_ms),
                    asr_engine,
                    transcript,
                    summary,
                    json.dumps(decisions, ensure_ascii=False),
                    json.dumps(actions, ensure_ascii=False),
                    json.dumps(keywords, ensure_ascii=False),
                    1 if degraded else 0,
                ),
            )
            rid = cur.lastrowid
        return {
            "id": rid,
            "title": title,
            "created_at": created,
            "duration_ms": int(duration_ms),
            "asr_engine": asr_engine,
            "transcript": transcript,
            "summary": summary,
            "decisions": decisions,
            "actions": actions,
            "keywords": keywords,
            "degraded": bool(degraded),
        }

    def list_meetings(self, limit: int = 50, offset: int = 0, q: str = "") -> tuple[list[dict], int]:
        where = "WHERE title LIKE ? OR transcript LIKE ? OR summary LIKE ?" if q else ""
        params = [f"%{q}%", f"%{q}%", f"%{q}%"] if q else []
        with self._lock, self._connect() as conn:
            total = conn.execute(f"SELECT COUNT(*) FROM meetings {where}", params).fetchone()[0]
            rows = conn.execute(
                f"SELECT * FROM meetings {where} ORDER BY id DESC LIMIT ? OFFSET ?",
                [*params, limit, offset],
            ).fetchall()
        items = [
            {
                "id": r["id"],
                "title": r["title"],
                "created_at": r["created_at"],
                "duration_ms": r["duration_ms"],
                "asr_engine": r["asr_engine"],
                "transcript": r["transcript"],
                "summary": r["summary"],
                "decisions": json.loads(r["decisions_json"]),
                "actions": json.loads(r["actions_json"]),
                "keywords": json.loads(r["keywords_json"]),
                "degraded": bool(r["degraded"]),
            }
            for r in rows
        ]
        return items, total

    def get_meeting(self, rid: int) -> dict | None:
        with self._lock, self._connect() as conn:
            r = conn.execute("SELECT * FROM meetings WHERE id = ?", (rid,)).fetchone()
        if not r:
            return None
        return {
            "id": r["id"],
            "title": r["title"],
            "created_at": r["created_at"],
            "duration_ms": r["duration_ms"],
            "asr_engine": r["asr_engine"],
            "transcript": r["transcript"],
            "summary": r["summary"],
            "decisions": json.loads(r["decisions_json"]),
            "actions": json.loads(r["actions_json"]),
            "keywords": json.loads(r["keywords_json"]),
            "degraded": bool(r["degraded"]),
        }

    def delete_meeting(self, rid: int) -> bool:
        with self._lock, self._connect() as conn:
            cur = conn.execute("DELETE FROM meetings WHERE id = ?", (rid,))
            return cur.rowcount > 0

    # ---- translations ----
    def insert_translation(
        self, source_lang: str, target_lang: str, source_text: str, target_text: str, asr_engine: str
    ) -> dict:
        created = self._now_iso()
        with self._lock, self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO translations (created_at, source_lang, target_lang, source_text, target_text, asr_engine)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (created, source_lang, target_lang, source_text, target_text, asr_engine),
            )
            rid = cur.lastrowid
        return {
            "id": rid,
            "created_at": created,
            "source_lang": source_lang,
            "target_lang": target_lang,
            "source_text": source_text,
            "target_text": target_text,
            "asr_engine": asr_engine,
        }

    def list_translations(self, limit: int = 50, offset: int = 0, q: str = "") -> tuple[list[dict], int]:
        where = "WHERE source_text LIKE ? OR target_text LIKE ?" if q else ""
        params = [f"%{q}%", f"%{q}%"] if q else []
        with self._lock, self._connect() as conn:
            total = conn.execute(f"SELECT COUNT(*) FROM translations {where}", params).fetchone()[0]
            rows = conn.execute(
                f"SELECT * FROM translations {where} ORDER BY id DESC LIMIT ? OFFSET ?",
                [*params, limit, offset],
            ).fetchall()
        return [dict(r) for r in rows], total

    def delete_translation(self, rid: int) -> bool:
        with self._lock, self._connect() as conn:
            return conn.execute("DELETE FROM translations WHERE id = ?", (rid,)).rowcount > 0

    # ---- lifelogs ----
    def insert_lifelog(
        self,
        raw_text: str,
        title: str,
        category: str,
        tags: list[str],
        mood: str,
        actions: list[str],
        asr_engine: str,
        degraded: bool,
    ) -> dict:
        created = self._now_iso()
        with self._lock, self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO lifelogs
                (created_at, raw_text, title, category, tags_json, mood, actions_json, asr_engine, degraded)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    created,
                    raw_text,
                    title,
                    category,
                    json.dumps(tags, ensure_ascii=False),
                    mood,
                    json.dumps(actions, ensure_ascii=False),
                    asr_engine,
                    1 if degraded else 0,
                ),
            )
            rid = cur.lastrowid
        return {
            "id": rid,
            "created_at": created,
            "raw_text": raw_text,
            "title": title,
            "category": category,
            "tags": tags,
            "mood": mood,
            "actions": actions,
            "asr_engine": asr_engine,
            "degraded": bool(degraded),
        }

    def list_lifelogs(
        self, limit: int = 50, offset: int = 0, q: str = "", category: str = ""
    ) -> tuple[list[dict], int]:
        clauses, params = [], []
        if q:
            clauses.append("(raw_text LIKE ? OR title LIKE ? OR tags_json LIKE ?)")
            params.extend([f"%{q}%", f"%{q}%", f"%{q}%"])
        if category:
            clauses.append("category = ?")
            params.append(category)
        where = ("WHERE " + " AND ".join(clauses)) if clauses else ""
        with self._lock, self._connect() as conn:
            total = conn.execute(f"SELECT COUNT(*) FROM lifelogs {where}", params).fetchone()[0]
            rows = conn.execute(
                f"SELECT * FROM lifelogs {where} ORDER BY id DESC LIMIT ? OFFSET ?",
                [*params, limit, offset],
            ).fetchall()
        items = [
            {
                "id": r["id"],
                "created_at": r["created_at"],
                "raw_text": r["raw_text"],
                "title": r["title"],
                "category": r["category"],
                "tags": json.loads(r["tags_json"]),
                "mood": r["mood"],
                "actions": json.loads(r["actions_json"]),
                "asr_engine": r["asr_engine"],
                "degraded": bool(r["degraded"]),
            }
            for r in rows
        ]
        return items, total

    def delete_lifelog(self, rid: int) -> bool:
        with self._lock, self._connect() as conn:
            return conn.execute("DELETE FROM lifelogs WHERE id = ?", (rid,)).rowcount > 0

    def lifelog_stats(self) -> dict[str, int]:
        with self._lock, self._connect() as conn:
            rows = conn.execute("SELECT category, COUNT(*) AS cnt FROM lifelogs GROUP BY category").fetchall()
        return {r["category"]: r["cnt"] for r in rows}

    # ---- bench_runs ----
    def insert_bench_run(self, row: dict) -> int:
        created = self._now_iso()
        with self._lock, self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO bench_runs
                (created_at, device, platform, engine, kind, item_id, ref_text, text,
                 first_ms, total_ms, audio_ms, bytes, cer, rtf, notes)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    created,
                    row["device"],
                    row["platform"],
                    row["engine"],
                    row["kind"],
                    row["item_id"],
                    row["ref_text"],
                    row["text"],
                    float(row["first_ms"]),
                    float(row["total_ms"]),
                    float(row["audio_ms"]),
                    int(row["bytes"]),
                    row.get("cer"),
                    row.get("rtf"),
                    row.get("notes", ""),
                ),
            )
            return int(cur.lastrowid)

    def list_bench_runs(self) -> list[dict]:
        with self._lock, self._connect() as conn:
            rows = conn.execute("SELECT * FROM bench_runs ORDER BY id ASC").fetchall()
        return [dict(r) for r in rows]

    def clear_bench_runs(self) -> int:
        with self._lock, self._connect() as conn:
            return conn.execute("DELETE FROM bench_runs").rowcount
