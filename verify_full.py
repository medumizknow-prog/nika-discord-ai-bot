import sqlite3
import os

def test_tables_exist():
    db_path = "test_memory.db"
    if os.path.exists(db_path):
        os.remove(db_path)

    from src.memory import MemoryStore
    store = MemoryStore(db_path)

    cur = store.db.cursor()
    tables = cur.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
    table_names = [t[0] for t in tables]

    required_tables = [
        "profiles", "user_cards", "history", "facts", "prefs", "episodes", "feedback", "channel_meta"
    ]

    for table in required_tables:
        assert table in table_names, f"Table {table} missing"
        print(f"Table {table} OK")

    # Check columns in user_cards
    columns = cur.execute("PRAGMA table_info(user_cards)").fetchall()
    col_names = [c[1] for c in columns]
    required_user_card_cols = [
        "interests", "communication_style", "topics", "relationship_trend", "opinion", "activity_level", "behaviors", "affinity"
    ]
    for col in required_user_card_cols:
        assert col in col_names, f"Column {col} missing in user_cards"
        print(f"Column user_cards.{col} OK")

    # Check columns in channel_meta
    columns = cur.execute("PRAGMA table_info(channel_meta)").fetchall()
    col_names = [c[1] for c in columns]
    required_meta_cols = [
        "last_autonomy_at", "last_interjection_at", "last_emoji_at", "last_read_anchor_message_id"
    ]
    for col in required_meta_cols:
        assert col in col_names, f"Column {col} missing in channel_meta"
        print(f"Column channel_meta.{col} OK")

    os.remove(db_path)
    print("All schema tests PASSED")

if __name__ == "__main__":
    test_tables_exist()
