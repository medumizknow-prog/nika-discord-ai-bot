import asyncio
import time
import datetime
from unittest.mock import MagicMock
from src.planner import AgentPlanner

def test_autonomy_triggers():
    store = MagicMock()
    planner = AgentPlanner(MagicMock(autonomy_enabled=True), store, MagicMock(), MagicMock())

    now = time.time()
    now_iso = datetime.datetime.now(datetime.timezone.utc).isoformat()

    # Mock channel meta with expired cooldowns
    store.get_channel_meta.return_value = {
        "last_autonomy_at": (datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(minutes=5)).isoformat(),
        "last_interjection_at": (datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(minutes=30)).isoformat(),
        "last_emoji_at": (datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(minutes=10)).isoformat()
    }

    # Mock history: 6 messages from 2 users within last minute
    recent_rows = [
        {"speaker_id": "u1", "role": "user", "content": "hi", "created_at": now_iso},
        {"speaker_id": "u2", "role": "user", "content": "hello", "created_at": now_iso},
        {"speaker_id": "u1", "role": "user", "content": "how are you", "created_at": now_iso},
        {"speaker_id": "u2", "role": "user", "content": "fine", "created_at": now_iso},
        {"speaker_id": "u1", "role": "user", "content": "cool", "created_at": now_iso},
        {"speaker_id": "u2", "role": "user", "content": "yeah", "created_at": now_iso},
    ]
    store.get_recent_history_rows.return_value = recent_rows

    message = MagicMock()
    message.channel.id = "123"
    message.author.bot = False

    res = planner.maybe_autonomy_prompt(message)
    print(f"Autonomy prompt generated: {res is not None}")
    assert res is not None

def test_autonomy_cooldowns():
    store = MagicMock()
    planner = AgentPlanner(MagicMock(autonomy_enabled=True), store, MagicMock(), MagicMock())

    # Mock channel meta with ACTIVE global cooldown (1 min ago)
    store.get_channel_meta.return_value = {
        "last_autonomy_at": (datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(minutes=1)).isoformat()
    }

    message = MagicMock()
    message.channel.id = "123"
    message.author.bot = False

    res = planner.maybe_autonomy_prompt(message)
    print(f"Autonomy prompt blocked by global cooldown: {res is None}")
    assert res is None

if __name__ == "__main__":
    test_autonomy_triggers()
    test_autonomy_cooldowns()
    print("Autonomy logic verified.")
