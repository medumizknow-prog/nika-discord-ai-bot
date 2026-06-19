
import sqlite3
import os

def verify():
    db_path = "nika.db"
    if not os.path.exists(db_path):
        # Create a dummy one for test if not exists
        conn = sqlite3.connect(db_path)
        conn.close()

    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    cur = conn.cursor()

    # Check user_cards table
    try:
        cur.execute("PRAGMA table_info(user_cards)")
        columns = {row["name"] for row in cur.fetchall()}
        required = {
            "interests", "communication_style", "traits", "relationship",
            "relationship_trend", "opinion", "topics", "activity_level",
            "behaviors", "notes", "affinity"
        }
        missing = required - columns
        if missing:
            print(f"Missing columns in user_cards: {missing}")
        else:
            print("user_cards table has all required social memory columns.")

    except Exception as e:
        print(f"Error checking user_cards: {e}")

    # Check channel_meta table
    try:
        cur.execute("PRAGMA table_info(channel_meta)")
        columns = {row["name"] for row in cur.fetchall()}
        required = {
            "last_action_type", "last_target_channel_id", "last_read_limit",
            "last_read_anchor_message_id", "summary_timestamp"
        }
        missing = required - columns
        if missing:
            print(f"Missing columns in channel_meta: {missing}")
        else:
            print("channel_meta table has all required pagination and summary columns.")
    except Exception as e:
        print(f"Error checking channel_meta: {e}")

    conn.close()

if __name__ == "__main__":
    verify()
