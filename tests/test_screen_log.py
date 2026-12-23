"""Synthetic frames keep tests independent of the user's actual desktop."""
from dataclasses import replace
from io import BytesIO
from threading import Event
from unittest.mock import Mock

from PIL import Image

from memory.screen_log import ScreenLog


def frame(color):
    data = BytesIO()
    Image.new("RGB", (40, 20), color).save(data, format="JPEG")
    return data.getvalue(), "Window <title>"


def test_review_images_and_content(tmp_path):
    red, blue = frame("red"), frame("blue")
    log = ScreenLog(tmp_path, "<script>fake</script>", lambda: False, 60,
                    Mock(side_effect=[red, red, red, blue]))
    log.frame("Live", live=True)
    log.frame("Before")
    log.frame("After", "could not open <file>")
    log.finish("failed", "blocked")
    html = log.index.read_text(encoding="utf8")
    assert "<script>" not in html and "&lt;script&gt;" in html
    assert "Live" not in html and "could not open &lt;file&gt;" in html
    assert "Result / failed" in html
    assert html.count('src="0001.jpg"') == 2
    assert html.count('src="0002.jpg"') == 1
    assert (tmp_path / log.relative) == log.index
    assert len(list(log.directory.glob("*.jpg"))) == 2
    for path in log.directory.glob("*.jpg"):
        with Image.open(path) as image:
            image.verify()


def test_capture_while_waiting_and_stop(tmp_path):
    stopped, sampled = Event(), Event()
    frames = iter([frame("red"), frame("green")])
    def capture():
        value = next(frames)
        if log_started.is_set():
            sampled.set()
        return value

    log_started = Event()
    log = ScreenLog(tmp_path, "wait", stopped.is_set, .05, capture)
    log_started.set()
    assert sampled.wait(2)
    with log.lock:
        stopped.set()
    log.frame("After stop")
    log.finish("stopped", "")
    assert not log.worker.is_alive()
    html = log.index.read_text(encoding="utf8")
    assert "Live" in html and "After stop" not in html
    assert "Result / stopped" in html


def test_bad_capture_and_repeated_command(tmp_path):
    a = ScreenLog(tmp_path, "same", lambda: False, 60, Mock(side_effect=OSError()))
    a.finish("completed", "")
    b = ScreenLog(tmp_path, "same", lambda: False, 60, lambda: frame("white"))
    b.finish("completed", "")
    assert a.directory != b.directory
    assert "Screenshot unavailable" in a.index.read_text(encoding="utf8")
    assert a.errors == 1


def test_direct_command_review_link(tmp_path, monkeypatch):
    from core.agent import Agent
    from core.config import Config
    from core.executor import Executor
    from memory.command_log import CommandLog
    from memory.database import TaskStore
    from safety.emergency_stop import EmergencyStop
    from safety.permissions import Permissions
    from main import run_once

    cfg = Config(log_screens=True, command_log_file=tmp_path / "command_log.txt", show_results=False)
    perms = Permissions(cfg, [], roots={"desktop": tmp_path})
    stop = EmergencyStop(tmp_path / "STOP")
    executor = Executor(cfg, perms, None, stop, lambda a: True)
    agent = Agent(cfg, Mock(), executor, perms, TaskStore(tmp_path / "test.db"), Mock())
    capture = Mock(return_value=frame("blue"))
    monkeypatch.setattr("memory.screen_log.capture_desktop", capture)
    log = CommandLog(cfg.command_log_file)
    run_once(agent, stop, "create a folder named Test", log)
    path = tmp_path / log.tail().split("review: ")[1].splitlines()[0]
    html = path.read_text(encoding="utf8")
    assert "Before / create_folder" in html and "After / create_folder / OK" in html
    assert "Result / completed" in html
    assert (tmp_path / "Test").is_dir()
    agent.config = replace(cfg, log_screens=False)
    capture.reset_mock()
    agent.run("create a folder named Second")
    capture.assert_not_called()


def test_capture_encodes_virtual_desktop(monkeypatch):
    import mss
    from contextlib import nullcontext
    from memory.screen_log import capture_desktop
    screen = Mock()
    screen.monitors = [{"left": -40, "top": 0, "width": 80, "height": 20}]
    screen.grab.return_value = Mock(size=(80, 20), rgb=bytes([120, 20, 30]) * 1600)
    monkeypatch.setattr(mss, "mss", lambda: nullcontext(screen))
    monkeypatch.setattr("tools.windows.foreground_title", lambda: "Test window")
    data, title = capture_desktop()
    screen.grab.assert_called_once_with(screen.monitors[0])
    assert title == "Test window"
    with Image.open(BytesIO(data)) as image:
        assert image.size == (80, 20)
        assert image.format == "JPEG"
