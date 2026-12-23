"""Provider interface. Switch providers in config.yaml without touching the agent."""
from typing import Protocol

from core.config import Config


class LLMClient(Protocol):
    def chat(self, messages: list) -> str: ...


def build_client(config: Config) -> LLMClient:
    if config.provider == "mock":
        from models.mock_llm import MockClient
        return MockClient()
    if config.provider == "ollama":
        from models.local_llm import OllamaClient
        return OllamaClient(config.ollama_url, config.model, config.timeout_seconds)
    if config.provider == "groq":
        from models.groq_client import GroqClient, api_key_from_env
        return GroqClient(api_key_from_env(), config.cloud_text_model,
                          config.cloud_vision_model, config.timeout_seconds)
    raise ValueError(f"unknown provider '{config.provider}'")
