import sqlite3
from contextlib import closing
from unittest.mock import Mock
from urllib.parse import parse_qs, urlsplit

import pytest

from core.agent import Agent
from core.commands import direct_action
from core.config import Config
from core.executor import Executor
from memory.database import TaskStore
from memory.step_log import StepLog
from safety.emergency_stop import EmergencyStop
from safety.permissions import Permissions
from tools import browser


@pytest.fixture
def agent(tmp_path, monkeypatch):
    cfg = Config(show_results=True)
    catalog = [{"name": "Google Chrome", "launch": "lnk"}]
    desktop = tmp_path / "Desktop"
    desktop.mkdir()
    perms = Permissions(cfg, catalog, roots={"desktop": desktop, "documents": tmp_path})
    backend = Mock()
    executor = Executor(cfg, perms, backend, EmergencyStop(tmp_path / "STOP"), lambda _: True)
    store = TaskStore(tmp_path / "tasks.db")
    instance = Agent(cfg, Mock(), executor, perms, store, Mock(return_value={}))
    instance.step_log = StepLog(tmp_path / "steps.txt")
    monkeypatch.setattr("core.executor.reveal", lambda _: pytest.fail("unexpected Explorer launch"))
    return instance


def test_logged_desktop_request_creates_one_empty_file_and_stops(agent, tmp_path):
    goal = "create a file in desktop"
    assert agent.run(goal).status == "completed"
    file = tmp_path / "Desktop" / "New File.txt"
    assert file.read_bytes() == b""
    file.write_text("keep")
    second = agent.run(goal)
    assert "already exists" in second.detail
    assert list(file.parent.iterdir()) == [file]
    assert file.read_text() == "keep"
    agent.observe.assert_not_called()
    agent.planner.propose.assert_not_called()
    with closing(sqlite3.connect(agent.store.path)) as db:
        assert db.execute("SELECT status FROM tasks").fetchall() == [("completed",)] * 2
        assert db.execute("SELECT step, tool FROM actions").fetchall() == [(1, "create_file")] * 2
    assert (tmp_path / "steps.txt").read_text().count("action: create_file") == 2


def test_named_file_on_desktop(agent, tmp_path):
    assert agent.run('create a text file named "Client Notes" on my desktop').status == "completed"
    assert (tmp_path / "Desktop" / "Client Notes.txt").is_file()


def test_planner_cannot_repeat_single_file_with_different_names(agent, tmp_path):
    agent.planner.propose.side_effect = [
        {"tool": "create_file", "args": {"path": name, "text": "hello"}}
        for name in ("notes.txt", "summary.txt")
    ]
    result = agent.run("create a file on desktop containing hello")
    assert result.status == "needs_clarification"
    assert [p.name for p in (tmp_path / "Desktop").iterdir()] == ["notes.txt"]
    assert direct_action("create a folder and create a file inside it") is None


@pytest.mark.parametrize("goal", [
    "naviagate to opened google chrome and search dolor to lkr",
    "open google chrome and search dolor to lkr",
    "Navigate to already open Chrome and search for dolor to lkr",
])
def test_logged_chrome_requests_bypass_ocr_and_page_typing(agent, goal):
    backend = agent.executor.backend
    backend.search_chrome.return_value = True
    assert agent.run(goal).status == "completed"
    backend.search_chrome.assert_called_once_with("dolor to lkr", agent.executor.stop.is_set)
    backend.type_text.assert_not_called()
    backend.click_label.assert_not_called()
    agent.observe.assert_not_called()
    agent.planner.propose.assert_not_called()


def test_search_no_retry_if_unconfirmed(agent):
    agent.executor.backend.search_chrome.return_value = False
    assert agent.run("open Chrome and search cats").status == "needs_clarification"
    agent.executor.backend.search_chrome.assert_called_once()


def test_chrome_permission_and_approval(agent):
    agent.executor.config = Config(require_approval=True)
    agent.executor.approver = lambda _: False
    assert agent.run("open chrome and search cats").status == "cancelled"
    agent.perms.blocked.add("google chrome")
    assert agent.run("open chrome and search cats").status == "failed"
    agent.executor.backend.search_chrome.assert_not_called()


def test_only_query_parameter_is_user_controlled(monkeypatch):
    launch = Mock()
    monkeypatch.setattr(browser, "chrome_executable", lambda: "chrome.exe")
    monkeypatch.setattr(browser.subprocess, "Popen", launch)
    query = 'C++ & "a=b" #1 --flag'
    browser.submit_search(query)
    launch.assert_called_once()
    exe, url = launch.call_args.args[0]
    assert exe == "chrome.exe"
    assert url.startswith("https://www.google.com/search?")
    assert parse_qs(urlsplit(url).query) == {"q": [query]}
