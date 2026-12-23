"""A transient, non-activating pointer rendered on the Qt GUI thread."""
import threading
from queue import SimpleQueue, Empty

from PySide6.QtCore import QEasingCurve, QPoint, QPropertyAnimation, Qt, QTimer, Slot
from PySide6.QtGui import QColor, QPainter, QPen, QPolygon
from PySide6.QtWidgets import QApplication, QWidget

from tools.targets import Clarify


def logical_point(point, screens):
    # Windows Qt screen origins stay in physical pixels, sizes are device independent.
    x, y = point
    for screen in screens:
        rect = screen.geometry()
        scale = screen.devicePixelRatio()
        dx, dy = (x - rect.x()) / scale, (y - rect.y()) / scale
        if 0 <= dx < rect.width() and 0 <= dy < rect.height():
            return rect.topLeft() + QPoint(round(dx), round(dy))
    raise ValueError("Target is outside the current displays")


class PilotPointer(QWidget):
    def __init__(self):
        flags = Qt.WindowType
        super().__init__(None, flags.Tool | flags.FramelessWindowHint |
                         flags.WindowStaysOnTopHint | flags.WindowTransparentForInput |
                         flags.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setFixedSize(56, 56)
        self.animation = QPropertyAnimation(self, b"pos", self)
        self.animation.setDuration(330)
        self.animation.setEasingCurve(QEasingCurve.Type.OutCubic)
        self.pending = SimpleQueue()
        self.done = None
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._tick)
        self.timer.start(40)
        self.last = None

    def preview(self, point):
        """Called by the agent worker. Wait until hidden before re-reading pixels."""
        done = threading.Event()
        self.pending.put((point, done))
        if not done.wait(2):
            done.set()
            raise Clarify("Pointer preview timed out. Please retry.")

    @Slot()
    def _tick(self):
        if self.done is not None:
            if self.isVisible():
                self.hide()
                self.timer.start(75)
            else:
                self.done.set()
                self.done = None
                self.timer.start(40)
            return
        try:
            point, done = self.pending.get_nowait()
        except Empty:
            return
        if done.is_set():
            return
        try:
            end = logical_point(point, QApplication.screens()) - QPoint(28, 28)
        except ValueError:
            return
        start = self.last if self.last is not None and self.last != end else end + QPoint(-70, -60)
        self.last = end
        self.move(start)
        self.show()
        self.animation.setStartValue(start)
        self.animation.setEndValue(end)
        self.animation.start()
        self.done = done
        self.timer.start(650)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(QPen(QColor("#082036"), 5))
        p.drawEllipse(QPoint(28, 28), 13, 13)
        p.setPen(QPen(QColor("#42f5df"), 3))
        p.drawEllipse(QPoint(28, 28), 13, 13)
        p.setPen(QPen(QColor("#082036"), 2))
        p.setBrush(QColor("#42f5df"))
        p.drawPolygon(QPolygon([QPoint(28, 28), QPoint(52, 38), QPoint(42, 41),
                                QPoint(38, 52)]))
        p.end()
