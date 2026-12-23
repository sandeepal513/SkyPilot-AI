"""SkyPilot AI desktop app: a command bar at the top middle of the screen.

Run with:  python app.py
"""
import os
import sys
import time
import threading
from dataclasses import replace

from PySide6.QtCore import Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QApplication, QMessageBox

from core.agent import RunResult
from core.config import load_config
from core.reply import format_result
from main import CONSENT_KEY, build_agent, build_screen_analyst
from memory.command_log import CommandLog
from safety.consent import has_consent, record_consent
from tools.inventory import load_catalog
from ui.main_window import CommandBar
from ui.pointer import PilotPointer
from ui.worker import Task
from voice.microphone import record
from voice.speech_to_text import transcribe
from voice.tts import speak

from PySide6.QtCore import QObject, Signal


class SkyPilot(QObject):
    approval_needed = Signal(object)

    def __init__(self, bar: CommandBar, config, catalog, analyst):
        super().__init__()
        self.bar = bar
        self.config = config
        self.agent, self.stop = build_agent(config, catalog, analyst, approver=self._ask_from_worker)
        self.pointer = PilotPointer()
        self.agent.executor.backend.preview = self.pointer.preview
        self.approval_needed.connect(self._show_approval)
        self.busy = False
        self.recording = False
        self.log = CommandLog(config.command_log_file)
        self._pending = None
        self.stop_event = None
        self.jobs = []
        self.approval_box = None
        bar.submitted.connect(self.run_command)
        bar.mic_clicked.connect(self.toggle_mic)
        bar.stop_clicked.connect(self.cancel_current)

    def cancel_current(self):
        if self.busy:
            self.stop.trigger()
            self.bar.show_stopping()
            if self.approval_box is not None:
                self.approval_box.reject()

    def _progress(self, message):
        if self.busy and not self.stop.is_set():
            self.bar.show_status(message)

    def shutdown(self) -> None:
        """Called when the app quits: stop running work and wait for background threads."""
        if self.stop_event is not None:
            self.stop_event.set()
        self.stop.trigger()
        deadline = time.monotonic() + 2
        for job in list(self.jobs):
            remaining = max(0, int((deadline - time.monotonic()) * 1000))
            if not job.wait(remaining):
                # A blocking OCR/model call cannot be interrupted by a Qt signal.
                # Avoid destroying a running QThread or leaving the shell waiting.
                os._exit(0)

    # ----- approvals: the worker waits while the dialog is answered on the UI thread -----
    def _ask_from_worker(self, action) -> bool:
        done = threading.Event()
        answer = {"ok": False}
        self.approval_needed.emit({"action": action, "done": done, "answer": answer})
        deadline = time.monotonic() + 120
        while not done.wait(.05):
            if self.stop.is_set() or time.monotonic() >= deadline:
                return False
        return answer["ok"]

    def _show_approval(self, payload) -> None:
        if self.stop.is_set() or payload["done"].is_set():
            payload["done"].set()
            return
        action = payload["action"]
        box = QMessageBox(self.bar)
        box.setWindowTitle("SkyPilot wants to act")
        box.setText(f"{action.tool.replace('_', ' ').capitalize()}: {action.args}")
        box.setInformativeText(action.expected_result or "")
        box.setStandardButtons(QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
        box.setDefaultButton(QMessageBox.StandardButton.No)
        def finished(result):
            payload["answer"]["ok"] = result == QMessageBox.StandardButton.Yes
            payload["done"].set()
            self.approval_box = None
            box.deleteLater()

        self.approval_box = box
        box.finished.connect(finished)
        box.setWindowModality(Qt.WindowModality.NonModal)
        box.show()

    # ----- typed and spoken commands -----
    def run_command(self, text: str, source: str) -> None:
        if self.busy:
            return
        self.busy = True
        self.source = source
        self._pending = (text, source)
        self.bar.hide_reply()
        self.bar.set_busy(True)
        self.bar.show_status("Working...")
        self.stop.reset()
        job = Task(lambda emit: self._run_agent(text, emit))
        job.done.connect(self._on_result)
        job.failed.connect(self._command_failed)
        job.progress.connect(self._progress)
        self._start(job)

    def _run_agent(self, text: str, emit) -> RunResult:
        self.agent.report = emit
        return self.agent.run(text)

    def _command_failed(self, message):
        self._on_result(RunResult("failed", message))

    def _on_result(self, result: RunResult) -> None:
        if self.approval_box is not None:
            self.approval_box.reject()
        if self.stop.is_set():
            result = RunResult("stopped", review=result.review)
        self.busy = False
        self.bar.set_busy(False)
        message = format_result(result)
        if self._pending:
            command, source = self._pending
            error = result.detail if result.status == "failed" else ""
            self.log.record(source, command, result.status, message, error, result.review)
            self._pending = None
        self.bar.show_reply(message)
        self.bar.show_status("Ready")
        spoken = (self.source == "voice" and self.config.speak_voice_answers) or \
                 (self.source == "typed" and self.config.speak_typed_answers)
        if spoken and message and result.status != "stopped":
            threading.Thread(target=speak, args=(message,), daemon=True).start()

    def toggle_mic(self) -> None:
        if self.recording:
            self.stop_event.set()
            return
        if self.busy:
            return
        if not self.config.voice_enabled:
            self.bar.show_status("Voice is turned off in config.yaml")
            return
        self.recording = True
        self.stop_event = threading.Event()
        self.bar.set_listening(True)
        self.bar.show_status("Listening... tap the mic to stop")
        max_s = self.config.voice_max_seconds
        job = Task(lambda emit: transcribe(record(max_s, self.stop_event),
                                           self.config.voice_language, self.config.voice_model))
        job.done.connect(self._on_transcript)
        job.failed.connect(self._on_voice_error)
        self._start(job)

    def _on_transcript(self, text) -> None:
        self.recording = False
        self.bar.set_listening(False)
        text = (text or "").strip()
        if not text:
            self.bar.show_status("I didn't hear anything")
            return
        self.bar.set_text(text)
        if self.config.voice_auto_run:
            self.run_command(text, "voice")
        else:
            self.bar.show_status("Press Enter to run")

    def _on_voice_error(self, msg: str) -> None:
        self.recording = False
        self.bar.set_listening(False)
        self.bar.show_status(f"Voice error: {msg[:120]}")

    def _start(self, job: Task) -> None:
        self.jobs.append(job)
        job.finished.connect(lambda j=job: self.jobs.remove(j))
        job.start()


def main() -> None:
    config = load_config()
    # Pass fractional Windows scaling (e.g. 125%) through unrounded, so window sizes match.
    QGuiApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    app = QApplication(sys.argv)
    catalog = load_catalog(config.catalog_file)

    if config.cloud_enabled and not has_consent(config.consent_file, CONSENT_KEY):
        choice = QMessageBox.question(
            None, "Send screenshots to Groq?",
            "SkyPilot can analyse your screen with Groq's cloud AI. "
            "Screenshots leave this PC while this is on. Allow it?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if choice == QMessageBox.StandardButton.Yes:
            record_consent(config.consent_file, CONSENT_KEY, True)
        else:
            config = replace(config, cloud_enabled=False)

    bar = CommandBar()
    try:
        from PySide6.QtWidgets import QInputDialog, QLineEdit
        from models.session_keys import request_missing

        def prompt(label):
            key, accepted = QInputDialog.getText(
                None, "SkyPilot API key", label, QLineEdit.EchoMode.Password)
            return key if accepted else ""

        request_missing(config, prompt)
        analyst = build_screen_analyst(config)
        app.controller = SkyPilot(bar, config, catalog, analyst)
        app.aboutToQuit.connect(app.controller.shutdown)
    except RuntimeError as exc:
        QMessageBox.critical(None, "SkyPilot", str(exc))
        return

    bar.install_tray()
    bar.place_top_centre()
    bar.show()
    if not catalog:
        bar.show_status("No app list yet. Run: python main.py --scan")
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
