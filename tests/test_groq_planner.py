import json
from unittest.mock import Mock

import pytest

from core.config import Config
from models import session_keys
from models.groq_planner import GroqPlanner, build_divider
from models.llm_client import build_client


@pytest.fixture
def config(monkeypatch):
    for name in ("GROQ_PLANNER_KEY_1", "GROQ_PLANNER_KEY_2", "GROQ_API_KEY"):
        monkeypatch.delenv(name, raising=False)
    return Config(provider="groq")


def test_load_distinct_keys_without_changing_file(config):
    data = b"GROQ_PLANNER_KEY_1=first\nGROQ_PLANNER_KEY_2=second\n"
    session_keys.ENV_FILE.write_bytes(data)
    session_keys.request_missing(config, lambda _: pytest.fail("unexpected prompt"))
    client = build_client(config)
    divider = build_divider(config, client, lambda: False)
    assert divider.primary.api_key == "first"
    assert client.api_key == "second"
    assert divider.backup is client
    assert session_keys.ENV_FILE.read_bytes() == data


def test_prompt_once(config):
    prompt = Mock(side_effect=["first", "second"])
    session_keys.request_missing(config, prompt)
    session_keys.request_missing(config, prompt)
    assert prompt.call_count == 2
    assert session_keys.execution_key() == "second"


def test_no_prompt_local(config):
    session_keys.request_missing(Config(provider="ollama"), lambda _: pytest.fail("prompt"))


@pytest.mark.parametrize("key", ["", "second"])
def test_require_distinct_keys(config, monkeypatch, key):
    monkeypatch.setenv("GROQ_PLANNER_KEY_1", key)
    monkeypatch.setenv("GROQ_PLANNER_KEY_2", "second")
    with pytest.raises(RuntimeError):
        build_divider(config, build_client(config), lambda: False)


def test_command_only():
    primary, backup = Mock(), Mock()
    primary.chat.return_value = '{"steps":["Open Notepad"]}'
    planner = GroqPlanner(primary, backup, 10)
    assert planner.divide("Open Notepad") == ["Open Notepad"]
    messages = primary.chat.call_args.args[0]
    assert len(messages) == 2 and messages[1] == {"role": "user", "content": "Open Notepad"}
    backup.chat.assert_not_called()


@pytest.mark.parametrize("failure", [RuntimeError("503"), TimeoutError(), ValueError(), KeyError(), OSError()])
def test_retry_with_executor(failure):
    primary, backup = Mock(), Mock()
    primary.chat.side_effect = failure
    backup.chat.return_value = '{"steps":["Open Notepad"]}'
    assert GroqPlanner(primary, backup, 10).divide("Open Notepad") == ["Open Notepad"]
    assert primary.chat.call_args == backup.chat.call_args


@pytest.mark.parametrize("steps", [[], [" "], [1], "one", ["a", "b", "c"], None])
def test_invalid_plans_stop(steps):
    primary, backup = Mock(), Mock()
    primary.chat.return_value = backup.chat.return_value = json.dumps({"steps": steps})
    with pytest.raises(RuntimeError, match="No actions taken"):
        GroqPlanner(primary, backup, 4).divide("Open Notepad")


def test_stop_before_retry():
    primary, backup = Mock(), Mock()
    primary.chat.side_effect = TimeoutError()
    with pytest.raises(RuntimeError, match="Stopped"):
        GroqPlanner(primary, backup, 10, Mock(side_effect=[False, True])).divide("Open Notepad")
    backup.chat.assert_not_called()
