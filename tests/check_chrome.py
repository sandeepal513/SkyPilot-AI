"""Read-only integration test for currently visible Chrome windows."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools.accessibility import _pool, _hit
from tools.pointer import Pointer, choose_profile
from tools.windows import visible_windows


def check():
    import comtypes
    comtypes.CoInitializeEx(0)
    try:
        ui = Pointer(lambda: False)
        for hwnd, title in visible_windows():
            if not title.endswith("Google Chrome"):
                continue
            ui.hwnd = hwnd
            if title == "Google Chrome":
                names = ui.profile_cards()
                print("Profile count", len(names))
                assert names
                label = "Open " + choose_profile(names, Path.home().name) + " profile"
                point, identity = ui.find("Button", label)
                print("Matched local account", label.split()[1] == Path.home().name.split()[0])
                if hwnd == ui.chrome_window():
                    control, _ = _hit(ui.api, ui.u, point)
                    assert control and control.identity[1] == identity
                    print("Profile hit-test passed")
            else:
                print("Address bar",bool(ui.find("Edit","Address and search bar")))
                print("New tab",bool(ui.find("Button","New tab")))
    finally:
        comtypes.CoUninitialize()


if __name__ == "__main__":
    _pool.submit(check).result()
