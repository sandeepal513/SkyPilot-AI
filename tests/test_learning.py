from memory.learning import Learner, TIMING_BOUNDS


def open_ev(app, query, method="search", ok=True, search_failed=False, timeout=False):
    return {"event": "open", "app": app, "query": query, "method": method, "ok": ok,
            "search_failed": search_failed, "timeout": timeout, "seconds": 1.0}


def make(tmp_path):
    return Learner(tmp_path / "lessons.json", tmp_path / "what_i_learned.md")


def test_learns_typo_alias_after_success(tmp_path):
    learner = make(tmp_path)
    learner.learn("opne notpad", [open_ev("Notepad", "Notepad")], "completed")
    assert learner.alias_map().get("notpad") == "Notepad"
    assert "notpad" in (tmp_path / "what_i_learned.md").read_text(encoding="utf-8")


def test_no_alias_learned_from_failed_task(tmp_path):
    learner = make(tmp_path)
    learner.learn("open notpad", [open_ev("Notepad", "notpad", ok=False, timeout=True)], "failed")
    assert learner.alias_map() == {}


def test_repeated_search_failures_switch_to_shortcut(tmp_path):
    learner = make(tmp_path)
    for _ in range(2):
        learner.learn("open lp", [open_ev("LDPlayer", "LDPlayer", method="shortcut",
                                          search_failed=True)], "completed")
    assert learner.prefers_direct("LDPlayer")
    assert any("LDPlayer" in n for n in learner.prompt_notes())


def test_focus_timeouts_raise_wait_but_stay_within_bounds(tmp_path):
    learner = make(tmp_path)
    for _ in range(20):
        learner.learn("open notepad", [open_ev("Notepad", "Notepad", ok=False, timeout=True)], "failed")
    lo, hi = TIMING_BOUNDS["focus_wait"]
    assert learner.timing["focus_wait"] == hi


def test_teach_alias_persists_across_restarts(tmp_path):
    make(tmp_path).teach_alias("ldplayer", "LDPlayer 9")
    assert make(tmp_path).alias_map() == {"ldplayer": "LDPlayer 9"}


def test_notes_file_has_expected_sections(tmp_path):
    learner = make(tmp_path)
    learner.learn("open notepad", [open_ev("Notepad", "Notepad")], "completed")
    text = (tmp_path / "what_i_learned.md").read_text(encoding="utf-8")
    for heading in ("## Current settings", "## Name aliases", "## App notes", "## Lesson log"):
        assert heading in text
