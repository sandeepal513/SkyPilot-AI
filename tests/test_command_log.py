import json

from core.agent import RunResult
from core.reply import format_result
from memory.command_log import CommandLog
from models.groq_client import parse_retry_after
from core.planner import Planner


def test_log_keeps_command_reply_and_error(tmp_path):
    log = CommandLog(tmp_path / "command_log.txt")
    log.record("typed", "create a folder on desktop named Test", "completed", "Created the folder Test.")
    log.record("voice", "open ldplayer", "failed", "I could not do that. Groq API returned 429", "429 rate limited")
    text = (tmp_path / "command_log.txt").read_text(encoding="utf-8")
    assert "(typed) create a folder on desktop named Test" in text
    assert "reply:  Created the folder Test." in text
    assert "error:  429 rate limited" in text
    assert "(voice) open ldplayer" in text


def test_tail_returns_recent_entries_only(tmp_path):
    log = CommandLog(tmp_path / "command_log.txt")
    for i in range(5):
        log.record("typed", f"command {i}", "completed", "ok")
    shown = log.tail(entries=2)
    assert "command 4" in shown and "command 3" in shown and "command 0" not in shown


def test_parses_groq_retry_time():
    assert parse_retry_after("Please try again in 10.6725s. Need more") == 10.6725
    assert parse_retry_after("Please try again in 250ms") == 0.25
    assert parse_retry_after("no hint here") is None


class _Capture:
    def __init__(self):
        self.last = None

    def chat(self, messages):
        self.last = messages
        return '{"tool": "complete", "args": {}}'


def test_planner_sends_only_relevant_apps_to_keep_tokens_low():
    apps = [f"Tool {i}" for i in range(300)] + ["Notepad"]
    client = _Capture()
    Planner(client, apps).propose("open notepad", {}, [])
    payload = json.loads(client.last[-1]["content"])
    assert len(payload["allowed_apps"]) <= 60
    assert "Notepad" in payload["allowed_apps"]
