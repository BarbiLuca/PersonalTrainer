"""Read the ``stream-json`` output of a headless ``claude -p`` run."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any, Iterable


@dataclass
class Transcript:
    """What a run did: its tool calls, the errors they got back, and how it ended."""

    model: str | None = None
    tool_calls: list[dict[str, Any]] = field(default_factory=list)
    tool_errors: list[str] = field(default_factory=list)
    final_text: str = ""
    cost_usd: float = 0.0
    turns: int = 0
    finished: bool = False

    @property
    def denials(self) -> list[str]:
        """Tool errors caused by a permission denial, not by the command itself."""
        return [error for error in self.tool_errors if "permission" in error.lower() or "denied" in error.lower()]

    def mentions(self, text: str) -> bool:
        """Whether any tool call input names ``text`` (a path in a Read, a file in a Bash command).

        @param text: Substring to look for.
        @return: ``True`` when found in at least one call's input.
        """
        return any(text in json.dumps(call["input"], ensure_ascii=False) for call in self.tool_calls)

    @classmethod
    def parse(cls, lines: Iterable[str]) -> "Transcript":
        """Build a transcript from the newline-delimited JSON messages of a run.

        @param lines: Lines of the run's stdout; blank or non-JSON lines are skipped.
        @return: The parsed transcript.
        """
        transcript = cls()
        for line in lines:
            try:
                message = json.loads(line)
            except json.JSONDecodeError:
                continue
            transcript._read(message)
        return transcript

    def _read(self, message: dict[str, Any]) -> None:
        kind = message.get("type")
        if kind == "system" and message.get("subtype") == "init":
            self.model = message.get("model")
        elif kind == "assistant":
            for block in message.get("message", {}).get("content", []):
                if block.get("type") == "tool_use":
                    self.tool_calls.append({"name": block.get("name"), "input": block.get("input", {})})
        elif kind == "user":
            for block in message.get("message", {}).get("content", []):
                if isinstance(block, dict) and block.get("type") == "tool_result" and block.get("is_error"):
                    self.tool_errors.append(_text_of(block.get("content")))
        elif kind == "result":
            self.final_text = message.get("result") or ""
            self.cost_usd = float(message.get("total_cost_usd") or 0.0)
            self.turns = int(message.get("num_turns") or 0)
            self.finished = message.get("subtype") == "success"


def _text_of(content: Any) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return " ".join(part.get("text", "") for part in content if isinstance(part, dict))
    return ""
