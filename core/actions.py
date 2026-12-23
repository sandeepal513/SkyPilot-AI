"""Structured action schema. Every model reply must parse into this."""
from typing import Any, Literal

from pydantic import BaseModel, Field

Tool = Literal[
    "open_application", "close_application", "search_edge", "take_photo", "create_project", "search_chrome", "type_chrome", "type_text", "press_key",
    "wait", "answer", "complete", "clarify", "create_folder", "create_file", "open_created_file", "click_text", "show_desktop",
]


class Action(BaseModel):
    tool: Tool
    args: dict[str, Any] = Field(default_factory=dict)
    expected_result: str = ""
