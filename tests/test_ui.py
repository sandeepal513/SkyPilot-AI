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
