
import sqlite3
import os
import sys

# Add src to path to import text_utils
sys.path.append(os.path.join(os.getcwd(), "src"))
from text_utils import normalize_compare_text, is_too_similar

def verify_full():
    db_path = "nika.db"
    if not os.path.exists(db_path):
        print("Database file not found.")
        return

    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    cur = conn.cursor()

    # 1. Database Schema
    print("--- Checking Database Schema ---")

    # user_cards
    cur.execute("PRAGMA table_info(user_cards)")
    columns = {row["name"] for row in cur.fetchall()}
    required_user_cards = {
        "interests", "communication_style", "traits", "relationship",
        "relationship_trend", "opinion", "topics", "activity_level",
        "behaviors", "notes", "affinity"
    }
    missing = required_user_cards - columns
    if missing:
        print(f"FAILED: Missing columns in user_cards: {missing}")
    else:
        print("PASSED: user_cards schema is correct.")

    # channel_meta
    cur.execute("PRAGMA table_info(channel_meta)")
    columns = {row["name"] for row in cur.fetchall()}
    required_channel_meta = {
        "last_action_type", "last_target_channel_id", "last_read_limit",
        "last_read_anchor_message_id", "summary_timestamp", "last_autonomy_at",
        "last_interjection_at", "last_emoji_at"
    }
    missing = required_channel_meta - columns
    if missing:
        print(f"FAILED: Missing columns in channel_meta: {missing}")
    else:
        print("PASSED: channel_meta schema is correct.")

    # 2. Text Normalization
    print("\n--- Checking Text Normalization ---")
    test_cases = [
        ("Привет, Ёлка!", "привет елка"),
        ("  Много   пробелов  ", "много пробелов"),
        ("ОК!!!", "ок"),
    ]
    for inp, expected in test_cases:
        actual = normalize_compare_text(inp)
        if actual == expected:
            print(f"PASSED: '{inp}' -> '{actual}'")
        else:
            print(f"FAILED: '{inp}' expected '{expected}', got '{actual}'")

    # 3. Similarity Detection
    print("\n--- Checking Similarity Detection ---")
    similar_cases = [
        ("привет как дела", "привет как дела?"),
        ("это очень круто", "это круто"),
    ]
    for a, b in similar_cases:
        if is_too_similar(a, b):
            print(f"PASSED: '{a}' and '{b}' are similar.")
        else:
            print(f"FAILED: '{a}' and '{b}' should be similar.")

    conn.close()

if __name__ == "__main__":
    verify_full()
