"""Top-middle command bar: a text box, a mic button, a stop button and a reply strip."""
from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QApplication, QFrame, QHBoxLayout, QLabel, QLineEdit,
                               QPushButton, QVBoxLayout, QWidget, QMenu, QStyle, QSystemTrayIcon)

STYLE = """
QFrame#bar {
    background-color: rgba(28, 28, 33, 235);
    border: 1px solid rgba(255, 255, 255, 40);
    border-radius: 24px;
}
QLineEdit {
    background: transparent; border: none; color: #f2f2f2;
    font-size: 15px; padding: 6px 2px;
}
QLineEdit:disabled { color: #7d828a; }
QPushButton#mic, QPushButton#stop {
    background: rgba(255, 255, 255, 28); color: #f2f2f2; border: none; border-radius: 17px;
    min-width: 34px; max-width: 34px; min-height: 34px; max-height: 34px; font-size: 15px;
}
QPushButton#mic:hover, QPushButton#stop:hover { background: rgba(255, 255, 255, 50); }
QPushButton#mic[listening="true"] { background: #d64545; }
QPushButton#mic:disabled { color: #5d6269; }
QPushButton#stop {
    background: #b42d42; color: white; font-size: 14px; font-weight: 600;
    min-width: 92px; max-width: 92px; border-radius: 12px;
}
QPushButton#stop:hover { background: #d63c52; }
QPushButton#stop:disabled { background: #673743; }
QPushButton#dismiss {
    background: #40414a; border: 1px solid transparent; color: white;
    font-size: 23px; border-radius: 17px;
}
QPushButton#dismiss:focus { border-color: #42f5df; }
QPushButton#dismiss:hover { background: #bd3543; }
QPushButton#dismiss:pressed { background: #842536; }
QLabel#status {
    color: #9aa0a6; font-size: 12px; padding-left: 18px; background: transparent;
}
QFrame#reply {
    background-color: rgba(28, 28, 33, 235);
    border: 1px solid rgba(255, 255, 255, 30); border-radius: 16px;
}
QLabel#replyText { color: #f2f2f2; font-size: 14px; background: transparent; }
"""


class CommandBar(QWidget):
    submitted = Signal(str, str)     # text, source: "typed" or "voice"
    mic_clicked = Signal()
    stop_clicked = Signal()

    BAR_WIDTH = 720

    def __init__(self):
        super().__init__()
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint
                            | Qt.WindowType.WindowStaysOnTopHint
                            | Qt.WindowType.Tool)            # no taskbar button
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setStyleSheet(STYLE)
        self._drag_offset = None
        self._busy = False
        self.tray = None

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(6)

        bar = QFrame(objectName="bar")
        row = QHBoxLayout(bar)
        row.setContentsMargins(16, 8, 8, 8)
        row.setSpacing(8)
        self.input = QLineEdit()
        self.input.setPlaceholderText("Type a command, or tap the mic and speak")
        self.input.returnPressed.connect(self._on_enter)
        self.stop_btn = QPushButton("■  Stop", objectName="stop")
        self.stop_btn.setAccessibleName("Stop current task")
        self.stop_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.stop_btn.setToolTip("Stop the current task (Esc)")
        self.stop_btn.pressed.connect(self.stop_clicked.emit)
        self.stop_btn.hide()
        self.mic_btn = QPushButton("🎤", objectName="mic")
        self.mic_btn.setToolTip("Speak a command")
        self.mic_btn.clicked.connect(self.mic_clicked)
        row.addWidget(self.input, 1)
        row.addWidget(self.stop_btn)
        row.addWidget(self.mic_btn)
        self.close_btn = QPushButton("\u00d7", objectName="dismiss")
        self.close_btn.setAccessibleName("Quit SkyPilot")
        self.close_btn.setToolTip("Stop current work and quit SkyPilot")
        self.close_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.close_btn.setFixedSize(34, 34)
        self.close_btn.clicked.connect(self.quit_app)
        row.addWidget(self.close_btn)
        root.addWidget(bar)

        self.status = QLabel("Ready", objectName="status")
        root.addWidget(self.status)

        self.reply_frame = QFrame(objectName="reply")
        reply_layout = QVBoxLayout(self.reply_frame)
        reply_layout.setContentsMargins(16, 10, 16, 10)
        self.reply = QLabel(objectName="replyText")
        self.reply.setTextFormat(Qt.TextFormat.PlainText)
        self.reply.setWordWrap(True)
        reply_layout.addWidget(self.reply)
        self.reply_frame.hide()
        root.addWidget(self.reply_frame)

        self.setFixedWidth(self.BAR_WIDTH)

    def install_tray(self):
        if not QSystemTrayIcon.isSystemTrayAvailable():
            return
        icon = self.style().standardIcon(QStyle.StandardPixmap.SP_ComputerIcon)
        self.tray = QSystemTrayIcon(icon, self)
        self.tray.setToolTip("SkyPilot AI")
        menu = QMenu(self)
        menu.addAction("Show SkyPilot", self.restore_bar)
        menu.addAction("Hide SkyPilot", self.hide)
        menu.addAction("Stop current task", self.stop_clicked.emit)
        menu.addSeparator()
        menu.addAction("Quit SkyPilot", self.quit_app)
        self.tray.setContextMenu(menu)
        self.tray.activated.connect(self._tray_clicked)
        self.tray.show()

    def closeEvent(self, event):
        if self.tray is not None and self.tray.isVisible():
            event.ignore()
            self.hide()
        else:
            super().closeEvent(event)

    def _tray_clicked(self, reason):
        if reason in (QSystemTrayIcon.ActivationReason.Trigger,
                      QSystemTrayIcon.ActivationReason.DoubleClick):
            self.restore_bar()

    def quit_app(self):
        self.hide()
        if self.tray is not None:
            self.tray.hide()
        QApplication.instance().quit()

    def restore_bar(self):
        self.showNormal()
        self.raise_()
        self.activateWindow()
        if not self._busy:
            self.input.setFocus()

    # ----- placement -----
    def place_top_centre(self) -> None:
        geo = QApplication.primaryScreen().availableGeometry()
        self.adjustSize()
        self.move(geo.x() + (geo.width() - self.width()) // 2, geo.y() + 12)

    # ----- input -----
    def _on_enter(self) -> None:
        text = self.input.text().strip()
        if not text or self._busy:
            return
        self.input.clear()
        self.submitted.emit(text, "typed")

    def set_text(self, text: str) -> None:
        self.input.setText(text)

    def set_busy(self, busy: bool) -> None:
        if busy and not self._busy:
            self._resting_position = self.pos()
            area = self.screen().availableGeometry()
            self.move(self.x(), max(area.top(), area.bottom() - self.height() - 12))
        elif not busy and self._busy and hasattr(self, "_resting_position"):
            self.move(self._resting_position)
        self._busy = busy
        self.stop_btn.setEnabled(True)
        self.stop_btn.setText("■  Stop")
        self.stop_btn.setVisible(busy)
        self.mic_btn.setEnabled(not busy)
        self.input.setEnabled(not busy)
        if not busy:
            self.input.setFocus()

    def show_stopping(self):
        self.stop_btn.setText("Stopping…")
        self.stop_btn.setEnabled(False)
        self.show_status("Stopping current task…")

    def set_listening(self, on: bool) -> None:
        self.mic_btn.setProperty("listening", on)
        self.mic_btn.style().unpolish(self.mic_btn)
        self.mic_btn.style().polish(self.mic_btn)
        self.mic_btn.setToolTip("Tap to stop listening" if on else "Speak a command")

    # ----- output -----
    def show_status(self, text: str) -> None:
        self.status.setText(text)

    def show_reply(self, text: str) -> None:
        self.reply.setText(text)
        self.reply_frame.show()
        self.adjustSize()

    def hide_reply(self) -> None:
        if not self.reply_frame.isHidden():
            self.reply_frame.hide()
            self.adjustSize()

    # ----- keys and dragging -----
    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Escape:
            if self._busy:
                self.stop_clicked.emit()
            elif self.reply_frame.isVisible():
                self.hide_reply()
            else:
                self.input.clear()
            return
        super().keyPressEvent(event)

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_offset = event.globalPosition().toPoint() - self.frameGeometry().topLeft()

    def mouseMoveEvent(self, event):
        if self._drag_offset is not None:
            self.move(event.globalPosition().toPoint() - self._drag_offset)

    def mouseReleaseEvent(self, event):
        self._drag_offset = None
