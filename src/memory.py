from __future__ import annotations

import sqlite3
import datetime
from dataclasses import dataclass
from typing import Any, Dict, List, Optional

from .text_utils import clean_response, sanitize_summary_text, strip_output_labels


@dataclass
class ProfileCard:
    user_id: str
    username: str
    display_name: str
    preferred_name: str = ""
    relationship: str = ""
    traits: str = ""
    notes: str = ""
    affinity: int = 0
    last_seen: str = ""


class MemoryStore:
    def __init__(self, db_file: str):
        self.db = sqlite3.connect(db_file)
        self.db.row_factory = sqlite3.Row
        self.cur = self.db.cursor()
        self._setup_schema()

    def _row_to_dict(self, row):
        if row is None: return None
        try: return dict(row)
        except Exception: return None

    def _ensure_column(self, table: str, column_def: str) -> None:
        col_name = column_def.split()[0]
        rows = self.cur.execute(f"PRAGMA table_info({table})").fetchall()
        cols = {r["name"] for r in rows}
        if col_name in cols: return
        self.cur.execute(f"ALTER TABLE {table} ADD COLUMN {column_def}")
        self.db.commit()

    def _setup_schema(self):
        self.cur.execute("""
        CREATE TABLE IF NOT EXISTS history (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            channel_id TEXT NOT NULL,
            guild_id TEXT DEFAULT '',
            role TEXT NOT NULL,
            speaker_id TEXT DEFAULT '',
            speaker_name TEXT NOT NULL,
            content TEXT NOT NULL,
            attachments TEXT DEFAULT '',
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP
        )
        """)

        self.cur.execute("""
        CREATE TABLE IF NOT EXISTS profiles (
            user_id TEXT PRIMARY KEY,
            username TEXT DEFAULT '',
            display_name TEXT DEFAULT '',
            preferred_name TEXT DEFAULT '',
            relationship TEXT DEFAULT '',
            traits TEXT DEFAULT '',
            notes TEXT DEFAULT '',
            affinity INTEGER DEFAULT 0,
            last_seen DATETIME DEFAULT CURRENT_TIMESTAMP
        )
        """)

        self.cur.execute("""
        CREATE TABLE IF NOT EXISTS user_cards (
            user_id TEXT PRIMARY KEY,
            username TEXT DEFAULT '',
            display_name TEXT DEFAULT '',
            summary TEXT DEFAULT '',
            interests TEXT DEFAULT '',
            communication_style TEXT DEFAULT '',
            traits TEXT DEFAULT '',
            relationship TEXT DEFAULT '',
            relationship_trend TEXT DEFAULT '',
            opinion TEXT DEFAULT '',
            topics TEXT DEFAULT '',
            activity_level TEXT DEFAULT '',
            behaviors TEXT DEFAULT '',
            notes TEXT DEFAULT '',
            affinity INTEGER DEFAULT 0,
            messages_seen INTEGER DEFAULT 0,
            last_seen DATETIME DEFAULT CURRENT_TIMESTAMP,
            updated_at DATETIME DEFAULT CURRENT_TIMESTAMP
        )
        """)

        self.cur.execute("""
        CREATE TABLE IF NOT EXISTS facts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            subject_id TEXT DEFAULT '',
            subject_name TEXT DEFAULT '',
            key TEXT NOT NULL,
            value TEXT NOT NULL,
            confidence REAL DEFAULT 0.7,
            source TEXT DEFAULT 'chat',
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            updated_at DATETIME DEFAULT CURRENT_TIMESTAMP
        )
        """)

        self.cur.execute("""
        CREATE TABLE IF NOT EXISTS prefs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id TEXT NOT NULL,
            key TEXT NOT NULL,
            value TEXT NOT NULL,
            weight REAL DEFAULT 0.0,
            source TEXT DEFAULT 'feedback',
            updated_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(user_id, key, value)
        )
        """)

        self.cur.execute("""
        CREATE TABLE IF NOT EXISTS episodes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            channel_id TEXT DEFAULT '',
            guild_id TEXT DEFAULT '',
            user_id TEXT DEFAULT '',
            user_name TEXT DEFAULT '',
            episode_type TEXT DEFAULT 'message',
            summary TEXT NOT NULL,
            importance REAL DEFAULT 0.5,
            emotion TEXT DEFAULT '',
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP
        )
        """)

        self.cur.execute("""
        CREATE TABLE IF NOT EXISTS channel_meta (
            channel_id TEXT PRIMARY KEY,
            summary TEXT DEFAULT '',
            summary_timestamp DATETIME,
            message_count INTEGER DEFAULT 0,
            last_summary_count INTEGER DEFAULT 0,
            mood TEXT DEFAULT 'calm',
            energy REAL DEFAULT 0.5,
            sass REAL DEFAULT 0.5,
            last_target_channel_id TEXT DEFAULT '',
            last_target_user_id TEXT DEFAULT '',
            last_action_type TEXT DEFAULT '',
            last_read_limit INTEGER DEFAULT 0,
            last_read_anchor_message_id TEXT DEFAULT '',
            last_read_summary TEXT DEFAULT '',
            last_autonomy_at DATETIME,
            last_interjection_at DATETIME,
            last_emoji_at DATETIME,
            updated_at DATETIME DEFAULT CURRENT_TIMESTAMP
        )
        """)
        self._ensure_column("channel_meta", "last_read_anchor_message_id TEXT DEFAULT ''")
        self._ensure_column("channel_meta", "last_autonomy_at TEXT")
        self._ensure_column("channel_meta", "last_interjection_at TEXT")
        self._ensure_column("channel_meta", "last_emoji_at TEXT")
        self.db.commit()

    def ensure_profile(self, user_id: str, username: str = "", display_name: str = ""):
        self.cur.execute("INSERT INTO profiles (user_id, username, display_name, last_seen) VALUES (?, ?, ?, CURRENT_TIMESTAMP) ON CONFLICT(user_id) DO UPDATE SET username=excluded.username, display_name=excluded.display_name, last_seen=CURRENT_TIMESTAMP", (user_id, username, display_name))
        self.db.commit()

    def get_profile(self, user_id: str) -> Optional[ProfileCard]:
        row = self.cur.execute("SELECT * FROM profiles WHERE user_id = ?", (user_id,)).fetchone()
        if not row: return None
        return ProfileCard(user_id=row["user_id"], username=row["username"] or "", display_name=row["display_name"] or "", preferred_name=row["preferred_name"] or "", relationship=row["relationship"] or "", traits=row["traits"] or "", notes=row["notes"] or "", affinity=int(row["affinity"] or 0), last_seen=row["last_seen"] or "")

    def upsert_profile_fields(self, user_id: str, **fields: Any):
        if not fields: return
        sets = ", ".join([f"{k} = ?" for k in fields.keys()])
        self.cur.execute(f"UPDATE profiles SET {sets}, last_seen = CURRENT_TIMESTAMP WHERE user_id = ?", list(fields.values()) + [user_id])
        self.db.commit()

    def adjust_affinity(self, user_id: str, delta: int):
        self.cur.execute("UPDATE profiles SET affinity = affinity + ?, last_seen = CURRENT_TIMESTAMP WHERE user_id = ?", (delta, user_id))
        self.cur.execute("UPDATE user_cards SET affinity = affinity + ?, last_seen = CURRENT_TIMESTAMP WHERE user_id = ?", (delta, user_id))
        self.db.commit()

    def ensure_user_card(self, user_id: str, username: str = "", display_name: str = ""):
        self.cur.execute("INSERT INTO user_cards (user_id, username, display_name, last_seen) VALUES (?, ?, ?, CURRENT_TIMESTAMP) ON CONFLICT(user_id) DO UPDATE SET username=excluded.username, display_name=excluded.display_name, last_seen=CURRENT_TIMESTAMP", (user_id, username, display_name))
        self.db.commit()

    def bump_user_card(self, user_id: str, username: str = "", display_name: str = "") -> Dict[str, Any]:
        self.ensure_user_card(user_id, username, display_name)
        self.cur.execute("UPDATE user_cards SET messages_seen = messages_seen + 1, last_seen = CURRENT_TIMESTAMP, updated_at = CURRENT_TIMESTAMP WHERE user_id = ?", (user_id,))
        self.db.commit()
        return self._row_to_dict(self.cur.execute("SELECT * FROM user_cards WHERE user_id = ?", (user_id,)).fetchone())

    def get_user_card(self, user_id: str) -> Optional[Dict[str, Any]]:
        return self._row_to_dict(self.cur.execute("SELECT * FROM user_cards WHERE user_id = ?", (user_id,)).fetchone())

    def update_user_card(self, user_id: str, **fields: Any):
        if not fields: return
        sets = ", ".join([f"{k} = ?" for k in fields.keys()])
        self.cur.execute(f"UPDATE user_cards SET {sets}, updated_at = CURRENT_TIMESTAMP WHERE user_id = ?", list(fields.values()) + [user_id])
        self.db.commit()

    def upsert_fact(self, subject_id: str, subject_name: str, key: str, value: str, confidence: float = 0.7, source: str = "chat"):
        self.cur.execute("INSERT INTO facts (subject_id, subject_name, key, value, confidence, source, updated_at) VALUES (?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)", (subject_id, subject_name, key, value, confidence, source))
        self.db.commit()

    def add_episode(self, channel_id: str, guild_id: str, user_id: str, user_name: str, summary: str, episode_type: str = "message", importance: float = 0.5, emotion: str = ""):
        self.cur.execute("INSERT INTO episodes (channel_id, guild_id, user_id, user_name, episode_type, summary, importance, emotion) VALUES (?, ?, ?, ?, ?, ?, ?, ?)", (channel_id, guild_id, user_id, user_name, episode_type, summary, importance, emotion))
        self.db.commit()

    def add_message(self, channel_id: str, guild_id: str, role: str, speaker_id: str, speaker_name: str, content: str, attachments: str = ""):
        self.cur.execute("INSERT INTO history (channel_id, guild_id, role, speaker_id, speaker_name, content, attachments) VALUES (?, ?, ?, ?, ?, ?, ?)", (channel_id, guild_id, role, speaker_id, speaker_name, content, attachments))
        self.cur.execute("INSERT INTO channel_meta (channel_id, message_count) VALUES (?, 1) ON CONFLICT(channel_id) DO UPDATE SET message_count = message_count + 1", (channel_id,))
        self.db.commit()

    def get_recent_history(self, channel_id: str, limit: int = 8):
        rows = self.cur.execute("SELECT * FROM history WHERE channel_id = ? ORDER BY id DESC LIMIT ?", (channel_id, limit)).fetchall()[::-1]
        return [{"role": r["role"], "content": f"{r['speaker_name']}: {r['content']}" if r["role"] != "assistant" else r["content"]} for r in rows]

    def get_recent_history_rows(self, channel_id: str, limit: int = 8):
        return [self._row_to_dict(r) for r in self.cur.execute("SELECT * FROM history WHERE channel_id = ? ORDER BY id DESC LIMIT ?", (channel_id, limit)).fetchall()[::-1]]

    def get_recent_user_history(self, user_id: str, limit: int = 8):
        return [self._row_to_dict(r) for r in self.cur.execute("SELECT * FROM history WHERE speaker_id = ? ORDER BY id DESC LIMIT ?", (user_id, limit)).fetchall()[::-1]]

    def build_profile_card(self, subject_id: str = "", subject_name: str = "") -> str:
        p = self.get_profile(subject_id); c = self.get_user_card(subject_id)
        res = []
        if p: res.append(f"Name: {p.display_name}, Affinity: {p.affinity}")
        if c: res.append(f"Summary: {c.get('summary')}")
        return "\n".join(res) or "no data"

    def get_channel_meta(self, channel_id: str):
        row = self.cur.execute("SELECT * FROM channel_meta WHERE channel_id = ?", (channel_id,)).fetchone()
        if not row:
            self.cur.execute("INSERT INTO channel_meta (channel_id) VALUES (?)", (channel_id,))
            self.db.commit()
            row = self.cur.execute("SELECT * FROM channel_meta WHERE channel_id = ?", (channel_id,)).fetchone()
        return self._row_to_dict(row)

    def update_channel_meta(self, channel_id: str, **fields: Any):
        if not fields: return
        sets = ", ".join([f"{k} = ?" for k in fields.keys()])
        self.cur.execute(f"UPDATE channel_meta SET {sets}, updated_at = CURRENT_TIMESTAMP WHERE channel_id = ?", list(fields.values()) + [channel_id])
        self.db.commit()

    def record_read_state(self, channel_id: str, target_channel_id: str, limit: int, anchor_message_id: str, summary: str = ""):
        self.update_channel_meta(channel_id, last_action_type="read_channel", last_target_channel_id=target_channel_id, last_read_limit=limit, last_read_anchor_message_id=anchor_message_id, last_read_summary=summary)

    def record_autonomy_state(self, channel_id: str, interjection_type: str = "", count: int = 0):
        now = datetime.datetime.now().isoformat()
        upd = {"last_autonomy_at": now}
        if interjection_type in ["reply", "short_interject"]: upd["last_interjection_at"] = now
        elif interjection_type == "react": upd["last_emoji_at"] = now
        self.update_channel_meta(channel_id, **upd)

    def get_summary(self, channel_id: str) -> str:
        meta = self.get_channel_meta(channel_id)
        return meta.get("summary") or ""
