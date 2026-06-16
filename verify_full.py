import sqlite3
import os

def verify():
    db_path = "nika.db"
    conn = sqlite3.connect(db_path)
    cur = conn.cursor()

    tables = ["profiles", "user_cards", "history", "channel_meta", "facts", "prefs", "episodes", "feedback"]
    for table in tables:
        cur.execute(f"SELECT name FROM sqlite_master WHERE type='table' AND name='{table}'")
        if not cur.fetchone():
            print(f"MISSING TABLE: {table}")
        else:
            print(f"Table {table} exists.")

    print("Full verification complete.")
    conn.close()

if __name__ == "__main__":
    verify()
