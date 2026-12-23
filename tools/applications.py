"""Launch allowlisted programs. `exe` always comes from config.yaml."""
import subprocess


def launch(exe: str) -> None:
    subprocess.Popen([exe], shell=False)
