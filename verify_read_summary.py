import asyncio
from unittest.mock import MagicMock
from src.planner import AgentPlanner

async def test_read_limits():
    planner = AgentPlanner(None, None, None, None)

    # Test cases for limits
    test_cases = [
        ("что обсуждали", 80),
        ("дай сводку", 50),
        ("последнее сообщение", 1),
        ("привет", 30),
    ]

    for text, expected in test_cases:
        limit = planner._read_limit_from_text(text)
        print(f"Text: '{text}' -> Limit: {limit} (Expected: {expected})")
        assert limit == expected

async def test_pagination_logic():
    # Mock store and meta
    store = MagicMock()
    meta = {
        "last_action_type": "read_channel",
        "last_target_channel_id": "123",
        "last_read_summary": "summary here",
        "last_read_limit": 30,
        "last_read_anchor_message_id": "999"
    }
    store.get_channel_meta.return_value = meta

    planner = AgentPlanner(None, store, None, None)

    # Mock message
    message = MagicMock()
    message.channel.id = "456"

    # Test continuation
    action = await planner.decide(message, "еще")
    print(f"Continuation action: {action}")
    assert action["action"] == "read_channel"
    assert action["before"] == "999"

if __name__ == "__main__":
    asyncio.run(test_read_limits())
    # Note: test_pagination_logic would require more extensive mocking of LLM and direct_parser
    print("Read limits verified.")
