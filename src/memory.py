from __future__ import annotations

import sqlite3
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
        if row is None:
            return None
        try:
            if hasattr(row, "keys"):
                return {k: row[k] for k in row.keys()}
        except Exception:
            pass
        try:
            return dict(row)
        except Exception:
            return None

    def _ensure_column(self, table: str, column_def: str) -> None:
        col_name = column_def.split()[0]
        rows = self.cur.execute(f"PRAGMA table_info({table})").fetchall()
        cols = {r["name"] for r in rows}
        if col_name in cols:
            return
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
        CREATE TABLE IF NOT EXISTS channel_meta (
            channel_id TEXT PRIMARY KEY,
            summary TEXT DEFAULT '',
            summary_timestamp TEXT,
            message_count INTEGER DEFAULT 0,
            last_summary_count INTEGER DEFAULT 0,
            mood TEXT DEFAULT 'calm',
            energy REAL DEFAULT 0.5,
            sass REAL DEFAULT 0.5,
            last_target_channel_id TEXT DEFAULT '',
            last_target_user_id TEXT DEFAULT '',
            last_action_type TEXT DEFAULT '',
            last_reaction TEXT DEFAULT '',
            last_bot_post_count INTEGER DEFAULT 0,
            last_read_limit INTEGER DEFAULT 0,
            last_read_anchor_message_id TEXT DEFAULT '',
            last_read_first_message_id TEXT DEFAULT '',
            last_read_last_message_id TEXT DEFAULT '',
            last_read_summary TEXT DEFAULT '',
            last_autonomy_count INTEGER DEFAULT 0,
            last_autonomy_at TEXT,
            last_interjection_at TEXT,
            last_emoji_at TEXT,
            last_interjection_type TEXT DEFAULT '',
            updated_at DATETIME DEFAULT CURRENT_TIMESTAMP
        )
        """)

        self.cur.execute("CREATE TABLE IF NOT EXISTS schema_version (version INTEGER PRIMARY KEY)")
        v = self.cur.execute("SELECT version FROM schema_version").fetchone()
        if not v:
            self.cur.execute("INSERT INTO schema_version (version) VALUES (1)")
            self.db.commit()

        # Migrations for existing user_cards
        cols_to_ensure_user_cards = [
            "summary TEXT DEFAULT ''",
            "interests TEXT DEFAULT ''",
            "communication_style TEXT DEFAULT ''",
            "traits TEXT DEFAULT ''",
            "relationship TEXT DEFAULT ''",
            "relationship_trend TEXT DEFAULT ''",
            "opinion TEXT DEFAULT ''",
            "topics TEXT DEFAULT ''",
            "activity_level TEXT DEFAULT ''",
            "behaviors TEXT DEFAULT ''",
            "notes TEXT DEFAULT ''",
            "affinity INTEGER DEFAULT 0",
            "messages_seen INTEGER DEFAULT 0"
        ]
        for c in cols_to_ensure_user_cards:
            self._ensure_column("user_cards", c)

        # Migrations for existing channel_meta
        cols_to_ensure_meta = [
            "last_read_anchor_message_id TEXT DEFAULT ''",
            "last_autonomy_at TEXT",
            "last_interjection_at TEXT",
            "last_emoji_at TEXT",
            "last_read_summary TEXT DEFAULT ''",
            "last_action_type TEXT DEFAULT ''",
            "last_target_channel_id TEXT DEFAULT ''",
            "last_read_limit INTEGER DEFAULT 0",
            "last_read_first_message_id TEXT DEFAULT ''",
            "last_read_last_message_id TEXT DEFAULT ''",
            "last_autonomy_count INTEGER DEFAULT 0"
        ]
        for c in cols_to_ensure_meta:
            self._ensure_column("channel_meta", c)

        self.cur.execute("UPDATE channel_meta SET last_autonomy_at = CURRENT_TIMESTAMP WHERE last_autonomy_at IS NULL OR last_autonomy_at = ''")
        self.cur.execute("UPDATE channel_meta SET last_interjection_at = CURRENT_TIMESTAMP WHERE last_interjection_at IS NULL OR last_interjection_at = ''")
        self.cur.execute("UPDATE channel_meta SET last_emoji_at = CURRENT_TIMESTAMP WHERE last_emoji_at IS NULL OR last_emoji_at = ''")

        self.db.commit()

    def ensure_profile(self, user_id: str, username: str = "", display_name: str = "") -> None:
        self.cur.execute(
            """
            INSERT INTO profiles (user_id, username, display_name, last_seen)
            VALUES (?, ?, ?, CURRENT_TIMESTAMP)
            ON CONFLICT(user_id) DO UPDATE SET
                username=excluded.username,
                display_name=excluded.display_name,
                last_seen=CURRENT_TIMESTAMP
            """,
            (user_id, username or "", display_name or ""),
        )
        self.db.commit()

    def get_profile(self, user_id: str) -> Optional[ProfileCard]:
        row = self.cur.execute("SELECT * FROM profiles WHERE user_id = ?", (user_id,)).fetchone()
        if not row: return None
        return ProfileCard(
            user_id=row["user_id"],
            username=row["username"] or "",
            display_name=row["display_name"] or "",
            preferred_name=row["preferred_name"] or "",
            relationship=row["relationship"] or "",
            traits=row["traits"] or "",
            notes=row["notes"] or "",
            affinity=int(row["affinity"] or 0),
            last_seen=row["last_seen"] or "",
        )

    def upsert_profile_fields(self, user_id: str, **fields: Any) -> None:
        if not fields: return
        allowed = {"username", "display_name", "preferred_name", "relationship", "traits", "notes", "affinity"}
        updates = {k: v for k, v in fields.items() if k in allowed}
        if not updates: return
        sets = ", ".join([f"{k} = ?" for k in updates.keys()])
        values = list(updates.values())
        values.append(user_id)
        self.cur.execute(f"UPDATE profiles SET {sets}, last_seen = CURRENT_TIMESTAMP WHERE user_id = ?", values)
        self.db.commit()

    def adjust_affinity(self, user_id: str, delta: int) -> None:
        self.cur.execute("UPDATE profiles SET affinity = COALESCE(affinity, 0) + ?, last_seen = CURRENT_TIMESTAMP WHERE user_id = ?", (delta, user_id))
        self.cur.execute("UPDATE user_cards SET affinity = COALESCE(affinity, 0) + ?, updated_at = CURRENT_TIMESTAMP WHERE user_id = ?", (delta, user_id))
        self.db.commit()

    def ensure_user_card(self, user_id: str, username: str = "", display_name: str = "") -> None:
        self.cur.execute(
            """
            INSERT INTO user_cards (user_id, username, display_name, last_seen)
            VALUES (?, ?, ?, CURRENT_TIMESTAMP)
            ON CONFLICT(user_id) DO UPDATE SET
                username=COALESCE(excluded.username, username),
                display_name=COALESCE(excluded.display_name, display_name),
                last_seen=CURRENT_TIMESTAMP
            """,
            (user_id, username or "", display_name or ""),
        )
        self.db.commit()

    def bump_user_card(self, user_id: str, username: str = "", display_name: str = "") -> Dict[str, Any]:
        self.ensure_user_card(user_id, username, display_name)
        self.cur.execute(
            "UPDATE user_cards SET messages_seen = COALESCE(messages_seen, 0) + 1, last_seen = CURRENT_TIMESTAMP WHERE user_id = ?",
            (user_id,)
        )
        self.db.commit()
        return self.get_user_card(user_id) or {}

    def get_user_card(self, user_id: str) -> Optional[Dict[str, Any]]:
        row = self.cur.execute("SELECT * FROM user_cards WHERE user_id = ?", (user_id,)).fetchone()
        return self._row_to_dict(row)

    def update_user_card(self, user_id: str, **fields: Any) -> None:
        allowed = {
            "summary", "interests", "communication_style", "traits", "relationship",
            "relationship_trend", "opinion", "topics", "activity_level", "behaviors",
            "notes", "affinity", "messages_seen", "last_seen"
        }
        updates = {k: v for k, v in fields.items() if k in allowed}
        if not updates: return
        sets = ", ".join([f"{k} = ?" for k in updates.keys()])
        values = list(updates.values())
        values.append(user_id)
        self.cur.execute(f"UPDATE user_cards SET {sets}, updated_at = CURRENT_TIMESTAMP WHERE user_id = ?", values)
        self.db.commit()

    def add_message(self, channel_id: str, guild_id: str, role: str, speaker_id: str, speaker_name: str, content: str, attachments: str = "") -> None:
        text = strip_output_labels((content or "").strip())
        self.cur.execute(
            "INSERT INTO history (channel_id, guild_id, role, speaker_id, speaker_name, content, attachments) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (channel_id, guild_id, role, speaker_id or "", speaker_name or "", text or "", attachments or ""),
        )
        self.cur.execute(
            "INSERT INTO channel_meta (channel_id, message_count, updated_at) VALUES (?, 1, CURRENT_TIMESTAMP) "
            "ON CONFLICT(channel_id) DO UPDATE SET message_count = COALESCE(message_count, 0) + 1, updated_at = CURRENT_TIMESTAMP",
            (channel_id,)
        )
        self.db.commit()

    def get_recent_history_rows(self, channel_id: str, limit: int = 8):
        rows = self.cur.execute(
            "SELECT * FROM history WHERE channel_id = ? ORDER BY id DESC LIMIT ?",
            (channel_id, limit)
        ).fetchall()[::-1]
        return [self._row_to_dict(r) for r in rows]

    def get_recent_history(self, channel_id: str, limit: int = 8):
        rows = self.get_recent_history_rows(channel_id, limit)
        return [{"role": r["role"], "content": f"{r['speaker_name']}: {r['content']}" if r["role"] == "user" else r["content"]} for r in rows]

    def get_channel_meta(self, channel_id: str) -> Dict[str, Any]:
        row = self.cur.execute("SELECT * FROM channel_meta WHERE channel_id = ?", (channel_id,)).fetchone()
        if not row:
            self.cur.execute("INSERT INTO channel_meta (channel_id) VALUES (?) ON CONFLICT DO NOTHING", (channel_id,))
            self.db.commit()
            row = self.cur.execute("SELECT * FROM channel_meta WHERE channel_id = ?", (channel_id,)).fetchone()
        return self._row_to_dict(row)

    def update_channel_meta(self, channel_id: str, **fields: Any) -> None:
        allowed = {
            "summary", "summary_timestamp", "message_count", "last_summary_count",
            "mood", "energy", "sass", "last_target_channel_id", "last_target_user_id",
            "last_action_type", "last_reaction", "last_bot_post_count", "last_read_limit",
            "last_read_anchor_message_id", "last_read_first_message_id", "last_read_last_message_id",
            "last_read_summary", "last_autonomy_count", "last_autonomy_at",
            "last_interjection_at", "last_emoji_at", "last_interjection_type", "updated_at"
        }
        updates = {k: v for k, v in fields.items() if k in allowed}
        if not updates: return
        sets = ", ".join([f"{k} = ?" for k in updates.keys()])
        values = list(updates.values())
        values.append(channel_id)
        self.cur.execute(f"UPDATE channel_meta SET {sets}, updated_at = CURRENT_TIMESTAMP WHERE channel_id = ?", values)
        self.db.commit()

    def record_read_state(self, channel_id: str, **kwargs) -> None:
        if not kwargs.get("first_message_id") and not kwargs.get("last_message_id"):
            meta = self.get_channel_meta(channel_id)
            kwargs["first_message_id"] = meta.get("last_read_first_message_id") or ""
            kwargs["last_message_id"] = meta.get("last_read_last_message_id") or ""

        updates = {
            "last_action_type": "read_channel",
            "last_target_channel_id": kwargs.get("target_channel_id", ""),
            "last_read_limit": int(kwargs.get("limit", 0)),
            "last_read_anchor_message_id": kwargs.get("anchor_message_id", ""),
            "last_read_first_message_id": kwargs.get("first_message_id", ""),
            "last_read_last_message_id": kwargs.get("last_message_id", ""),
        }
        self.update_channel_meta(channel_id, **updates)

    def record_autonomy_state(self, channel_id: str, **kwargs) -> None:
        import datetime
        now = datetime.datetime.now(datetime.timezone.utc).isoformat()
        updates = {
            "last_autonomy_at": now,
            "last_autonomy_count": kwargs.get("count", 0),
            "last_interjection_type": kwargs.get("interjection_type", "")
        }
        itype = kwargs.get("interjection_type")
        if itype in {"reply", "short_interject", "contextual_reply"}:
            updates["last_interjection_at"] = now
        elif itype == "react":
            updates["last_emoji_at"] = now

        self.update_channel_meta(channel_id, **updates)

    def upsert_fact(self, subject_id: str, subject_name: str, key: str, value: str, confidence: float = 0.7, source: str = "chat") -> None:
        self.cur.execute(
            "INSERT INTO facts (subject_id, subject_name, key, value, confidence, source) VALUES (?, ?, ?, ?, ?, ?)",
            (subject_id, subject_name, key, value, confidence, source)
        )
        self.db.commit()

    def append_profile_note(self, user_id: str, note: str) -> None:
        p = self.get_profile(user_id)
        if not p: return
        existing = (p.notes or "").strip()
        if note not in existing:
            new_notes = f"{existing}; {note}".strip("; ").strip()
            self.upsert_profile_fields(user_id, notes=new_notes)

    def build_profile_card(self, subject_id: str = "", subject_name: str = "", max_facts: int = 4) -> str:
        card = self.get_user_card(subject_id) if subject_id else None
        if not card: return ""
        lines = [
            f"Имя: {card.get('display_name') or card.get('username')}",
            f"Суть: {card.get('summary')}",
            f"Интересы: {card.get('interests')}",
            f"Стиль: {card.get('communication_style')}",
            f"Отношение: {card.get('relationship')} ({card.get('affinity')})",
            f"Мнение Nika: {card.get('opinion')}",
            f"Темы: {card.get('topics')}"
        ]
        return "\n".join(filter(lambda x: x.split(": ")[1], lines))

    def build_known_names(self) -> List[str]:
        rows = self.cur.execute("SELECT display_name FROM user_cards").fetchall()
        return [r["display_name"] for r in rows if r["display_name"]]
