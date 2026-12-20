"""Versioned prompt loader for LangGraph agents."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

_PROMPTS_DIR = Path(__file__).resolve().parent


@lru_cache(maxsize=16)
def load_prompt(name: str) -> str:
    """Load a versioned markdown prompt file from app/agents/prompts/."""
    path = _PROMPTS_DIR / f"{name}.md"
    if not path.is_file():
        raise FileNotFoundError(f"Prompt file not found: {path}")
    return path.read_text(encoding="utf-8").strip()


@lru_cache(maxsize=1)
def load_scope_charter() -> str:
    """Load the shared scope charter prepended unchanged to every agent prompt."""
    return load_prompt("scope_charter")


@lru_cache(maxsize=1)
def get_charter_version() -> str:
    """Read charter_version from the HTML comment header without regex."""
    text = load_scope_charter()
    first_line = text.splitlines()[0].strip() if text else ""
    prefix = "<!-- charter_version:"
    suffix = "-->"
    if first_line.startswith(prefix) and first_line.endswith(suffix):
        return first_line[len(prefix) : -len(suffix)].strip()
    return "unknown"


@lru_cache(maxsize=16)
def load_agent_prompt(name: str) -> str:
    """Return byte-identical shared scope charter followed by the agent's own prompt."""
    return f"{load_scope_charter()}\n\n{load_prompt(name)}"
