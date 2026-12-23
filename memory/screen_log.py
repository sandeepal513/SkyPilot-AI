"""Local per-command screenshot timeline. No network calls or idle recording."""
from datetime import datetime
from html import escape
import hashlib
import threading
from uuid import uuid4


def capture_desktop():
    import io
    import mss
    from PIL import Image
    from tools.windows import foreground_title

    with mss.mss() as desktop:
        shot = desktop.grab(desktop.monitors[0])
        image = Image.frombytes("RGB", shot.size, shot.rgb)
    stream = io.BytesIO()
    image.save(stream, format="JPEG", quality=85, subsampling=0)
    return stream.getvalue(), foreground_title()


class ScreenLog:
    def __init__(self, logs, goal, stopped, interval=1.0, capture=None):
        stamp = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
        self.directory = logs / "commands" / f"{stamp}_{uuid4().hex[:8]}"
        self.index = self.directory / "index.html"
        self.relative = self.index.relative_to(logs).as_posix()
        self.stopped = stopped
        self.interval = interval
        self.capture = capture or capture_desktop
        self.closed = threading.Event()
        self.lock = threading.Lock()
        self.previous = None
        self.image_name = ""
        self.count = 0
        self.errors = 0
        self.directory.mkdir(parents=True, exist_ok=False)
        self.index.write_text(
            '<!doctype html><html lang="en"><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width,initial-scale=1">'
            '<meta http-equiv="Content-Security-Policy" content="default-src &apos;none&apos;; '
            'img-src &apos;self&apos; file:; style-src &apos;unsafe-inline&apos;">'
            '<title>SkyPilot command review</title><style>'
            'body{font:16px/1.5 system-ui;background:#101720;color:#e4eef8;'
            'max-width:1060px;margin:auto;padding:24px;overflow-wrap:anywhere}'
            'h1{font-size:24px}h2{font-size:17px;margin:0}time,small{color:#98b5c9}'
            'section{border-top:1px solid #354453;padding:18px 0}'
            'img{display:block;width:100%;height:auto;margin-top:12px;border-radius:8px}'
            'a{color:#77e2cf}p{margin:6px 0}</style><body>'
            f'<small>SkyPilot / {stamp}</small><h1>{escape(goal)}</h1>', encoding="utf-8")
        self.frame("Start")
        self.worker = threading.Thread(target=self._watch, daemon=True, name="command-screen-log")
        self.worker.start()

    def _append(self, content):
        try:
            with self.index.open("a", encoding="utf-8") as file:
                file.write(content + "\n")
        except OSError:
            self.errors += 1

    def _watch(self):
        while not self.closed.wait(self.interval) and not self.stopped():
            self.frame("Live", live=True)

    def frame(self, label, detail="", live=False):
        with self.lock:
            if self.closed.is_set() or self.stopped():
                return
            stamp = datetime.now().strftime("%H:%M:%S.%f")[:-3]
            try:
                data, window = self.capture()
                if self.stopped() or self.closed.is_set():
                    return
                digest = hashlib.blake2b(data, digest_size=16).digest()
                if digest == self.previous and live:
                    return
                if digest != self.previous:
                    self.count += 1
                    name = f"{self.count:04d}.jpg"
                    (self.directory / name).write_bytes(data)
                    self.image_name = name
                    self.previous = digest
                image = (f'<small>{escape(window or "")}</small>'
                         f'<a href="{self.image_name}"><img loading="lazy" src="{self.image_name}" '
                         f'alt="{escape(label)}"></a>')
            except Exception as exc:
                self.errors += 1
                image = f"<p>Screenshot unavailable ({type(exc).__name__})</p>"
            self._append(f'<section><time>{stamp}</time><h2>{escape(label)}</h2>'
                         f'<p>{escape(detail)}</p>{image}</section>')

    def finish(self, status, detail):
        self.closed.set()
        self.worker.join(timeout=1)
        self._append(f'<section><h2>Result / {escape(status)}</h2><p>{escape(detail)}</p>'
                     f'<small>{self.count} images, {self.errors} capture or log errors</small>'
                     '</section></body></html>')
