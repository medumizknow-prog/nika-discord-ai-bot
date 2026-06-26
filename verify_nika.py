import sqlite3
import os
import sys

# Ensure src is in path
sys.path.append(os.getcwd())

from src.memory import MemoryStore
from src.text_utils import normalize_compare_text, is_too_similar

def test_schema():
    print("Testing schema...")
    db_name = "test_nika.db"
    if os.path.exists(db_name):
        os.remove(db_name)

    store = MemoryStore(db_name)

    # Check tables
    tables = store.cur.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
    table_names = [t['name'] for t in tables]
    expected = ['profiles', 'history', 'user_cards', 'facts', 'prefs', 'episodes', 'feedback', 'channel_meta']
    for e in expected:
        if e not in table_names:
            raise Exception(f"Table {e} missing!")

    # Check profiles schema (legacy compat)
    cols = store.cur.execute("PRAGMA table_info(profiles)").fetchall()
    col_names = [c['name'] for c in cols]
    if 'affinity' not in col_names:
        raise Exception("affinity missing in profiles")

    print("Schema OK.")
    os.remove(db_name)

def test_normalization():
    print("Testing normalization...")
    t1 = "Привет, ёжик!"
    t2 = "привет ежик"
    if normalize_compare_text(t1) != normalize_compare_text(t2):
        raise Exception(f"Normalization failed: {normalize_compare_text(t1)} != {normalize_compare_text(t2)}")

    t3 = "Hello World!"
    t4 = "hello world"
    if normalize_compare_text(t3) != normalize_compare_text(t4):
        raise Exception("Normalization failed for Latin")

    print("Normalization OK.")

def test_similarity():
    print("Testing similarity...")
    if not is_too_similar("Как дела?", "как дела"):
        raise Exception("Similarity failed")
    if is_too_similar("Совершенно другой текст", "как дела"):
        raise Exception("Similarity false positive")
    print("Similarity OK.")

if __name__ == "__main__":
    try:
        test_schema()
        test_normalization()
        test_similarity()
        print("ALL TESTS PASSED")
    except Exception as e:
        print(f"TEST FAILED: {e}")
        sys.exit(1)
