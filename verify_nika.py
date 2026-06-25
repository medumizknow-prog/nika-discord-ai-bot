import sqlite3
import os
import sys

# Add current dir to path to allow importing src as a package
sys.path.append(os.getcwd())

def verify_db():
    print("Verifying DB schema...")
    db_path = "nika_test.db"
    if os.path.exists(db_path):
        os.remove(db_path)

    from src.memory import MemoryStore
    store = MemoryStore(db_path)

    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    cur = conn.cursor()

    tables = ["history", "profiles", "user_cards", "facts", "prefs", "episodes", "feedback", "channel_meta"]
    for table in tables:
        cur.execute(f"PRAGMA table_info({table})")
        columns = [row["name"] for row in cur.fetchall()]
        if not columns:
            print(f"❌ Table {table} missing!")
        else:
            print(f"✅ Table {table} exists. Columns: {', '.join(columns)}")

    # Check specific critical columns
    cur.execute("PRAGMA table_info(user_cards)")
    uc_cols = [row["name"] for row in cur.fetchall()]
    critical_uc = ["interests", "communication_style", "relationship_trend", "affinity"]
    for col in critical_uc:
        if col not in uc_cols:
            print(f"❌ Column {col} missing in user_cards!")

    cur.execute("PRAGMA table_info(channel_meta)")
    cm_cols = [row["name"] for row in cur.fetchall()]
    critical_cm = ["last_read_anchor_message_id", "last_interjection_at", "last_emoji_at", "summary_timestamp"]
    for col in critical_cm:
        if col not in cm_cols:
            print(f"❌ Column {col} missing in channel_meta!")

    os.remove(db_path)

def verify_logic():
    print("\nVerifying logic...")
    from src.text_utils import normalize_compare_text, is_too_similar

    test_text = "Привет, как дела? Ёж."
    norm = normalize_compare_text(test_text)
    print(f"Normalized: '{norm}'")

    if "привет" in norm:
        print("✅ Normalization works.")

    a = "Привет, как дела"
    b = "привет как дела"
    if is_too_similar(a, b):
        print("✅ Similarity works.")

if __name__ == "__main__":
    verify_db()
    verify_logic()
