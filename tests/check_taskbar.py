"""Opt-in, read-only Windows integration check. No clicks, typing or file creation."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools.accessibility import _pool
from tools.explorer import Explorer


def check():
    import comtypes
    comtypes.CoInitializeEx(0)
    try:
        ui = Explorer(lambda: False)
        ui.hwnd = ui.user.FindWindowW("Shell_TrayWnd", None)
        assert ui.hwnd, "No taskbar"
        from tools.accessibility import _hit
        for label in ("File Explorer", "Google Chrome", "Microsoft Edge", "Start"):
            found = ui.find("Button", label)
            assert found, f"{label} taskbar button not resolved"
            point, identity = found
            control, _ = _hit(ui.api, ui.u, point)
            assert control and control.identity[1] == identity, f"{label} covered or mismatched"
            print(label, "matched and hit-tested")
    finally:
        comtypes.CoUninitialize()


if __name__ == "__main__":
    _pool.submit(check).result()
