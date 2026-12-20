"""Static AST guard ensuring app/agents and app/llm contain zero regex, keyword tables, or canned refusals."""

from __future__ import annotations

import ast
from pathlib import Path

BACKEND_ROOT = Path(__file__).resolve().parents[2]
FORBIDDEN_DIRS = [BACKEND_ROOT / "app" / "agents", BACKEND_ROOT / "app" / "llm"]
FORBIDDEN_NAMES = frozenset(
    {
        "INTENT_KEYWORDS",
        "ROUTING_KEYWORDS",
        "KEYWORD_MAP",
        "REGEX_ROUTES",
        "SCOPE_KEYWORDS",
        "OFF_TOPIC_KEYWORDS",
        "BLOCKLIST",
        "ALLOWLIST",
        "TOPIC_WORDS",
        "TOPIC_DICT",
        "REFUSAL_TEXT",
        "CANNED_REFUSAL",
    }
)
FORBIDDEN_REFUSAL_PHRASES = (
    "i can only help with trainmate",
    "that is out of scope",
    "off-topic question",
    "cannot answer unrelated",
    "i could not determine an action. please clarify",
)
USER_TEXT_NAMES = frozenset({"user_message", "message"})


def test_no_regex_imports_in_agents_or_llm() -> None:
    violations: list[str] = []
    for folder in FORBIDDEN_DIRS:
        for py_file in folder.rglob("*.py"):
            tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        if alias.name == "re" or alias.name.startswith("re."):
                            violations.append(f"{py_file}: import {alias.name}")
                elif isinstance(node, ast.ImportFrom) and node.module == "re":
                    violations.append(f"{py_file}: from re import ...")
                elif isinstance(node, ast.Assign):
                    for target in node.targets:
                        if isinstance(target, ast.Name) and target.id in FORBIDDEN_NAMES:
                            violations.append(f"{py_file}: forbidden keyword table {target.id}")
    assert violations == [], f"Autonomy static guard failed: {violations}"


def test_no_user_text_string_matching_or_hardcoded_refusals() -> None:
    violations: list[str] = []
    for folder in FORBIDDEN_DIRS:
        for py_file in folder.rglob("*.py"):
            tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
            for node in ast.walk(tree):
                if isinstance(node, ast.Compare):
                    operands = [node.left, *node.comparators]
                    has_user_var = any(
                        isinstance(op, ast.Name) and op.id in USER_TEXT_NAMES for op in operands
                    )
                    has_str_const = any(
                        isinstance(op, ast.Constant) and isinstance(op.value, str) for op in operands
                    )
                    if (
                        has_user_var
                        and has_str_const
                        and any(isinstance(op, (ast.Eq, ast.NotEq, ast.In, ast.NotIn)) for op in node.ops)
                    ):
                        violations.append(f"{py_file}:{node.lineno}: fixed-string match on user text")
                elif isinstance(node, ast.Constant) and isinstance(node.value, str):
                    lowered = node.value.lower()
                    for phrase in FORBIDDEN_REFUSAL_PHRASES:
                        if phrase in lowered:
                            violations.append(f"{py_file}:{node.lineno}: hard-coded refusal literal '{phrase}'")
    assert violations == [], f"Scope hard-code guard failed: {violations}"
