import sqlite3
import os
import sys

def verify():
    db_path = "test_nika.db"
    if os.path.exists(db_path):
        os.remove(db_path)

    # Run the MemoryStore initialization via -m to handle relative imports
    cmd = 'python3 -c "from src.memory import MemoryStore; MemoryStore(\'test_nika.db\')"'
    if os.system(cmd) != 0:
        print("FAILED to initialize MemoryStore")
        return False

    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    cur = conn.cursor()

    # Check profiles table
    cur.execute("PRAGMA table_info(profiles)")
    cols = {r["name"] for r in cur.fetchall()}
    required_profiles = {"user_id", "username", "display_name", "preferred_name", "relationship", "traits", "notes", "affinity", "last_seen"}
    missing_profiles = required_profiles - cols
    if missing_profiles:
        print(f"FAILED: Profiles table missing columns: {missing_profiles}")
        return False
    print("SUCCESS: Profiles table verified.")

    # Check user_cards table
    cur.execute("PRAGMA table_info(user_cards)")
    cols = {r["name"] for r in cur.fetchall()}
    required_user_cards = {"summary", "interests", "communication_style", "traits", "relationship", "relationship_trend", "opinion", "topics", "activity_level", "behaviors"}
    missing_user_cards = required_user_cards - cols
    if missing_user_cards:
        print(f"FAILED: User_cards table missing columns: {missing_user_cards}")
        return False
    print("SUCCESS: User_cards table verified.")

    # Check channel_meta table
    cur.execute("PRAGMA table_info(channel_meta)")
    cols = {r["name"] for r in cur.fetchall()}
    required_channel_meta = {"last_read_anchor_message_id", "last_interjection_at", "last_emoji_at", "last_autonomy_at"}
    missing_channel_meta = required_channel_meta - cols
    if missing_channel_meta:
        print(f"FAILED: Channel_meta table missing columns: {missing_channel_meta}")
        return False
    print("SUCCESS: Channel_meta table verified.")

    conn.close()
    if os.path.exists(db_path):
        os.remove(db_path)
    return True

if __name__ == "__main__":
    if verify():
        print("Schema verification PASSED")
        sys.exit(0)
    else:
        print("Schema verification FAILED")
        sys.exit(1)
