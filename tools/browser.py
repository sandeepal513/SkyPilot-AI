"""Send a search to Chrome without interacting with the active web page."""
import os
from pathlib import Path
import subprocess
from urllib.parse import urlencode


def chrome_executable():
    import winreg

    key = r"Software\Microsoft\Windows\CurrentVersion\App Paths\chrome.exe"
    for hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        try:
            with winreg.OpenKey(hive, key) as handle:
                path = Path(winreg.QueryValueEx(handle, "")[0].strip('"'))
            if path.is_absolute() and path.name.lower() == "chrome.exe" and path.is_file():
                return path
        except OSError:
            continue
    for root in ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA"):
        if root in os.environ:
            path = Path(os.environ[root]) / "Google/Chrome/Application/chrome.exe"
            if path.is_file():
                return path
    raise FileNotFoundError("Google Chrome could not be located on this computer.")


def submit_search(query):
    url = "https://www.google.com/search?" + urlencode({"q": query})
    subprocess.Popen([str(chrome_executable()), url])
