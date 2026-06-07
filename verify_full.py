import sqlite3
import os

def verify():
    db_file = "nika.db"
    if not os.path.exists(db_file):
        # Create a dummy one if it doesn't exist just to check the setup_schema
        pass

    from src.memory import MemoryStore
    store = MemoryStore(db_file)
    cur = store.cur

    tables = ["profiles", "user_cards", "history", "channel_meta", "facts", "prefs", "episodes", "feedback"]
    for t in tables:
        cur.execute(f"SELECT name FROM sqlite_master WHERE type='table' AND name='{t}'")
        if not cur.fetchone():
            print(f"FAILED: Table {t} missing")
            return False
        print(f"OK: Table {t} exists")

    # Check social columns in user_cards
    cur.execute("PRAGMA table_info(user_cards)")
    cols = {r["name"] for r in cur.fetchall()}
    req_social = ["interests", "communication_style", "relationship_trend", "activity_level", "behaviors", "affinity"]
    for c in req_social:
        if c not in cols:
            print(f"FAILED: Column {c} missing in user_cards")
            return False
        print(f"OK: Column {c} exists in user_cards")

    # Check channel_meta
    cur.execute("PRAGMA table_info(channel_meta)")
    cols = {r["name"] for r in cur.fetchall()}
    req_meta = ["last_read_anchor_message_id", "last_read_summary", "last_interjection_at", "last_emoji_at", "last_autonomy_at"]
    for c in req_meta:
        if c not in cols:
            print(f"FAILED: Column {c} missing in channel_meta")
            return False
        print(f"OK: Column {c} exists in channel_meta")

    print("\nALL VERIFICATIONS PASSED")
    return True

if __name__ == "__main__":
    verify()
