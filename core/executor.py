"""Runs one validated action after the final policy, approval and focus checks."""
import time
from dataclasses import dataclass

from core.actions import Action
from core.config import Config
from core.verifier import window_matches
from memory.learning import DEFAULT_TIMING
from tools.files import make_file, make_folder, reveal
from tools.targets import Clarify
from safety.emergency_stop import EmergencyStop
from safety.permissions import Permissions


@dataclass
class StepResult:
    ok: bool
    message: str
    clarify: bool = False


class Executor:
    def __init__(self, config: Config, perms: Permissions, backend,
                 stop: EmergencyStop, approver, learner=None):
        self.config = config
        self.perms = perms
        self.backend = backend
        self.stop = stop
        self.approver = approver      # callable(Action) -> bool
        self.learner = learner        # optional; supplies learned timings and launch routes
        self.events = []              # outcomes of this task, read by the learner
        self.active_app = None
        self.created_file = None
        self.editing_file = None

    def execute(self, action: Action) -> StepResult:
        if self.stop.is_set():
            return StepResult(False, "stopped before action")
        if self.config.require_approval and action.tool != "wait":
            if not self.approver(action):
                return StepResult(False, "denied by user")
            if self.stop.is_set():
                return StepResult(False, "stopped before action")
        try:
            return self._dispatch(action)
        except Clarify as exc:
            return StepResult(False, str(exc), clarify=True)
        except Exception as exc:  # e.g. pyautogui FailSafeException
            return StepResult(False, f"error: {exc}")

    def _dispatch(self, action: Action) -> StepResult:
        tool, args = action.tool, action.args
        if tool == "open_application":
            return self._open(args["name"])
        if tool == "close_application":
            return self._close(args["name"])
        if tool == "create_project":
            path = args["path"]
            target = self.perms.resolve_folder(path)
            if target.exists():
                raise Clarify(f"{target} already exists. No files were changed.")
            self._create_folder(path)
            if self.stop.is_set():
                return StepResult(False, "Stopped after creating the folder.")
            if not target.is_dir() or any(target.iterdir()):
                raise Clarify(f"Could not confirm an empty project folder at {target}.")
            try:
                opened = self._open("Antigravity IDE")
                if not opened.ok:
                    raise Clarify(opened.message)
                self.backend.pointer("open_project", target)
            except Exception as exc:
                raise Clarify(f"Created {target}. Could not verify opening it in Antigravity IDE. {exc}") from exc
            return StepResult(True, f"Opened the new project folder {target} in Antigravity IDE.")
        if tool == "take_photo":
            opened = self._open("Camera")
            if not opened.ok:
                raise Clarify(opened.message)
            photo = self.backend.pointer("take_photo")
            return StepResult(True, f"Saved photo to {photo}")
        if tool == "search_edge":
            query = args["query"]
            self.backend.pointer("search_edge", query)
            return StepResult(True, f"Opened Google search results for '{query}' in Edge.")
        if tool == "type_chrome":
            self.backend.pointer("search", args["query"], False)
            return StepResult(True, "Typed in Chrome's address bar without submitting.")
        if tool == "search_chrome":
            query = args["query"]
            if self.backend.search_chrome(query, self.stop.is_set):
                return StepResult(True, f"Opened Google search results for '{query}' in Chrome.")
            return StepResult(False, f"Sent '{query}' to Chrome, but I couldn't confirm the results page.",
                              clarify=True)
        if tool == "create_folder":
            return self._create_folder(args["path"])
        if tool == "show_desktop":
            self.backend.show_desktop()
            return StepResult(True, "showed the desktop")
        if tool == "click_text":
            message = self.backend.click_label(args["text"], args.get("double", False),
                                               self.stop.is_set)
            return StepResult(True, message)
        if tool == "open_created_file":
            target = self.created_file
            if not target or target.suffix.lower() != ".txt" or not target.is_file() or target.is_symlink():
                raise Clarify("No new text file was created in this task.")
            opened = self._open("Notepad")
            if not opened.ok:
                raise Clarify(opened.message)
            self.backend.pointer("open_text", target)
            self.editing_file = target
            return StepResult(True, f"Opened {target} in Notepad")
        if tool == "create_file":
            return self._create_file(args["path"], args.get("text", ""))
        if tool == "wait":
            if self.stop.wait(float(args["seconds"])):
                return StepResult(False, "stopped during wait")
            return StepResult(True, f"waited {args['seconds']}s")
        if tool in ("type_text", "press_key"):
            if self.active_app is None:
                return StepResult(False, "no application opened yet")
            if not window_matches(self.active_app["name"], self.backend.foreground_title()):
                return StepResult(False, "wrong window focused; input not sent")
            if self.editing_file and self.active_app["name"].casefold() == "notepad":
                from tools.pointer import matches_document
                if not matches_document(self.backend.foreground_title(), self.editing_file):
                    raise Clarify("The active Notepad document changed. Input stopped.")
            if tool == "type_text":
                self.backend.type_text(args["text"])
                return StepResult(True, "text typed")
            self.backend.press_key(args["key"])
            return StepResult(True, f"pressed {args['key']}")
        return StepResult(True, tool)

    def _visual_create(self, target, folder, text=""):
        if not self.config.explorer_creation or target.exists():
            return False
        for location, root in self.perms.roots.items():
            if target.is_relative_to(root):
                from tools.explorer import create
                create(target, location.capitalize(), folder, self.stop.is_set, root, text)
                return True
        return False

    def _create_folder(self, path: str) -> StepResult:
        target = self.perms.resolve_folder(path)
        if self._visual_create(target, True):
            return StepResult(True, f"created folder {target}")
        created = make_folder(target)
        if created:
            self._show(target)
        return StepResult(True, f"created folder {target}" if created else f"folder already exists: {target}")

    def _create_file(self, path: str, text: str = "") -> StepResult:
        target = self.perms.resolve_file(path)
        self.created_file = None
        if self._visual_create(target, False, text):
            self.created_file = target
            return StepResult(True, f"created file {target}")
        created = make_file(target, text)
        if created:
            self.created_file = target
        if created and target.parent != self.perms.roots.get("desktop"):
            self._show(target)
        return StepResult(True, f"created file {target}" if created
                          else f"file already exists, nothing changed: {target}")

    def _show(self, target) -> None:
        if self.config.show_results:
            try:
                reveal(target)
            except OSError:
                pass

    def _timing(self, key: str) -> float:
        return self.learner.timing[key] if self.learner else DEFAULT_TIMING[key]

    def _open(self, query: str) -> StepResult:
        entry = self.perms.resolve(query)
        name = entry["name"]
        if self.config.mouse_commands and name.casefold() == "google chrome":
            self.backend.pointer("open_chrome")
            self.active_app = entry
            return StepResult(True, "Chrome is ready with the address bar visible.")
        existing = self.backend.find_windows(name) if self.backend else []
        if existing:                                    # already open: bring it forward, don't launch a copy
            if self.config.mouse_commands:
                self.backend.pointer("focus", existing[0][0], name)
            else:
                self.backend.focus_window(existing[0][0])
            if self._wait_for_focus(name, 3):
                self.active_app = entry
                return StepResult(True, f"{name} is already open and in focus")
        if self.stop.is_set():
            return StepResult(False, 'stopped')
        started = time.monotonic()
        prefer_direct = self.learner is not None and self.learner.prefers_direct(name)
        use_direct = (not self.config.mouse_commands and bool(entry["launch"])
                      and (self.config.launch_method == "direct" or prefer_direct))

        search_failed = False
        if use_direct:
            method = "direct"
            self.backend.launch_entry(entry)
        else:
            method = "search"
            self.backend.search_and_launch(name, settle=self._timing("search_wait"))
        timeout = self._timing("focus_wait")
        ok = self._wait_for_focus(name, timeout)
        if not ok and method == "search" and not self.stop.is_set():
            search_failed = True
            if entry["launch"] and not self.config.mouse_commands:
                method = "shortcut"              # fall back to the shortcut
                self.backend.launch_entry(entry)
                ok = self._wait_for_focus(name, timeout)

        self.events.append({
            "event": "open", "app": name, "query": query, "method": method, "ok": ok,
            "search_failed": search_failed, "timeout": not ok,
            "seconds": round(time.monotonic() - started, 2),
        })
        if ok:
            self.active_app = entry
            return StepResult(True, f"{name} is in focus")
        return StepResult(False, f"{name} did not come to focus")

    def _close(self, query: str) -> StepResult:
        entry = self.perms.resolve(query)
        name = entry["name"]
        windows = self.backend.find_windows(name)
        if not windows:
            return StepResult(False, f"no open window for {name}")
        for hwnd, _title in windows:
            if self.stop.is_set():
                return StepResult(False, 'stopped')
            if self.config.mouse_commands:
                self.backend.pointer("close", hwnd, name)
            else:
                self.backend.request_close(hwnd)
        end = time.monotonic() + 5
        while time.monotonic() < end and not self.stop.is_set():
            if not self.backend.find_windows(name):
                if self.active_app and self.active_app["name"] == name:
                    self.active_app = None
                self.events.append({"event": "close", "app": name, "ok": True})
                return StepResult(True, f"closed {name}")
            time.sleep(0.25)
        self.events.append({"event": "close", "app": name, "ok": False})
        return StepResult(False, f"{name} is still open (it may be asking to save)")

    def _wait_for_focus(self, name: str, seconds: float) -> bool:
        end = time.monotonic() + seconds
        while time.monotonic() < end and not self.stop.is_set():
            if window_matches(name, self.backend.foreground_title()):
                return True
            time.sleep(0.25)
        return False

