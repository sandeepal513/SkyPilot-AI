"""Screen capture, JPEG encoding for the cloud, and text location (OCR)."""
import threading

ocr_lock = threading.Lock()
_engine = None
_previous = {}


def capture_primary():
    import mss
    import numpy as np

    with mss.mss() as sct:
        mon = sct.monitors[1]
        img = np.array(sct.grab(mon))[:, :, :3]   # BGRA -> BGR
        return img, mon["left"], mon["top"]


def capture_jpeg_b64(max_width: int = 1280, quality: int = 70):
    """Returns (base64 JPEG, digest). The digest changes only when the picture changes.
    The screenshot stays in memory; nothing is written to disk."""
    import base64
    import hashlib
    import io

    import mss
    from PIL import Image

    with mss.mss() as sct:
        shot = sct.grab(sct.monitors[1])
        img = Image.frombytes("RGB", shot.size, shot.rgb)
    if img.width > max_width:
        img = img.resize((max_width, round(img.height * max_width / img.width)))
    digest = hashlib.sha1(img.tobytes()).hexdigest()
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=quality)
    return base64.b64encode(buf.getvalue()).decode("ascii"), digest


def recognize(image, ox, oy):
    """Preserve confidence and complete OCR rectangles, including negative origins."""
    global _engine
    import math
    from rapidocr_onnxruntime import RapidOCR
    from tools.targets import Region

    if _engine is None:
        _engine = RapidOCR(use_angle_cls=False)
    result, _ = _engine(image)
    for box, text, score in (result or []):
        try:
            confidence = float(score)
        except (TypeError, ValueError):
            continue
        if not 0.5 <= confidence <= 1 or not str(text).strip():
            continue
        xs, ys = zip(*box)
        bounds = (ox + math.floor(min(xs)), oy + math.floor(min(ys)),
                  ox + math.ceil(max(xs)), oy + math.ceil(max(ys)))
        yield Region(str(text).strip(), bounds, confidence)


def scan_screen():
    import hashlib
    import mss
    import numpy as np

    # Capture each display at native resolution. Cache only digests and OCR
    # results from the last scan. A single changed pixel invalidates that display.
    frames = {}
    with mss.mss() as sct:
        for mon in sct.monitors[1:]:
            shot = sct.grab(mon)
            key = (mon["left"], mon["top"], shot.width, shot.height,
                   hashlib.blake2b(shot.raw, digest_size=16).digest())
            frames[key] = shot
    current = {}
    for key, shot in frames.items():
        current[key] = (_previous[key] if key in _previous else
                        list(recognize(np.array(shot)[:, :, :3], key[0], key[1])))
    _previous.clear()
    _previous.update(current)
    lines = [line for group in current.values() for line in group]
    return sorted(lines, key=lambda line: line.point[::-1])


def read_screen_text(limit=30, goal="", lines=None):
    """Keep the prompt bounded, prioritizing relevant labels anywhere on screen."""
    from tools.targets import words
    lines = scan_screen() if lines is None else list(lines)
    hints = words(goal)
    if hints:
        lines.sort(key=lambda line: -len(words(line.text) & hints))
    return [{"text": line.text[:60], "x": line.point[0], "y": line.point[1],
             "box": line.box} for line in lines[:limit]]




def wait_for_screen(stopped, timeout=1.25):
    """Sample locally after input until the foreground image settles or time runs out."""
    import time
    import mss
    from PIL import Image, ImageChops
    from tools.windows import foreground_rect

    deadline = time.monotonic() + timeout
    previous = None
    steady = 0
    with mss.mss() as capture:
        while not stopped() and time.monotonic() < deadline:
            display = capture.monitors[0]
            left, top = display["left"], display["top"]
            right, bottom = left + display["width"], top + display["height"]
            rect = foreground_rect()
            if rect:
                left, top = max(left, rect[0]), max(top, rect[1])
                right, bottom = min(right, rect[2]), min(bottom, rect[3])
            if right <= left or bottom <= top:
                return
            shot = capture.grab((left, top, right, bottom))
            frame = Image.frombytes("RGB", shot.size, shot.rgb).resize((96, 54)).convert("L")
            if previous is not None:
                diff = ImageChops.difference(previous, frame).histogram()
                steady = steady + 1 if sum(diff[12:]) < 26 else 0
                if steady >= 2:
                    return
            previous = frame
            time.sleep(.1)
