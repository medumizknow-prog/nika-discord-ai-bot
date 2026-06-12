import sqlite3
import os
import sys

def check_schema():
    db_file = "nika_v9.db"
    if not os.path.exists(db_file):
        print("DB file not found")
        return False

    conn = sqlite3.connect(db_file)
    conn.row_factory = sqlite3.Row
    cur = conn.cursor()

    tables_needed = ["profiles", "user_cards", "history", "channel_meta", "facts", "prefs", "episodes", "feedback"]
    cur.execute("SELECT name FROM sqlite_master WHERE type='table'")
    tables = [r["name"] for r in cur.fetchall()]

    for t in tables_needed:
        if t not in tables:
            print(f"Missing table: {t}")
            return False

    print("All tables present.")
    return True

def main():
    if not check_schema():
        sys.exit(1)
    print("Full verification PASSED.")

if __name__ == "__main__":
    main()
