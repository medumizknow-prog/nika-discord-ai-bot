import os
import sys

# Add src to sys.path
sys.path.append(os.path.abspath("src"))

def test_text_utils():
    from src.text_utils import normalize_compare_text, is_degenerate, is_too_similar

    # Test normalization
    assert normalize_compare_text("Привет, Мир!") == "привет мир"
    assert normalize_compare_text("Текст с ё") == "текст с е"

    # Test degenerate
    assert is_degenerate("мм") is True
    assert is_degenerate("ок") is True
    assert is_degenerate("нормальный ответ") is False

    # Test similarity
    assert is_too_similar("привет как дела", "привет как дела?") is True
    assert is_too_similar("совершенно другой текст", "привет") is False
    print("SUCCESS: text_utils verified.")

def test_watcher_heuristic():
    # We can't easily test the full async watcher without discord mocks,
    # but we can check the logic if we extract it or mock the store.
    pass

if __name__ == "__main__":
    try:
        test_text_utils()
        print("Final verification PASSED")
    except Exception as e:
        print(f"Final verification FAILED: {e}")
        sys.exit(1)
