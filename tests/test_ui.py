import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import pytest  # noqa: E402

pytest.importorskip("PySide6")

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from ui.main_window import CommandBar  # noqa: E402


def _app():
    return QApplication.instance() or QApplication([])


def test_bar_is_frameless_and_always_on_top():
    _app()
    bar = CommandBar()
    flags = bar.windowFlags()
    assert flags & Qt.WindowType.FramelessWindowHint
    assert flags & Qt.WindowType.WindowStaysOnTopHint


def test_enter_submits_typed_command():
    _app()
    bar = CommandBar()
    got = []
    bar.submitted.connect(lambda text, source: got.append((text, source)))
    bar.input.setText("open notepad")
    bar._on_enter()
    assert got == [("open notepad", "typed")]
    assert bar.input.text() == ""


def test_empty_command_is_ignored():
    _app()
    bar = CommandBar()
    got = []
    bar.submitted.connect(lambda text, source: got.append(text))
    bar.input.setText("   ")
    bar._on_enter()
    assert got == []


@pytest.mark.parametrize("mode", ["idle", "busy", "blocked"])
def test_close_exits_process(mode):
    import subprocess
    import sys
    from pathlib import Path

    script = """
import sys, threading
from unittest.mock import Mock
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication
import app
from core.config import Config
from ui.main_window import CommandBar
from ui.worker import Task

qt = QApplication([])
qt.setQuitOnLastWindowClosed(False)
bar = CommandBar()
agent, stop = Mock(), Mock()
cancelled = threading.Event()
stop.trigger.side_effect = cancelled.set
app.build_agent = lambda *args, **kwargs: (agent, stop)
controller = app.SkyPilot(bar, Config(), [], None)
qt.aboutToQuit.connect(controller.shutdown)
bar.show()
assert 'Quit' in bar.close_btn.accessibleName()
if sys.argv[1] != 'idle':
    bar.set_busy(True)
    gate = cancelled if sys.argv[1] == 'busy' else threading.Event()
    controller._start(Task(lambda emit: gate.wait(30)))
QTimer.singleShot(50, bar.close_btn.click)
QTimer.singleShot(5000, lambda: qt.exit(1))
code = qt.exec()
assert cancelled.is_set()
sys.exit(code)
"""
    subprocess.run([sys.executable, "-c", script, mode], check=True, timeout=10,
                   cwd=Path(__file__).resolve().parents[1])


def test_pointer_is_transparent_and_does_not_take_focus():
    from ui.pointer import PilotPointer
    _app()
    pointer = PilotPointer()
    assert pointer.windowFlags() & Qt.WindowType.WindowTransparentForInput
    assert pointer.windowFlags() & Qt.WindowType.WindowDoesNotAcceptFocus
    assert pointer.testAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)


def test_physical_to_qt_coordinates():
    from PySide6.QtCore import QPoint, QRect
    from ui.pointer import logical_point

    class Screen:
        def geometry(self):
            return QRect(-1500, 0, 1000, 800)

        def devicePixelRatio(self):
            return 1.5

    assert logical_point((-1200, 300), [Screen()]) == QPoint(-1300, 200)


def test_busy_bar_clears_browser_toolbar_then_returns():
    _app()
    bar = CommandBar()
    bar.place_top_centre()
    start = bar.pos()
    bar.set_busy(True)
    assert bar.pos().y() > start.y()
    assert not bar.stop_btn.isHidden()
    bar.set_busy(False)
    assert bar.pos() == start


def test_stop_button_cancels_blocked_task_and_reuses_bar(tmp_path, monkeypatch):
    import io
    import threading
    import time
    from unittest.mock import Mock
    from PySide6.QtTest import QTest
    import app
    from core.agent import RunResult
    from core.config import Config
    from models.groq_client import GroqClient
    from safety.emergency_stop import EmergencyStop

    qt = _app()
    bar = CommandBar()
    stop = EmergencyStop(tmp_path / "STOP")
    cfg = Config(command_log_file=tmp_path / "commands.txt")
    agent = Mock()
    client = GroqClient("fake", "test", "test", 60)
    client.stop = stop
    entered, release, finished = threading.Event(), threading.Event(), threading.Event()
    actions = []

    def blocked(*args, **kwargs):
        entered.set()
        release.wait(5)
        finished.set()
        return io.BytesIO(b'{"choices":[{"message":{"content":"late"}}]}')

    def run(goal):
        if goal == "first":
            actions.append(client.chat([]))
        else:
            actions.append(goal)
        return RunResult("completed", goal)

    def until(condition):
        end = time.monotonic() + 2
        while not condition() and time.monotonic() < end:
            qt.processEvents()
            time.sleep(.005)
        assert condition()

    monkeypatch.setattr("urllib.request.urlopen", blocked)
    monkeypatch.setattr(app, "build_agent", lambda *a, **k: (agent, stop))
    agent.run.side_effect = run
    controller = app.SkyPilot(bar, cfg, [], None)
    bar.show()
    try:
        bar.set_text("first")
        bar._on_enter()
        until(entered.is_set)
        QTest.mouseClick(bar.stop_btn, Qt.MouseButton.LeftButton)
        assert stop.is_set()
        until(lambda: not controller.busy)
        assert bar.isVisible() and bar.input.isEnabled()
        assert bar.reply.text() == "Stopped."
        assert not finished.is_set()
        bar.set_text("second")
        bar._on_enter()
        until(lambda: not controller.busy and not controller.jobs)
        assert bar.reply.text() == "second"
        release.set()
        until(finished.is_set)
        assert actions == ["second"]
        assert bar.isVisible() and bar.input.isEnabled()
    finally:
        release.set()
        controller.shutdown()
        bar.hide()
