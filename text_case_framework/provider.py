from __future__ import annotations

from typing import Any, Protocol


class TextCaseProvider(Protocol):
    """Adapter implemented by Claude Code or an external model API."""

    def generate(self, request: dict[str, Any]) -> dict[str, Any]:
        """Return a response conforming to schemas/rich-text-case.schema.json."""
        ...
