"""Rule-based stand-in for a model. Handles simple requests, no AI server needed.
It is deliberately narrow: for free-form language, use the Groq or Ollama provider."""
import difflib
import json
import re
from datetime import datetime

OPEN_WORDS = ["open", "launch", "start", "run"]
CLOSE_WORDS = ["close", "quit", "exit", "kill"]
# Ordinary words that must never be matched to an app name.
INTENT_WORDS = {
    "create", "make", "new", "folder", "file", "desktop", "documents", "downloads",
    "type", "write", "save", "text", "open", "close", "start", "run", "launch", "quit",
    "exit", "kill", "please", "named", "called", "again", "about", "there", "where",
}


def _act(tool: str, args: dict) -> str:
    return json.dumps({"tool": tool, "args": args, "expected_result": ""})


def _verb(goal: str):
    for word in re.findall(r"[a-z]+", goal.lower()):
        if word in CLOSE_WORDS or difflib.get_close_matches(word, CLOSE_WORDS, n=1, cutoff=0.7):
            return "close"
        if word in OPEN_WORDS or difflib.get_close_matches(word, OPEN_WORDS, n=1, cutoff=0.7):
            return "open"
    return None


def _find_app(goal: str, apps: list):
    lower = goal.lower()
    for app in sorted(apps, key=len, reverse=True):          # exact words first
        if re.search(rf"\b{re.escape(app.lower())}\b", lower):
            return app
    lowered = {a.lower(): a for a in apps}
    for word in re.findall(r"[a-z0-9]+", lower):              # then close typos of long words only
        if word in INTENT_WORDS or len(word) < 5:
            continue
        match = difflib.get_close_matches(word, list(lowered), n=1, cutoff=0.85)
        if match:
            return lowered[match[0]]
    return None


def _folder_request(goal: str):
    """Returns (path, location, name) for a 'create a folder' request, or None."""
    lower = goal.lower()
    if not (re.search(r"\b(create|make|new)\b", lower) and re.search(r"\bfolder\b", lower)):
        return None
    quoted = re.search(r"[\"']([^\"']+)[\"']", goal)
    named = re.search(r"\b(?:named|called)\s+([A-Za-z0-9 _.\-]+?)(?:\s+(?:on|in)\b|$)", goal, re.I)
    name = (quoted.group(1) if quoted else named.group(1) if named else "New Folder").strip()
    location = ("Documents" if "document" in lower
                else "Downloads" if "download" in lower else "Desktop")
    return f"{location}/{name}", location, name


class MockClient:
    def chat(self, messages: list) -> str:
        payload = json.loads(messages[-1]["content"])
        goal, history, apps = payload["goal"], payload["history"], payload["allowed_apps"]

        def ok(tool: str) -> bool:
            return any(h.get("tool") == tool and h.get("ok") for h in history)

        lower = goal.lower()
        click = re.fullmatch(r'(double[ -]?)?click (?:on )?"([^"]+)"(?: .*)?', goal.strip(), re.I)
        if click:
            if ok("click_text"):
                return _act("complete", {"text": "Activated the requested control."})
            return _act("click_text", {"text": click[2], "double": bool(click[1])})
        if re.search(r"\bwhat time\b|\btime is it\b", lower):
            return _act("answer", {"text": f"It is {datetime.now():%H:%M}."})
        if re.search(r"\bhow many (apps|programs)\b", lower):
            return _act("answer", {"text": f"I know {len(apps)} installed apps."})

        folder = _folder_request(goal)
        if folder:
            path, location, name = folder
            if not ok("create_folder"):
                return _act("create_folder", {"path": path})
            return _act("complete", {"text": f"Created the folder {name} on your {location}."})

        verb = _verb(goal)
        app = _find_app(goal, apps)
        quoted = re.search(r"[\"']([^\"']+)[\"']", goal)

        if verb == "close" and app:
            return _act("complete", {"text": f"Closed {app}."}) if ok("close_application") \
                else _act("close_application", {"name": app})
        if app and not ok("open_application"):
            return _act("open_application", {"name": app})
        if quoted and not ok("type_text"):
            return _act("type_text", {"text": quoted.group(1)})
        if app or quoted:
            return _act("complete", {"text": f"Opened {app}." if app else "Done."})
        return _act("clarify", {"question": "I did not understand that. Try: create a folder on desktop named Projects."})
