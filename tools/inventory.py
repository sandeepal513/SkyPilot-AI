"""Find installed software on Windows: Start menu shortcuts, Store apps, registry uninstall list."""
import json
import os
import subprocess
import sys
from pathlib import Path

UNINSTALL_PATHS = [
    r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall",
    r"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall",
]
NOISE = ("redistributable", "hotfix", "update for", "security update")


def make_entry(name: str, source: str, launch=None, target=None) -> dict:
    return {"name": name.strip(), "source": source, "launch": launch, "target": target}


def merge_entries(entries: list) -> list:
    """One entry per app name; keep the version that has a launch target."""
    merged = {}
    for e in entries:
        key = e["name"].lower()
        if not key:
            continue
        old = merged.get(key)
        if old is None or (old["target"] is None and e["target"] is not None):
            merged[key] = e
    return sorted(merged.values(), key=lambda e: e["name"].lower())


def parse_store_apps(text: str) -> list:
    try:
        data = json.loads(text)
    except ValueError:
        return []
    if isinstance(data, dict):
        data = [data]
    return [make_entry(d["Name"], "store", "uwp", d["AppID"])
            for d in data if d.get("Name") and d.get("AppID")]


def scan_start_menu() -> list:
    out = []
    for root in (os.environ.get("ProgramData", ""), os.environ.get("APPDATA", "")):
        if not root:
            continue
        base = Path(root) / "Microsoft" / "Windows" / "Start Menu" / "Programs"
        if not base.exists():
            continue
        for lnk in base.rglob("*.lnk"):
            if "uninstall" not in lnk.stem.lower():
                out.append(make_entry(lnk.stem, "start_menu", "lnk", str(lnk)))
    return out


def scan_store_apps() -> list:
    if sys.platform != "win32":
        return []
    try:
        proc = subprocess.run(
            ["powershell", "-NoProfile", "-Command", "Get-StartApps | ConvertTo-Json -Compress"],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60,
        )
    except (OSError, subprocess.TimeoutExpired):
        return []
    return parse_store_apps(proc.stdout)


def scan_registry() -> list:
    if sys.platform != "win32":
        return []
    import winreg

    def value(key, name):
        try:
            return winreg.QueryValueEx(key, name)[0]
        except OSError:
            return None

    out = []
    for hive in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
        for path in UNINSTALL_PATHS:
            try:
                root = winreg.OpenKey(hive, path)
            except OSError:
                continue
            i = 0
            while True:
                try:
                    sub = winreg.EnumKey(root, i)
                except OSError:
                    break
                i += 1
                try:
                    with winreg.OpenKey(root, sub) as k:
                        name = value(k, "DisplayName")
                        if not name or value(k, "SystemComponent") == 1:
                            continue
                        if any(word in name.lower() for word in NOISE):
                            continue
                        out.append(make_entry(str(name), "registry"))
                except OSError:
                    continue
            root.Close()
    return out


def scan_all() -> list:
    return merge_entries(scan_start_menu() + scan_store_apps() + scan_registry())


def save_catalog(entries: list, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(entries, indent=2, ensure_ascii=False), encoding="utf-8")


def load_catalog(path: Path) -> list:
    if not path.exists():
        return []
    return json.loads(path.read_text(encoding="utf-8"))
