import sys
import os
sys.path.append(os.getcwd())

from src.planner import AgentPlanner

def verify_methods():
    print("Verifying methods in AgentPlanner...")
    # Mock dependencies
    class Mock: pass
    planner = AgentPlanner(Mock(), Mock(), Mock(), Mock())

    methods = [
        "_read_limit_from_text",
        "maybe_autonomy_prompt",
        "run_autonomy",
        "refresh_user_card",
        "_looks_like_echo",
        "summarize_channel"
    ]

    for m in methods:
        if hasattr(planner, m):
            print(f"Method {m}: FOUND")
        else:
            print(f"Method {m}: MISSING")
            sys.exit(1)

if __name__ == "__main__":
    verify_methods()
    print("Verification successful!")
