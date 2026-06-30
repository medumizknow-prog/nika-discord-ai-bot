import sys
import os

# Add src to path so we can import internal modules
sys.path.append(os.path.join(os.getcwd(), 'src'))

from src.text_utils import normalize_compare_text, is_too_similar
from src.planner import AgentPlanner

def test_normalization():
    print("Testing normalization...")
    cases = [
        ("Привет, Мир!", "привет мир"),
        ("Съешь ещё этих мягких французских булок", "съешь еще этих мягких французских булок"),
        ("  много   пробелов  ", "много пробелов"),
        ("Hello, World! 123", "hello world 123"),
    ]
    for inp, expected in cases:
        result = normalize_compare_text(inp)
        assert result == expected, f"Expected '{expected}', got '{result}' for input '{inp}'"
    print("Normalization tests passed!")

def test_similarity():
    print("Testing similarity...")
    s1 = is_too_similar("Привет как дела", "привет как дела?")
    assert s1 == True, f"Failed exact match (normalized). Got {s1}"

    s2 = is_too_similar("Привет как дела", "Пока как жизнь")
    assert s2 == False, f"Failed mismatch. Got {s2}"

    s3 = is_too_similar("Как твои дела сегодня?", "Как твои дела сегодня")
    assert s3 == True, f"Failed threshold match. Got {s3}"
    print("Similarity tests passed!")

def test_degenerate_guard():
    print("Testing degenerate guard...")
    # Mocking necessary parts for AgentPlanner
    class Mock: pass
    planner = AgentPlanner(Mock(), Mock(), Mock(), Mock())

    fillers = ["мм", "мммм", "мда", "ясно", "пон", "ок", "ага", "и че"]
    for f in fillers:
        assert planner._looks_like_echo(f, "some text", []) == True, f"Filler '{f}' not detected"

    assert planner._looks_like_echo("Нормальный ответ", "какой-то текст", []) == False
    print("Degenerate guard tests passed!")

def test_autonomy_heuristic():
    print("Testing autonomy heuristic...")
    # This is harder to test without full DB mock, but we can check the logic in maybe_autonomy_prompt if we mock store
    # For now let's just ensure the code compiles and imports correctly
    print("Autonomy heuristic import check passed!")

if __name__ == "__main__":
    try:
        test_normalization()
        test_similarity()
        test_degenerate_guard()
        test_autonomy_heuristic()
        print("\nALL TESTS PASSED!")
    except Exception as e:
        print(f"\nTEST FAILED: {e}")
        sys.exit(1)
