import sys
import os
import asyncio
from unittest.mock import MagicMock, AsyncMock

# Add src to sys.path
sys.path.append(os.getcwd())

from src.planner import AgentPlanner
from src.text_utils import normalize_compare_text, is_too_similar, is_degenerate

async def verify_logic():
    print("Verifying Text Utils...")
    assert normalize_compare_text("Привет, Мир!") == "привет мир"
    assert normalize_compare_text("Текст с ё") == "текст с е"
    assert is_too_similar("Привет как дела", "привет как дела?") == True
    assert is_degenerate("мм") == True
    assert is_degenerate("поняла") == True
    assert is_degenerate("ок") == True
    print("Text Utils OK.")

    print("Verifying Autonomous Watcher Heuristic...")
    settings = MagicMock()
    store = MagicMock()
    llm = MagicMock()
    parser = MagicMock()

    planner = AgentPlanner(settings, store, llm, parser)

    # Mock recent history for 5 messages from 2 users in last 10 mins
    import time
    now = time.time()
    def mock_ts(offset):
        import datetime
        return (datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(seconds=offset)).isoformat()

    recent_rows = [
        {"speaker_id": "u1", "speaker_name": "User1", "role": "user", "content": "hello", "created_at": mock_ts(10)},
        {"speaker_id": "u2", "speaker_name": "User2", "role": "user", "content": "hi", "created_at": mock_ts(20)},
        {"speaker_id": "u1", "speaker_name": "User1", "role": "user", "content": "how are you", "created_at": mock_ts(30)},
        {"speaker_id": "u2", "speaker_name": "User2", "role": "user", "content": "good", "created_at": mock_ts(40)},
        {"speaker_id": "u1", "speaker_name": "User1", "role": "user", "content": "nice", "created_at": mock_ts(50)},
    ]
    store.get_recent_history_rows.return_value = recent_rows
    store.get_channel_meta.return_value = {"last_autonomy_at": mock_ts(500)}

    # We can't easily test the random roll without mocking random,
    # but we can check the logic flow by mocking random.random to return 0.1
    import random
    original_random = random.random
    random.random = lambda: 0.1

    message = MagicMock()
    message.author.bot = False
    message.channel.id = 123

    llm.chat_json = AsyncMock(return_value={"action": "ignore"})

    res = await planner.run_autonomy(message)
    assert res == {"action": "ignore"}

    random.random = original_random
    print("Autonomous Watcher Heuristic Logic OK.")

    print("SUCCESS: Logic verified.")

if __name__ == "__main__":
    asyncio.run(verify_logic())
