"""Folder creation inside approved locations only. Never deletes or overwrites anything."""
import os
import re
import subprocess
import sys
from pathlib import Path

INVALID_NAME = re.compile(r'[<>:"|?*\x00-\x1f]')


def _first_existing(candidates, default: Path) -> Path:
    for c in candidates:
        if c.exists():
            return c
    return default


def allowed_roots() -> dict:
    home = Path.home()
    roots = {
        "desktop": _first_existing([home / "Desktop", home / "OneDrive" / "Desktop"], home / "Desktop"),
        "documents": _first_existing([home / "Documents", home / "OneDrive" / "Documents"], home / "Documents"),
        "downloads": home / "Downloads",
    }
    if sys.platform == "win32":
        import winreg
        # Explorer follows redirection even when the old directory still exists.
        names = {"desktop": "Desktop", "documents": "Personal",
                 "downloads": "{374DE290-123F-4565-9164-39C4925E467B}"}
        key = r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders"
        for location, name in names.items():
            try:
                with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key) as handle:
                    path = Path(os.path.expandvars(winreg.QueryValueEx(handle, name)[0]))
                if path.is_absolute():
                    roots[location] = path
            except OSError:
                continue
    return roots


def resolve_folder(path, roots: dict) -> Path:
    """'Desktop/Projects' -> <Desktop>/Projects. A bare 'Projects' goes on the Desktop.
    Absolute paths, drive letters and '..' are refused."""
    if not isinstance(path, str) or not path.strip():
        raise ValueError("folder path must be text")
    if len(path) > 200:
        raise ValueError("folder path is too long")
    if path.startswith(("/", "\\")) or re.match(r"^[A-Za-z]:", path.strip()):
        raise ValueError("give a folder name or a place such as Desktop/Name, not a full path")
    parts = [p.strip() for p in path.replace("\\", "/").split("/") if p.strip()]
    if not parts:
        raise ValueError("folder needs a name")
    if any(p in (".", "..") for p in parts):
        raise ValueError("'..' is not allowed in folder paths")
    if parts[0].lower() in roots:
        base = roots[parts[0].lower()]
        parts = parts[1:]
    else:
        base = roots["desktop"]
    if not parts:
        raise ValueError("folder needs a name after the location")
    for p in parts:
        if INVALID_NAME.search(p):
            raise ValueError(f"'{p}' has characters that are not allowed in a folder name")
    target = base.joinpath(*parts)
    if base.resolve() not in target.resolve().parents:
        raise ValueError("folder must be inside an allowed location")
    return target


def make_folder(target: Path) -> bool:
    """Returns True if created, False if a folder already existed. Raises on conflicts."""
    if target.exists():
        if target.is_dir():
            return False
        raise FileExistsError(f"'{target.name}' already exists and is not a folder")
    if not target.parent.exists():
        raise FileNotFoundError(f"location '{target.parent}' does not exist")
    target.mkdir()
    return True


ALLOWED_EXTENSIONS = (".txt", ".md", ".csv", ".json", ".log")


def resolve_file(path, roots: dict) -> Path:
    """Same location rules as folders. A name without an extension gets .txt."""
    target = resolve_folder(path, roots)
    if not target.suffix:
        target = target.with_suffix(".txt")
    if target.suffix.lower() not in ALLOWED_EXTENSIONS:
        raise ValueError(f"file type '{target.suffix}' is not allowed; use one of {', '.join(ALLOWED_EXTENSIONS)}")
    return target


def make_file(target: Path, text: str = "") -> bool:
    """Creates a new file. Returns False and changes nothing if the file already exists."""
    if not target.parent.exists():
        raise FileNotFoundError(f"location '{target.parent}' does not exist")
    try:
        with open(target, "x", encoding="utf-8") as f:   # 'x' = create only, never overwrite
            f.write(text)
        return True
    except FileExistsError:
        if target.is_file():
            return False
        raise


def reveal(path: Path) -> None:
    """Opens File Explorer with the new item selected, so you can see it appear. Windows only."""
    if sys.platform != "win32":
        return
    subprocess.Popen(["explorer", f"/select,{path}"])
