import sys
import os
import sqlite3

# Mock settings/store/planner etc for basic logic test
sys.path.append(os.path.join(os.getcwd(), 'src'))

# Mock the relative imports by making sure the 'src' folder is treated as a package
# but since I'm importing from inside src, I need to handle it.
# Actually, I can just add root to sys.path and import src.text_utils

sys.path.append(os.getcwd())

try:
    from src.text_utils import normalize_compare_text, is_too_similar
    from src.memory import MemoryStore
    print("Imports successful")
except ImportError as e:
    print(f"Import failed: {e}")
    sys.exit(1)

def test_normalization():
    print("Testing normalization...")
    # ё -> е conversion and lowercase and strip non-alphanumeric
    res = normalize_compare_text("Привет, Ёлка!")
    print(f"Result: '{res}'")
    assert res == "привет елка"
    assert normalize_compare_text("  Много   пробелов  ") == "много пробелов"
    print("Normalization: OK")

def test_similarity():
    print("Testing similarity...")
    assert is_too_similar("Привет как дела", "привет как дела") == True
    assert is_too_similar("Привет как дела", "Привет, как дела?") == True
    # Test Jaccard-ish
    assert is_too_similar("Это очень важное сообщение для всех", "Очень важное сообщение для всех это") == True
    print("Similarity: OK")

def test_db_schema():
    print("Testing DB schema...")
    db_path = "test_nika.db"
    if os.path.exists(db_path):
        os.remove(db_path)

    store = MemoryStore(db_path)
    conn = sqlite3.connect(db_path)
    cur = conn.cursor()

    # Check user_cards columns
    cur.execute("PRAGMA table_info(user_cards)")
    columns = [row[1] for row in cur.fetchall()]
    required_user_cards = ["interests", "communication_style", "traits", "relationship", "relationship_trend", "activity_level", "behaviors", "affinity"]
    for col in required_user_cards:
        if col not in columns:
            print(f"Missing column in user_cards: {col}")
            sys.exit(1)

    # Check channel_meta columns
    cur.execute("PRAGMA table_info(channel_meta)")
    columns = [row[1] for row in cur.fetchall()]
    required_meta = ["last_read_anchor_message_id", "last_interjection_at", "last_emoji_at", "summary_timestamp"]
    for col in required_meta:
        if col not in columns:
            print(f"Missing column in channel_meta: {col}")
            sys.exit(1)

    print("DB Schema: OK")
    os.remove(db_path)

if __name__ == "__main__":
    test_normalization()
    test_similarity()
    test_db_schema()
    print("ALL TESTS PASSED")
