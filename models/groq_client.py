"""Groq cloud API (OpenAI-compatible). Used for the text planner and for screenshot analysis."""
import json
from safety.emergency_stop import read_interruptibly
from models.session_keys import execution_key
import re
import time
import urllib.error
import urllib.request

GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"
# Groq's edge rejects Python's default user agent, so identify the app explicitly.
USER_AGENT = "SkyPilot-AI/0.5"
RETRY_AFTER = re.compile(r"try again in ([0-9.]+)\s*(ms|s)\b")
MAX_ATTEMPTS = 3


def api_key_from_env() -> str:
    key = execution_key()
    if not key:
        raise RuntimeError(
            "GROQ_API_KEY is not set. Add GROQ_PLANNER_KEY_2 to .env for execution."
        )
    return key


def parse_retry_after(text: str):
    """Seconds Groq asks us to wait, from text like 'Please try again in 10.6s'. None if absent."""
    m = RETRY_AFTER.search(text or "")
    if not m:
        return None
    value = float(m.group(1))
    return value / 1000 if m.group(2) == "ms" else value


class GroqClient:
    def __init__(self, api_key: str, text_model: str, vision_model: str, timeout: int, *, attempts=MAX_ATTEMPTS):
        self.stop = None
        self.attempts = attempts
        self.api_key = api_key
        self.text_model = text_model
        self.vision_model = vision_model
        self.timeout = timeout

    def _pause(self, seconds):
        if self.stop is None:
            time.sleep(seconds)
        elif self.stop.wait(seconds):
            raise RuntimeError("Stopped")

    def _post(self, payload: dict) -> str:
        for attempt in range(1, self.attempts + 1):
            req = urllib.request.Request(
                GROQ_URL,
                data=json.dumps(payload).encode("utf-8"),
                headers={
                    "Authorization": f"Bearer {self.api_key}",
                    "Content-Type": "application/json",
                    "User-Agent": USER_AGENT,
                },
                method="POST",
            )
            def read_response():
                with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                    data = json.loads(resp.read().decode("utf-8"))
                return data["choices"][0]["message"]["content"]

            try:
                return read_interruptibly(read_response, self.stop.is_set if self.stop else None)
            except urllib.error.HTTPError as exc:
                body = exc.read()[:500].decode("utf-8", "replace")
                if exc.code == 429 and attempt < self.attempts:
                    # Rate limited: wait as long as Groq asks, then try again.
                    self._pause(min((parse_retry_after(body) or 5.0) + 0.5, 20))
                    continue
                if "output_parse_failed" in body and attempt < self.attempts:
                    self._pause(0.5)     # the model wrote prose instead of JSON; ask again
                    continue
                raise RuntimeError(f"Groq API returned {exc.code}: {body[:300]}") from None
        raise RuntimeError("Groq API failed after several attempts. Wait a minute and try again.")

    def chat(self, messages: list) -> str:
        payload = {
            "model": self.text_model,
            "messages": messages,
            "temperature": 0,
            "response_format": {"type": "json_object"},
        }
        if self.text_model.startswith("openai/gpt-oss"):
            # Less visible reasoning means the reply is JSON only, which avoids parse failures.
            payload["reasoning_effort"] = "low"
            payload["include_reasoning"] = False
        return self._post(payload)

    def analyse_image(self, image_b64: str, prompt: str) -> str:
        messages = [{
            "role": "user",
            "content": [
                {"type": "text", "text": prompt},
                {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{image_b64}"}},
            ],
        }]
        return self._post({
            "model": self.vision_model,
            "messages": messages,
            "temperature": 0,
            "max_tokens": 400,
        })
