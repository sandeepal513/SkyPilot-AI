"""Window helpers via ctypes (no extra packages). Safe to import on any OS."""
import sys

WM_CLOSE = 0x0010


def _user32():
    import ctypes
    from ctypes import wintypes

    u = ctypes.windll.user32
    u.GetForegroundWindow.restype = wintypes.HWND
    return u


def _title(u, hwnd) -> str:
    import ctypes

    n = u.GetWindowTextLengthW(hwnd)
    buf = ctypes.create_unicode_buffer(n + 1)
    u.GetWindowTextW(hwnd, buf, n + 1)
    return buf.value


def foreground_title() -> str:
    if sys.platform != "win32":
        return ""
    u = _user32()
    return _title(u, u.GetForegroundWindow())


def visible_windows() -> list:
    """[(hwnd, title)] for every visible window with a title."""
    if sys.platform != "win32":
        return []
    import ctypes
    from ctypes import wintypes

    u = _user32()
    found = []
    EnumProc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def cb(hwnd, _lparam):
        if u.IsWindowVisible(hwnd):
            title = _title(u, hwnd)
            if title.strip():
                found.append((hwnd, title))
        return True

    u.EnumWindows(EnumProc(cb), 0)
    return found


def window_rect(hwnd):
    """(left, top, right, bottom) in screen pixels, or None."""
    if sys.platform != "win32" or not hwnd:
        return None
    import ctypes
    from ctypes import wintypes

    rect = wintypes.RECT()
    if not _user32().GetWindowRect(hwnd, ctypes.byref(rect)):
        return None
    return rect.left, rect.top, rect.right, rect.bottom


def foreground_rect():
    if sys.platform != "win32":
        return None
    return window_rect(_user32().GetForegroundWindow())


def request_close(hwnd) -> None:
    """Asks the window to close, like clicking its X. Unsaved-changes prompts still appear."""
    _user32().PostMessageW(hwnd, WM_CLOSE, 0, 0)


def focus_window(hwnd):
    """Request foreground activation without clicking arbitrary window contents."""
    from ctypes import wintypes
    u = _user32()
    handle = wintypes.HWND(hwnd)
    if u.IsIconic(handle):
        u.ShowWindow(handle, 9)  # SW_RESTORE
    return bool(u.SetForegroundWindow(handle))
