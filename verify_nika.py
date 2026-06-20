import sqlite3
import os
import sys

# Setup environment to allow imports from src
sys.path.insert(0, os.path.join(os.getcwd(), "src"))

def verify_db():
    print("Verifying database schema...")
    db_path = "nika_social_test.db"
    if os.path.exists(db_path):
        os.remove(db_path)

    import memory
    # Mocking the relative imports in memory.py if necessary, but here we just want to test _setup_schema
    store = memory.MemoryStore(db_path)

    cur = store.db.cursor()
    cur.row_factory = sqlite3.Row

    # Check tables
    tables = [r[0] for r in cur.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()]
    print(f"Tables: {tables}")

    required_tables = {"profiles", "user_cards", "channel_meta", "history"}
    for t in required_tables:
        if t not in tables:
            print(f"ERROR: Table {t} missing!")
            return False

    # Check channel_meta columns
    cols = {r["name"] for r in cur.execute("PRAGMA table_info(channel_meta)").fetchall()}
    required_cols = {
        "last_read_anchor_message_id", "last_interjection_at", "last_emoji_at",
        "last_read_summary", "last_read_limit", "last_autonomy_at"
    }
    for c in required_cols:
        if c not in cols:
            print(f"ERROR: Column {c} missing in channel_meta!")
            return False

    # Check user_cards columns
    cols = {r["name"] for r in cur.execute("PRAGMA table_info(user_cards)").fetchall()}
    required_cols = {"interests", "communication_style", "relationship_trend", "activity_level", "behaviors"}
    for c in required_cols:
        if c not in cols:
            print(f"ERROR: Column {c} missing in user_cards!")
            return False

    print("Database verification PASSED.")
    return True

def verify_logic():
    print("Verifying utility logic...")
    import text_utils

    # Normalize
    n1 = text_utils.normalize_compare_text("Привет, как дела? Ёлка!")
    expected = "привет как дела елка"
    if n1 != expected:
        print(f"ERROR: Normalization failed: '{n1}' != '{expected}'")
        return False

    # Similarity
    if not text_utils.is_too_similar("Привет как дела", "привет как дела?"):
        print("ERROR: Similarity check failed (identical)")
        return False

    if not text_utils.is_too_similar("Мама мыла раму", "Мама мыла раму очень чисто", threshold=0.6):
        print("ERROR: Similarity check failed (subset)")
        return False

    print("Logic verification PASSED.")
    return True

if __name__ == "__main__":
    # Workaround for relative imports in src
    import text_utils
    import sys
    import types

    # Create a dummy package for src
    pkg = types.ModuleType("src")
    pkg.__path__ = [os.path.join(os.getcwd(), "src")]
    sys.modules["src"] = pkg

    import memory
    sys.modules["src.memory"] = memory
    import text_utils
    sys.modules["src.text_utils"] = text_utils

    if verify_db() and verify_logic():
        print("ALL VERIFICATIONS PASSED.")
        sys.exit(0)
    else:
        print("VERIFICATION FAILED.")
        sys.exit(1)
