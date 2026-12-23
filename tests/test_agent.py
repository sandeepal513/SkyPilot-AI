from core.agent import Agent
from core.config import Config
from core.executor import Executor
from core.planner import Planner
from memory.database import TaskStore
from models.mock_llm import MockClient
from safety.emergency_stop import EmergencyStop
from safety.permissions import Permissions

CATALOG = [{"name": "Notepad", "source": "test", "launch": None, "target": None}]
OPEN = {"tool": "open_application", "args": {"name": "notepad"}}
COMPLETE = {"tool": "complete", "args": {}}


class FakeBackend:
    def __init__(self):
        self.title = "Desktop"
        self.windows = {}          # hwnd -> title
        self.searched = []
        self.typed = []
        self.clicks = []
        self.shown_desktop = False

    def observe(self):
        return {"active_window": self.title, "open_windows": list(self.windows.values())}

    def search_and_launch(self, name, settle=None):
        self.searched.append(name)
        hwnd = len(self.windows) + 1
        self.windows[hwnd] = f"Untitled - {name}"
        self.title = self.windows[hwnd]

    def launch_entry(self, entry):
        self.search_and_launch(entry["name"])

    def find_windows(self, name):
        return [(h, t) for h, t in self.windows.items() if name.lower() in t.lower()]

    def click_label(self, label, double, stopped):
        if label.lower() != "cod mobile":
            from tools.targets import Clarify
            raise Clarify(f"could not see {label}")
        self.clicks.append((100, 200, double))
        return "activated"

    def show_desktop(self):
        self.shown_desktop = True

    def focus_window(self, hwnd):
        self.title = self.windows[hwnd]

    def request_close(self, hwnd):
        self.windows.pop(hwnd, None)
        self.title = "Desktop"

    def type_text(self, text):
        self.typed.append(text)

    def press_key(self, key):
        pass

    def foreground_title(self):
        return self.title


class ScriptedPlanner:
    def __init__(self, script, backend=None, hijack_at=None):
        self.script, self.backend, self.hijack_at, self.i = script, backend, hijack_at, 0

    def propose(self, goal, observation, history):
        if self.hijack_at is not None and self.i == self.hijack_at:
            self.backend.title = "Chrome - Browser"
        action = self.script[min(self.i, len(self.script) - 1)]
        self.i += 1
        return action


def build(tmp_path, planner, backend, learner=None):
    cfg = Config(require_approval=False, max_steps=10, deadline_seconds=30,
                 emergency_stop_file=tmp_path / "STOP")
    perms = Permissions(cfg, CATALOG, learner)
    stop = EmergencyStop(cfg.emergency_stop_file)
    executor = Executor(cfg, perms, backend, stop, approver=lambda a: True, learner=learner)
    return Agent(cfg, planner, executor, perms, TaskStore(tmp_path / "t.db"), backend.observe, learner)


def test_open_then_type_completes(tmp_path):
    backend = FakeBackend()
    agent = build(tmp_path, Planner(MockClient(), ["Notepad"]), backend)
    result = agent.run('Open Notepad and type "hello world"')
    assert result.status == "completed"
    assert backend.searched == ["Notepad"]
    assert backend.typed == ["hello world"]


def test_typo_and_close_command(tmp_path):
    backend = FakeBackend()
    agent = build(tmp_path, Planner(MockClient(), ["Notepad"]), backend)
    assert agent.run("opne notpad").status == "completed"
    assert len(backend.windows) == 1
    assert agent.run("close notepad").status == "completed"
    assert backend.windows == {}


def test_close_when_nothing_open_fails_instead_of_faking_success(tmp_path):
    backend = FakeBackend()
    agent = build(tmp_path, Planner(MockClient(), ["Notepad"]), backend)
    result = agent.run("close notepad")
    assert result.status == "failed"


def test_stop_file_prevents_any_action(tmp_path):
    backend = FakeBackend()
    agent = build(tmp_path, Planner(MockClient(), ["Notepad"]), backend)
    (tmp_path / "STOP").touch()
    assert agent.run('Open Notepad and type "hi"').status == "stopped"
    assert backend.searched == [] and backend.typed == []


def test_unverified_completion_is_rejected(tmp_path):
    backend = FakeBackend()
    agent = build(tmp_path, ScriptedPlanner([COMPLETE, OPEN, COMPLETE]), backend)
    assert agent.run("open notepad").status == "completed"
    assert backend.searched == ["Notepad"]


def test_typing_blocked_when_focus_moves(tmp_path):
    backend = FakeBackend()
    planner = ScriptedPlanner(
        [OPEN, {"tool": "type_text", "args": {"text": "hi"}}, COMPLETE],
        backend=backend, hijack_at=1,
    )
    agent = build(tmp_path, planner, backend)
    assert agent.run("open notepad and type something").status == "failed"
    assert backend.typed == []


def test_agent_learns_typo_alias_from_success(tmp_path):
    from memory.learning import Learner
    learner = Learner(tmp_path / "lessons.json", tmp_path / "what_i_learned.md")
    backend = FakeBackend()
    agent = build(tmp_path, Planner(MockClient(), ["Notepad"]), backend, learner)
    assert agent.run("opne notpad").status == "completed"
    assert learner.alias_map().get("notpad") == "Notepad"
    assert (tmp_path / "what_i_learned.md").exists()


def test_answer_tool_replies_without_acting(tmp_path):
    backend = FakeBackend()
    agent = build(tmp_path, ScriptedPlanner([{"tool": "answer", "args": {"text": "It is noon."}}]), backend)
    result = agent.run("what time is it")
    assert result.status == "answered" and result.detail == "It is noon."
    assert backend.searched == [] and backend.typed == []


def test_progress_is_reported_during_a_task(tmp_path):
    backend = FakeBackend()
    agent = build(tmp_path, Planner(MockClient(), ["Notepad"]), backend)
    messages = []
    agent.report = messages.append
    agent.run('open notepad and type "hi"')
    assert any("Open" in m for m in messages)


def test_task_store_works_across_threads(tmp_path):
    import threading
    store = TaskStore(tmp_path / "threads.db")       # created on the "UI" thread
    errors = []

    def worker():
        try:
            task_id = store.start_task("open notepad")
            store.log_action(task_id, 1, {"tool": "wait", "args": {}, "ok": True, "message": "ok"})
            store.finish_task(task_id, "completed")
        except Exception as exc:                     # the bug we are guarding against
            errors.append(exc)

    t = threading.Thread(target=worker)
    t.start()
    t.join()
    assert errors == []


def test_invalid_proposals_report_the_reason(tmp_path):
    too_long = {"tool": "type_text", "args": {"text": "x" * 6000}}
    agent = build(tmp_path, ScriptedPlanner([too_long]), FakeBackend())
    result = agent.run("type a long essay")
    assert result.status == "failed"
    assert "exceeds" in result.detail


def test_opening_an_open_app_focuses_it_instead_of_launching_again(tmp_path):
    backend = FakeBackend()
    agent = build(tmp_path, ScriptedPlanner([OPEN, OPEN, COMPLETE]), backend)
    assert agent.run("open notepad").status == "completed"
    assert backend.searched == ["Notepad"]


def test_click_text_moves_to_visible_label_and_double_clicks(tmp_path):
    backend = FakeBackend()
    click = {"tool": "click_text", "args": {"text": "COD Mobile", "double": True}}
    agent = build(tmp_path, ScriptedPlanner([click, COMPLETE]), backend)
    assert agent.run("open cod mobile").status == "completed"
    assert backend.clicks == [(100, 200, True)]


def test_click_text_reports_a_label_it_cannot_see(tmp_path):
    backend = FakeBackend()
    agent = build(tmp_path, ScriptedPlanner([{"tool": "click_text", "args": {"text": "Missing"}}]), backend)
    result = agent.run("click missing")
    assert result.status == "needs_clarification" and "could not see" in result.detail


def test_show_desktop_action_runs(tmp_path):
    backend = FakeBackend()
    agent = build(tmp_path, ScriptedPlanner([{"tool": "show_desktop", "args": {}}, COMPLETE]), backend)
    assert agent.run("go to desktop").status == "completed"
    assert backend.shown_desktop is True


def test_each_step_is_written_to_the_step_log(tmp_path):
    from memory.step_log import StepLog
    backend = FakeBackend()
    agent = build(tmp_path, ScriptedPlanner([OPEN, COMPLETE]), backend)
    agent.step_log = StepLog(tmp_path / "steps.txt")
    agent.run("open notepad")
    text = (tmp_path / "steps.txt").read_text(encoding="utf-8")
    assert "action: open_application" in text and "result: ok" in text
