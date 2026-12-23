"""Local model via Ollama (https://ollama.com). No cloud calls, no extra packages."""
import json
from safety.emergency_stop import read_interruptibly
import urllib.request


class OllamaClient:
    def __init__(self, base_url: str, model: str, timeout: int):
        self.url = base_url.rstrip("/") + "/api/chat"
        self.model = model
        self.timeout = timeout
        self.stop = None

    def chat(self, messages: list[dict]) -> str:
        body = json.dumps({
            "model": self.model,
            "messages": messages,
            "stream": False,
            "format": "json",
            "options": {"temperature": 0},
        }).encode("utf-8")
        req = urllib.request.Request(self.url, data=body,
                                     headers={"Content-Type": "application/json"})
        def read_response():
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            return data["message"]["content"]
        return read_interruptibly(read_response, self.stop.is_set if self.stop else None)
