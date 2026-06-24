import os
import sqlite3
import sys

# Add src to path
sys.path.append(os.path.join(os.getcwd(), 'src'))

# Mock the relative imports by adding src/.. to path or just mocking
import text_utils
sys.modules['.text_utils'] = text_utils

def verify_db():
    print("Checking database schema...")
    db_file = "test_nika.db"
    if os.path.exists(db_file):
        os.remove(db_file)

    import memory
    store = memory.MemoryStore(db_file)

    conn = sqlite3.connect(db_file)
    conn.row_factory = sqlite3.Row
    cur = conn.cursor()

    # Check user_cards
    cur.execute("PRAGMA table_info(user_cards)")
    columns = {row['name'] for row in cur.fetchall()}
    required_user_cards = {
        'interests', 'communication_style', 'relationship_trend',
        'activity_level', 'behaviors', 'recurring_topics'
    }
    missing = required_user_cards - columns
    if missing:
        print(f"FAILED: Missing user_cards columns: {missing}")
    else:
        print("PASSED: user_cards columns are correct.")

    # Check channel_meta
    cur.execute("PRAGMA table_info(channel_meta)")
    columns = {row['name'] for row in cur.fetchall()}
    required_meta = {
        'last_read_anchor_message_id', 'last_interjection_at', 'last_emoji_at',
        'last_read_limit', 'last_read_summary'
    }
    missing = required_meta - columns
    if missing:
        print(f"FAILED: Missing channel_meta columns: {missing}")
    else:
        print("PASSED: channel_meta columns are correct.")

    conn.close()
    if os.path.exists(db_file):
        os.remove(db_file)

def verify_utils():
    print("\nChecking text utilities...")
    from text_utils import normalize_compare_text, is_too_similar

    # Test similarity
    if is_too_similar("Привет как дела", "привет как дела"):
        print("PASSED: is_too_similar basic check.")
    else:
        print("FAILED: is_too_similar basic check.")

if __name__ == "__main__":
    try:
        verify_db()
        verify_utils()
        print("\nVerification complete.")
    except Exception as e:
        print(f"\nERROR during verification: {e}")
        import traceback
        traceback.print_exc()
