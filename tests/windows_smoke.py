"""Opt-in desktop integration check. Run python tests/windows_smoke.py on Windows."""

from pathlib import Path
import subprocess
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QApplication, QWidget, QPushButton, QLabel, QGridLayout


def fixture():
    app = QApplication([])
    panel = QWidget()
    panel.setWindowTitle("SkyPilot test controls")
    panel.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint)
    panel.setStyleSheet("QWidget {font-family: Arial; font-size: 26px; color: black; background: white;}"
                        "QPushButton {border: 2px solid #335577; padding: 12px;}")
    layout = QGridLayout(panel)
    layout.setSpacing(65)
    for index, name in enumerate(("Jupiter", "Saturn")):
        layout.addWidget(QLabel(name), index, 0)
        button = QPushButton("Orbit")
        button.clicked.connect(lambda checked=False, i=index: app.exit(10 + i))
        layout.addWidget(button, index, 1)
    panel.move(230, 120)
    panel.show()
    QTimer.singleShot(90000, app.quit)
    return app.exec()


def check():
    from ui.pointer import PilotPointer
    from ui.worker import Task
    app = QApplication([])
    from tools.desktop import DesktopBackend
    from tools import accessibility
    from tools.targets import normalize
    from core.agent import Agent
    from core.config import Config
    from core.executor import Executor
    from core.planner import Planner
    from models.mock_llm import MockClient
    from memory.database import TaskStore
    from safety.emergency_stop import EmergencyStop
    from safety.permissions import Permissions
    import tempfile

    pointer = PilotPointer()
    desktop = DesktopBackend()

    original = accessibility.activate

    def guarded(target, double, stopped):
        assert len([line for line in desktop.lines if normalize(line.text) == "orbit"]) >= 2
        assert target.control and target.control.identity[0] == panel.pid
        return original(target, double, stopped)

    accessibility.activate = guarded
    shown = []

    def preview(point):
        pointer.preview(point)
        shown.append(point)

    desktop.preview = preview

    def run(progress):
        time.sleep(1)
        before = desktop.cursor()
        with tempfile.TemporaryDirectory() as tmp:
            cfg = Config()
            perms = Permissions(cfg, [])
            ex = Executor(cfg, perms, desktop, EmergencyStop(Path(tmp)/"STOP"), lambda a: True)
            agent = Agent(cfg, Planner(MockClient(), []), ex, perms, TaskStore(Path(tmp)/"t.db"), desktop.observe)
            result = agent.run('click "Orbit" near Saturn')
            assert result.status == "completed", result.status + " " + result.detail
            assert len(shown) == 1, "expected one pointer preview"
            assert panel.wait(4) == 11, "wrong fixture button"
            assert before == desktop.cursor(), "mouse moved during test"
            return "PASS: lower button invoked and system cursor unchanged"

    def end(msg, code):
        print(msg, flush=True)
        app.exit(code)

    panel = subprocess.Popen([sys.executable, __file__, "--fixture"])
    try:
        task = Task(run)
        task.done.connect(lambda msg: end(msg, 0))
        task.failed.connect(lambda msg: end(msg, 1))
        QTimer.singleShot(100, task.start)
        code = app.exec()
        task.wait()
        return code
    finally:
        accessibility.activate = original
        desktop.preview = None
        task.deleteLater()
        pointer.deleteLater()
        from PySide6.QtCore import QCoreApplication, QEvent
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        if panel.poll() is None:
            panel.terminate()
        panel.wait()


if __name__ == "__main__":
    sys.exit(fixture() if "--fixture" in sys.argv else check())
