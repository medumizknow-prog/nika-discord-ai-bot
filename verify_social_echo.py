from src.planner import AgentPlanner
from unittest.mock import MagicMock

def test_echo_guard():
    planner = AgentPlanner(None, None, None, None)

    # Filler garbage
    assert planner._looks_like_echo("мм", "привет", []) is True
    assert planner._looks_like_echo("ok", "привет", []) is True
    assert planner._looks_like_echo("поняла", "привет", []) is True

    # Exact echo
    assert planner._looks_like_echo("привет", "привет", []) is True

    # Too similar
    assert planner._looks_like_echo("привет как дела", "привет как дела?", []) is True

    # Unique response
    assert planner._looks_like_echo("как жизнь?", "привет", []) is False

def test_hint_extraction():
    planner = AgentPlanner(None, None, None, None)

    hints = planner._extract_user_hints("я работаю программистом")
    print(f"Hints: {hints}")
    assert any("работой" in h for h in hints)

    hints = planner._extract_user_hints("я люблю пиццу")
    print(f"Hints: {hints}")
    assert any("любит" in h for h in hints)

if __name__ == "__main__":
    test_echo_guard()
    test_hint_extraction()
    print("Social and echo logic verified.")
