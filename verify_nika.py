import sqlite3
import os
import sys

def check_db():
    db_file = "test_nika.db"
    if os.path.exists(db_file):
        os.remove(db_file)

    from src.memory import MemoryStore
    store = MemoryStore(db_file)

    cur = store.db.cursor()
    tables = [t[0] for t in cur.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()]
    required_tables = ["profiles", "user_cards", "history", "channel_meta", "facts", "prefs", "episodes", "feedback"]

    for rt in required_tables:
        if rt not in tables:
            print(f"MISSING TABLE: {rt}")
            return False

    # Check user_cards columns
    cols = [c[1] for c in cur.execute("PRAGMA table_info(user_cards)").fetchall()]
    required_cols = ["summary", "traits", "relationship", "opinion", "topics"]
    for rc in required_cols:
        if rc not in cols:
            print(f"MISSING COL in user_cards: {rc}")
            return False

    print("Database verification passed.")
    return True

def check_logic():
    # Simple import and sanity check
    from src.planner import AgentPlanner
    from src.text_utils import normalize_compare_text

    norm = normalize_compare_text("Привет,   Ника!!!")
    if norm != "привет ника":
        print(f"Normalization failed: {norm}")
        return False

    print("Logic verification passed.")
    return True

if __name__ == "__main__":
    if check_db() and check_logic():
        print("ALL VERIFICATIONS PASSED")
    else:
        print("VERIFICATION FAILED")
        sys.exit(1)
