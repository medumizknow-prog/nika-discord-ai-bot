import sqlite3
import os

def main():
    db_file = "nika_v9.db" # Default from config.py
    if not os.path.exists(db_file):
        # Create empty db to test migrations
        open(db_file, 'w').close()

    from src.memory import MemoryStore
    store = MemoryStore(db_file)

    cur = store.cur

    # Check tables
    expected_tables = ["history", "user_cards", "facts", "prefs", "episodes", "feedback", "channel_meta", "profiles"]
    cur.execute("SELECT name FROM sqlite_master WHERE type='table'")
    tables = [r["name"] for r in cur.fetchall()]
    print(f"Tables: {tables}")

    for t in expected_tables:
        if t not in tables:
            print(f"MISSING TABLE: {t}")
            exit(1)

    # Check columns in user_cards
    cur.execute("PRAGMA table_info(user_cards)")
    cols = [r["name"] for r in cur.fetchall()]
    expected_cols = ["interests", "communication_style", "relationship_trend", "activity_level", "behaviors", "summary", "traits", "relationship", "opinion", "topics", "notes", "affinity"]
    for c in expected_cols:
        if c not in cols:
            print(f"MISSING COLUMN in user_cards: {c}")
            exit(1)

    # Check columns in channel_meta
    cur.execute("PRAGMA table_info(channel_meta)")
    cols = [r["name"] for r in cur.fetchall()]
    expected_meta_cols = ["last_read_anchor_message_id", "last_interjection_at", "last_emoji_at", "summary_timestamp"]
    for c in expected_meta_cols:
        if c not in cols:
            print(f"MISSING COLUMN in channel_meta: {c}")
            exit(1)

    print("Schema verification PASSED.")

if __name__ == "__main__":
    main()
