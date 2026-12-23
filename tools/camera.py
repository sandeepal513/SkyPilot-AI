"""Verify a new Camera Roll image by filename and size without reading photos."""
import os
from pathlib import Path


def roll_folders():
    home = Path.home()
    roots = {home / "Pictures" / "Camera Roll"}
    for key in ("OneDrive", "OneDriveConsumer", "OneDriveCommercial"):
        if os.getenv(key):
            roots.add(Path(os.environ[key]) / "Pictures" / "Camera Roll")
    if os.name == "nt":
        import winreg
        user_folders = r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders"
        for name in ("My Pictures", "{AB5FB87B-7CE2-4F83-915D-550846C9537B}"):
            try:
                with winreg.OpenKey(winreg.HKEY_CURRENT_USER, user_folders) as key:
                    path = Path(os.path.expandvars(winreg.QueryValueEx(key, name)[0]))
                if path.is_absolute():
                    roots.add(path / "Camera Roll" if name == "My Pictures" else path)
            except OSError:
                continue
    return roots


def camera_files():
    files = set()
    for folder in roll_folders():
        try:
            for path in folder.iterdir():
                if path.suffix.lower() in (".jpg", ".jpeg", ".png", ".heic") and path.is_file() and path.stat().st_size:
                    files.add(path)
        except FileNotFoundError:
            continue
    return files
