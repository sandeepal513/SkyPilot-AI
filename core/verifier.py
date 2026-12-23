"""Outcome checks. Phase 1 verifies window focus and action success only.

Checking document content (for example, that Notepad holds the exact text)
needs UI Automation reads and is planned for a later phase.
"""


def window_matches(expected_title: str, actual_title: str) -> bool:
    if (expected_title or "").casefold() == "antigravity ide":
        return (actual_title or "").casefold().split(" - ")[-1] in ("antigravity", "antigravity ide")
    return bool(expected_title) and expected_title.lower() in (actual_title or "").lower()


def completion_is_verified(history: list[dict]) -> bool:
    """Completion requires at least one successful action and a successful last action."""
    if not history:
        return False
    return bool(history[-1].get("ok")) and any(h.get("ok") for h in history)
