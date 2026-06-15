import sqlite3
import os

def check_db(db_file):
    if not os.path.exists(db_file):
        print(f"DB file {db_file} does not exist.")
        return

    conn = sqlite3.connect(db_file)
    conn.row_factory = sqlite3.Row
    cur = conn.cursor()

    tables = ["profiles", "user_cards", "history", "channel_meta", "facts", "prefs", "episodes", "feedback"]
    for table in tables:
        try:
            cur.execute(f"SELECT * FROM {table} LIMIT 1")
            print(f"Table {table}: OK")

            # Check specific columns for channel_meta
            if table == "channel_meta":
                cols = [r["name"] for r in cur.execute(f"PRAGMA table_info({table})").fetchall()]
                required = ["last_read_anchor_message_id", "last_read_summary", "last_autonomy_at", "last_interjection_at", "last_emoji_at"]
                for col in required:
                    if col in cols:
                        print(f"  Column {table}.{col}: OK")
                    else:
                        print(f"  Column {table}.{col}: MISSING")

            # Check specific columns for user_cards
            if table == "user_cards":
                cols = [r["name"] for r in cur.execute(f"PRAGMA table_info({table})").fetchall()]
                required = ["interests", "communication_style", "relationship_trend", "activity_level", "behaviors", "summary", "traits", "relationship", "opinion", "topics"]
                for col in required:
                    if col in cols:
                        print(f"  Column {table}.{col}: OK")
                    else:
                        print(f"  Column {table}.{col}: MISSING")

        except sqlite3.OperationalError as e:
            print(f"Table {table}: ERROR - {e}")

    conn.close()

if __name__ == "__main__":
    # Test initialization
    from src.memory import MemoryStore
    db_path = "test_nika.db"
    if os.path.exists(db_path):
        os.remove(db_path)

    store = MemoryStore(db_path)
    check_db(db_path)
    os.remove(db_path)
