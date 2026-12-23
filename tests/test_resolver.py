from core.resolver import resolve_app

CATALOG = [
    {"name": "Notepad"}, {"name": "Calculator"}, {"name": "Google Chrome"},
    {"name": "Notepad++"}, {"name": "Command Prompt"}, {"name": "Microsoft Word"},
]


def test_exact_and_case_insensitive():
    assert resolve_app("NOTEPAD", CATALOG, set()).entry["name"] == "Notepad"


def test_typo_resolves_to_clear_winner():
    assert resolve_app("notpad", CATALOG, set()).entry["name"] == "Notepad"


def test_short_form_resolves_when_unique():
    assert resolve_app("calc", CATALOG, set()).entry["name"] == "Calculator"


def test_filler_words_ignored():
    assert resolve_app("the Chrome app", CATALOG, set()).entry["name"] == "Google Chrome"


def test_blocked_apps_are_invisible():
    assert resolve_app("command prompt", CATALOG, {"command prompt"}).entry is None


def test_unknown_app_returns_no_entry():
    assert resolve_app("ldplayer", CATALOG, set()).entry is None


def test_ambiguous_prefix_asks_instead_of_guessing():
    res = resolve_app("notep", CATALOG, set())
    assert res.entry is None and "Notepad" in res.suggestions


def test_learned_alias_resolves():
    res = resolve_app("ldplayer", CATALOG, set(), aliases={"ldplayer": "Calculator"})
    assert res.entry["name"] == "Calculator"


def test_alias_cannot_reach_blocked_app():
    res = resolve_app("ldplayer", CATALOG, {"calculator"}, aliases={"ldplayer": "Calculator"})
    assert res.entry is None
