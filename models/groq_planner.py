"""Groq command decomposition, isolated from screen data and execution."""
import json

from models.groq_client import GroqClient
from models.session_keys import read_key


def build_divider(config, executor_client, stopped):
    key = read_key("GROQ_PLANNER_KEY_1")
    if not key:
        raise RuntimeError("Add GROQ_PLANNER_KEY_1 to .env for planning.")
    if key == executor_client.api_key:
        raise RuntimeError("Use distinct Groq keys for planning and execution.")
    client = GroqClient(key, config.cloud_text_model, config.cloud_vision_model,
                        min(20, config.timeout_seconds), attempts=1)
    return GroqPlanner(client, executor_client, config.max_steps, stopped)


class GroqPlanner:
    def __init__(self, primary, backup, max_steps, stopped=lambda: False):
        self.primary = primary
        self.backup = backup
        self.limit = max(1, max_steps // 2)
        self.stopped = stopped
        self.report = lambda message: None

    def _parse(self, body):
        steps = json.loads(body)["steps"]
        if (not isinstance(steps, list) or not 1 <= len(steps) <= self.limit
                or any(not isinstance(s, str) or not s.strip() or len(s) > 6000 for s in steps)):
            raise ValueError
        return [s.strip() for s in steps]

    def divide(self, goal):
        prompt = (
            "Interpret this Windows command. Return JSON with a steps array of concise "
            "ordered user objectives, one per requested outcome. Keep simple requests "
            "as one step. Do not break file creation, a Chrome search or an application "
            "launch into mouse gestures. Preserve literal names, text, paths and queries. "
            "Correct obvious command typos only. Never add tasks or invent screen details. "
            "This PC runs Windows 11. Default unnamed folders to New Folder, files to New File.txt "
            "and unspecified locations to Desktop. Leave screen navigation to the executor. "
            "Ask only for essential missing intent. For a question "
            "preserve the question. Do not answer, execute, or provide shell commands. "
            f"Use at most {self.limit} steps."
        )
        messages = [
            {"role": "system", "content": prompt + ' Return only JSON: {"steps":["objective"]}.'},
            {"role": "user", "content": goal},
        ]
        for client in (self.primary, self.backup):
            if self.stopped():
                raise RuntimeError("Stopped during planning.")
            if client is self.backup:
                self.report("Retrying command planning with Groq key 2...")
            try:
                return self._parse(client.chat(messages))
            except (RuntimeError, OSError, ValueError, KeyError, IndexError, TypeError, AttributeError):
                continue
        raise RuntimeError("Groq could not produce a valid complete plan. No actions taken.")
