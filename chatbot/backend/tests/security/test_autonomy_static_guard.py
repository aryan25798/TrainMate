"""Static AST guard ensuring app/agents and app/llm contain zero regex imports or keyword routing tables."""

from __future__ import annotations

import ast
from pathlib import Path

BACKEND_ROOT = Path(__file__).resolve().parents[2]
FORBIDDEN_DIRS = [BACKEND_ROOT / "app" / "agents", BACKEND_ROOT / "app" / "llm"]
FORBIDDEN_NAMES = frozenset({"INTENT_KEYWORDS", "ROUTING_KEYWORDS", "KEYWORD_MAP", "REGEX_ROUTES"})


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
