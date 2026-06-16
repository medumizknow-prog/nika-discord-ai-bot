import sqlite3
import os

def verify():
    db_path = "nika.db"
    if not os.path.exists(db_path):
        print("DB not found, creating dummy...")

    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    cur = conn.cursor()

    # Run setup to trigger migrations
    from src.memory import MemoryStore
    store = MemoryStore(db_path)

    tables = ["history", "profiles", "user_cards", "facts", "prefs", "episodes", "feedback", "channel_meta"]
    for table in tables:
        cur.execute(f"PRAGMA table_info({table})")
        cols = [r["name"] for r in cur.fetchall()]
        print(f"Table {table} columns: {cols}")

    print("Verification complete.")
    conn.close()

if __name__ == "__main__":
    verify()
