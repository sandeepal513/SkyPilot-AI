"""What SkyPilot learns from its own results.

  logs/lessons.json       structured state the code reads
  logs/what_i_learned.md  the same lessons, written for you to read

The learner only adjusts preferences the code already allows: name aliases, wait times
inside fixed bounds, and which launch route to prefer for an app. It never adds apps,
unblocks apps or changes safety rules.
"""
import difflib
import json
import re
import time
from pathlib import Path

from core.resolver import normalise

DEFAULT_TIMING = {"search_wait": 1.2, "focus_wait": 8.0}
TIMING_BOUNDS = {"search_wait": (0.6, 3.0), "focus_wait": (4.0, 15.0)}
MAX_LESSONS = 200
MAX_HISTORY = 100


def _now() -> str:
    return time.strftime("%Y-%m-%d %H:%M")


def _clamp(key: str, value: float) -> float:
    lo, hi = TIMING_BOUNDS[key]
    return round(min(hi, max(lo, value)), 2)


def _alias_candidates(query: str, goal: str, app: str, aliases: dict) -> list:
    """Words the user typed that are close to the app name but not exactly it."""
    target = normalise(app)
    words = set(re.findall(r"[a-z0-9]+", goal.lower())) | {normalise(query)}
    found = []
    for w in words:
        if len(w) < 3 or w == target or w in target.split() or w in aliases:
            continue
        if difflib.SequenceMatcher(None, w, target).ratio() >= 0.7:
            found.append(w)
    return sorted(found)


class Learner:
    def __init__(self, lessons_path: Path, notes_path: Path):
        self.lessons_path = lessons_path
        self.notes_path = notes_path
        self.data = self._load()

    def _load(self) -> dict:
        data = {}
        if self.lessons_path.exists():
            try:
                data = json.loads(self.lessons_path.read_text(encoding="utf-8"))
            except ValueError:
                data = {}
        data.setdefault("aliases", {})
        data.setdefault("apps", {})
        data.setdefault("timing", {})
        for k, v in DEFAULT_TIMING.items():
            data["timing"].setdefault(k, v)
        data.setdefault("lessons", [])
        data.setdefault("history", [])
        return data

    def save(self) -> None:
        self.lessons_path.parent.mkdir(parents=True, exist_ok=True)
        self.lessons_path.write_text(json.dumps(self.data, indent=2, ensure_ascii=False), encoding="utf-8")
        self.notes_path.write_text(self.markdown(), encoding="utf-8")

    # ----- read side -----
    @property
    def timing(self) -> dict:
        return dict(self.data["timing"])

    def alias_map(self) -> dict:
        return dict(self.data["aliases"])

    def prefers_direct(self, app: str) -> bool:
        return bool(self.data["apps"].get(app.lower(), {}).get("prefer_direct"))

    def prompt_notes(self) -> list:
        notes = [f"'{a}' means the app '{t}'" for a, t in self.data["aliases"].items()]
        notes += [f"{i['app']}: open it from its shortcut (search missed it before)"
                  for i in self.data["apps"].values() if i.get("prefer_direct")]
        return notes[:50]

    # ----- write side -----
    def _note(self, text: str) -> None:
        self.data["lessons"].insert(0, {"time": _now(), "lesson": text})
        del self.data["lessons"][MAX_LESSONS:]

    def _app(self, name: str) -> dict:
        return self.data["apps"].setdefault(name.lower(), {
            "app": name, "opened_ok": 0, "opened_failed": 0, "search_failed": 0,
            "closed_ok": 0, "closed_failed": 0,
        })

    def teach_alias(self, alias: str, app: str) -> None:
        self.data["aliases"][normalise(alias)] = app
        self._note(f"You taught me: '{alias}' means {app}.")
        self.save()

    def learn(self, goal: str, events: list, status: str) -> None:
        for ev in events:
            if ev["event"] == "open":
                self._learn_open(ev, goal)
            elif ev["event"] == "close":
                self._learn_close(ev)
        self.data["history"].insert(0, {"time": _now(), "goal": goal, "status": status})
        del self.data["history"][MAX_HISTORY:]
        self.save()

    def _learn_open(self, ev: dict, goal: str) -> None:
        app, t = ev["app"], self.data["timing"]
        info = self._app(app)
        if ev["search_failed"]:
            info["search_failed"] += 1
            t["search_wait"] = _clamp("search_wait", t["search_wait"] + 0.3)
        if ev["ok"]:
            info["opened_ok"] += 1
            if ev["method"] == "search" and not ev["search_failed"]:
                t["search_wait"] = _clamp("search_wait", t["search_wait"] - 0.05)
            if ev["method"] == "shortcut" and info["search_failed"] >= 2 and not info.get("prefer_direct"):
                info["prefer_direct"] = True
                self._note(f"Search missed {app} twice, so I now open it from its shortcut.")
            for word in _alias_candidates(ev["query"], goal, app, self.data["aliases"]):
                self.data["aliases"][word] = app
                self._note(f"Learned: '{word}' means {app}.")
        else:
            info["opened_failed"] += 1
            if ev["timeout"]:
                t["focus_wait"] = _clamp("focus_wait", t["focus_wait"] + 1.0)

    def _learn_close(self, ev: dict) -> None:
        info = self._app(ev["app"])
        if ev["ok"]:
            info["closed_ok"] += 1
        else:
            info["closed_failed"] += 1
            if info["closed_failed"] in (1, 3):
                self._note(f"{ev['app']} did not close on the first try. It may be showing a save prompt.")

    def markdown(self) -> str:
        t = self.data["timing"]
        lines = [
            "# What SkyPilot AI has learned", "", f"Updated: {_now()}", "",
            "## Current settings",
            f"- Wait after pressing Win and typing: {t['search_wait']} s",
            f"- Wait for a window to come to focus: {t['focus_wait']} s",
            "", "## Name aliases",
        ]
        lines += [f"- \"{a}\" means {p}" for a, p in sorted(self.data["aliases"].items())] or ["- none yet"]
        lines += ["", "## App notes"]
        for info in sorted(self.data["apps"].values(), key=lambda i: i["app"].lower()):
            extra = " Opens from its shortcut (search missed it)." if info.get("prefer_direct") else ""
            lines.append(
                f"- {info['app']}: opened {info['opened_ok']} ok / {info['opened_failed']} failed; "
                f"closed {info.get('closed_ok', 0)} ok / {info.get('closed_failed', 0)} failed.{extra}"
            )
        if not self.data["apps"]:
            lines.append("- none yet")
        lines += ["", "## Lesson log (newest first)"]
        lines += [f"- {l['time']}: {l['lesson']}" for l in self.data["lessons"]] or ["- none yet"]
        lines += ["", "## Recent tasks"]
        lines += [f"- {h['time']}: \"{h['goal']}\" -> {h['status']}" for h in self.data["history"][:10]] or ["- none yet"]
        return "\n".join(lines) + "\n"
