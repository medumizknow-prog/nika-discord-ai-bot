import sys
import os

# Add src to sys.path
sys.path.append(os.getcwd())

from src.memory import MemoryStore

def verify_schema():
    db_file = "test_nika.db"
    if os.path.exists(db_file):
        os.remove(db_file)

    store = MemoryStore(db_file)

    tables = store.cur.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
    table_names = [t["name"] for t in tables]

    expected_tables = ["user_cards", "channel_meta", "history", "profiles", "facts", "schema_version"]
    for table in expected_tables:
        if table not in table_names:
            print(f"FAILED: Table {table} not found")
            return False

    # Check specific columns in user_cards
    cols = [r["name"] for r in store.cur.execute("PRAGMA table_info(user_cards)").fetchall()]
    expected_cols = ["interests", "communication_style", "traits", "relationship", "relationship_trend", "opinion", "topics", "activity_level", "behaviors"]
    for col in expected_cols:
        if col not in cols:
            print(f"FAILED: Column {col} not found in user_cards")
            return False

    # Check specific columns in channel_meta
    cols = [r["name"] for r in store.cur.execute("PRAGMA table_info(channel_meta)").fetchall()]
    expected_cols = ["last_read_anchor_message_id", "last_autonomy_at", "last_interjection_at", "last_emoji_at", "last_read_summary"]
    for col in expected_cols:
        if col not in cols:
            print(f"FAILED: Column {col} not found in channel_meta")
            return False

    print("SUCCESS: Database schema verified.")
    return True

if __name__ == "__main__":
    if verify_schema():
        sys.exit(0)
    else:
        sys.exit(1)
