"""Generate and check Appendix B (Generated facts) in learning.md directly from the codebase.

Usage:
    python scripts/gen_learning_facts.py --write learning.md
    python scripts/gen_learning_facts.py --check learning.md
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import tomllib
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
CHATBOT_BACKEND = REPO_ROOT / "chatbot" / "backend"
CHATBOT_FRONTEND = REPO_ROOT / "chatbot" / "frontend"

BEGIN_MARKER = "<!-- BEGIN GENERATED FACTS -->"
END_MARKER = "<!-- END GENERATED FACTS -->"


def _extract_sql_tables() -> dict[str, list[str]]:
    sql_dirs = [
        REPO_ROOT / "backend" / "trainmate-backend" / "src" / "main" / "resources" / "db" / "migration" / "postgresql",
        CHATBOT_BACKEND / "migrations",
    ]
    sql_files: list[Path] = []
    for d in sql_dirs:
        if d.is_dir():
            sql_files.extend(sorted(d.glob("*.sql")))

    tables: dict[str, list[str]] = {}
    create_re = re.compile(
        r"CREATE\s+TABLE\s+(?:IF\s+NOT\s+EXISTS\s+)?([a-zA-Z0-9_.\"]+)\s*\((.*?)\);",
        re.IGNORECASE | re.DOTALL,
    )
    alter_add_re = re.compile(
        r"ALTER\s+TABLE\s+(?:IF\s+EXISTS\s+)?([a-zA-Z0-9_.\"]+)\s+ADD\s+COLUMN\s+(?:IF\s+NOT\s+EXISTS\s+)?([a-zA-Z0-9_\"]+)\s+([A-Za-z0-9_()]+)",
        re.IGNORECASE,
    )
    for f in sql_files:
        text = f.read_text(encoding="utf-8", errors="replace")
        for m in create_re.finditer(text):
            tname = m.group(1).replace('"', "").lower()
            if "." not in tname:
                tname = f"public.{tname}"
            cols: list[str] = []
            paren_depth = 0
            for raw_line in m.group(2).splitlines():
                line = raw_line.strip().rstrip(",")
                if not line or line.startswith("--"):
                    continue
                if paren_depth > 0:
                    paren_depth += line.count("(") - line.count(")")
                    continue
                first = line.split()[0].upper()
                if first in {"PRIMARY", "UNIQUE", "FOREIGN", "CONSTRAINT", "CHECK"}:
                    paren_depth = max(0, line.count("(") - line.count(")"))
                    continue
                col_name = line.split()[0].replace('"', "").lower()
                col_type = " ".join(line.split()[1:3])
                cols.append(f"`{col_name}` ({col_type})")
                paren_depth = max(0, line.count("(") - line.count(")"))
            tables[tname] = cols
        for m in alter_add_re.finditer(text):
            tname = m.group(1).replace('"', "").lower()
            if "." not in tname:
                tname = f"public.{tname}"
            cname = m.group(2).replace('"', "").lower()
            ctype = m.group(3)
            entry = f"`{cname}` ({ctype})"
            if entry not in tables.setdefault(tname, []):
                tables[tname].append(entry)
    return dict(sorted(tables.items()))


def _extract_dependencies() -> dict[str, Any]:
    with (CHATBOT_BACKEND / "pyproject.toml").open("rb") as fh:
        data = tomllib.load(fh)
    py_deps: list[str] = [str(d) for d in (data.get("project") or {}).get("dependencies", [])]

    pkg = json.loads((CHATBOT_FRONTEND / "package.json").read_text(encoding="utf-8"))
    fe_deps = sorted(f"{k}: {v}" for k, v in (pkg.get("dependencies") or {}).items())
    return {"python": py_deps, "frontend": fe_deps}


def collect_facts() -> dict[str, Any]:
    sys.path.insert(0, str(CHATBOT_BACKEND))
    prev_cwd = Path.cwd()
    os.chdir(str(CHATBOT_BACKEND))
    try:
        from app.agents.prompts import get_charter_version
        from app.agents.specialists import AGENT_TOOL_GROUPS
        from app.auth.models import CallerContext, Role
        from app.config import Settings
        from app.guardrail.hitl import requires_hitl
        from app.guardrail.policy import ROLE_PERMISSIONS, TOOL_PERMISSIONS, check_tool_role
        from app.main import create_app
        from app.mcp_server.registry import TOOL_REGISTRY

        app = create_app()
        endpoints: list[dict[str, str]] = []
        seen_ep: set[tuple[str, str]] = set()
        for route in app.routes:
            path = getattr(route, "path", "")
            methods = sorted(m for m in (getattr(route, "methods", None) or []) if m not in {"HEAD", "OPTIONS"})
            ep = getattr(route, "endpoint", None)
            if not path or not methods or ep is None:
                continue
            if path.startswith("/assets") or path == "/{full_path:path}":
                continue
            for method in methods:
                if (method, path) in seen_ep:
                    continue
                seen_ep.add((method, path))
                endpoints.append(
                    {
                        "method": method,
                        "path": path,
                        "module": getattr(ep, "__module__", ""),
                        "function": getattr(ep, "__name__", ""),
                    }
                )
        endpoints.sort(key=lambda x: (x["path"], x["method"]))

        tool_to_agents: dict[str, list[str]] = {}
        for ag, tnames in AGENT_TOOL_GROUPS.items():
            for t in tnames:
                tool_to_agents.setdefault(t, []).append(ag)

        tools: list[dict[str, Any]] = []
        for name, spec in sorted(TOOL_REGISTRY.items()):
            roles = sorted(
                r.value
                for r in (Role.ADMIN, Role.COACH, Role.TRAINER)
                if check_tool_role(
                    CallerContext(user_id=1, email="x@example.com", name="X", role=r, available_roles=(r,)),
                    name,
                ).allowed
            )
            schema = spec.input_model.model_json_schema()
            args = sorted((schema.get("properties") or {}).keys())
            tools.append(
                {
                    "name": name,
                    "args": args,
                    "access": spec.access,
                    "mutating": spec.is_mutating,
                    "permission": TOOL_PERMISSIONS.get(name, ""),
                    "roles": roles,
                    "always_hitl": requires_hitl(name, {}),
                    "agents": sorted(tool_to_agents.get(name, [])),
                }
            )

        env_vars: list[dict[str, str]] = []
        for fname, field in Settings.model_fields.items():
            env_name = fname.upper()
            default = field.default
            is_sensitive = any(w in fname for w in ("secret", "password", "key", "url", "token"))
            default_str = "redacted" if (is_sensitive and default not in (None, "")) else (
                "" if default in (None, "") else str(default)
            )
            if "@" in default_str and not default_str.endswith("@example.com"):
                default_str = "redacted"
            env_vars.append(
                {
                    "name": env_name,
                    "type": str(field.annotation).replace("typing.", ""),
                    "required": "yes" if field.is_required() else "no",
                    "default": default_str,
                }
            )
        env_vars.sort(key=lambda x: x["name"])

        agents = [
            {"name": "supervisor", "kind": "LLM agent", "tools": "role-permitted direct MCP tools + reply_to_user", "prompt": "supervisor.md"},
            {"name": "cohort_allocation", "kind": "LLM specialist", "tools": str(len(AGENT_TOOL_GROUPS["cohort_allocation"])), "prompt": "cohort_allocation.md"},
            {"name": "trainer_capacity", "kind": "LLM specialist", "tools": str(len(AGENT_TOOL_GROUPS["trainer_capacity"])), "prompt": "trainer_capacity.md"},
            {"name": "email_intake", "kind": "LLM specialist", "tools": str(len(AGENT_TOOL_GROUPS["email_intake"])), "prompt": "email_intake.md"},
            {"name": "mailbox_reporting", "kind": "LLM specialist", "tools": str(len(AGENT_TOOL_GROUPS["mailbox_reporting"])), "prompt": "mailbox_reporting.md"},
            {"name": "guardrail", "kind": "Code-only node", "tools": "none", "prompt": "none"},
            {"name": "direct_tools", "kind": "Code-only node", "tools": "executes queued MCP calls", "prompt": "none"},
        ]

        return {
            "charter_version": get_charter_version(),
            "agents": agents,
            "tools": tools,
            "endpoints": endpoints,
            "tables": _extract_sql_tables(),
            "env_vars": env_vars,
            "roles": {r.value: sorted(ps) for r, ps in ROLE_PERMISSIONS.items()},
            "dependencies": _extract_dependencies(),
        }
    finally:
        os.chdir(str(prev_cwd))


def render_markdown(facts: dict[str, Any]) -> str:
    lines: list[str] = [
        f"Generated from repository code by `scripts/gen_learning_facts.py`. Scope charter version: `{facts['charter_version']}`.",
        "",
        "### B.1 LangGraph Nodes and Agents",
        "",
        "| Node Name | Kind | Tools | Prompt File |",
        "| --- | --- | --- | --- |",
    ]
    for a in facts["agents"]:
        lines.append(f"| `{a['name']}` | {a['kind']} | {a['tools']} | `{a['prompt']}` |")

    lines += [
        "",
        f"### B.2 MCP Tools ({len(facts['tools'])} total)",
        "",
        "| Tool | Args | Access | Roles | HITL | Agents |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for t in facts["tools"]:
        args_s = ", ".join(t["args"]) if t["args"] else "none"
        roles_s = ", ".join(t["roles"]) if t["roles"] else "none"
        agents_s = ", ".join(t["agents"]) if t["agents"] else "direct only"
        hitl_s = "yes" if t["always_hitl"] else "conditional/no"
        lines.append(f"| `{t['name']}` | {args_s} | {t['access']} | {roles_s} | {hitl_s} | {agents_s} |")

    lines += [
        "",
        f"### B.3 FastAPI Endpoints ({len(facts['endpoints'])} routes)",
        "",
        "| Method | Path | Module | Function |",
        "| --- | --- | --- | --- |",
    ]
    for ep in facts["endpoints"]:
        lines.append(f"| `{ep['method']}` | `{ep['path']}` | `{ep['module']}` | `{ep['function']}` |")

    lines += [
        "",
        f"### B.4 Database Tables and Columns ({len(facts['tables'])} tables)",
        "",
        "| Table | Columns |",
        "| --- | --- |",
    ]
    for tname, cols in facts["tables"].items():
        lines.append(f"| `{tname}` | {', '.join(cols)} |")

    lines += [
        "",
        f"### B.5 Environment Variable Names ({len(facts['env_vars'])} settings)",
        "",
        "| Env Var | Type | Required | Default |",
        "| --- | --- | --- | --- |",
    ]
    for ev in facts["env_vars"]:
        lines.append(f"| `{ev['name']}` | `{ev['type']}` | {ev['required']} | `{ev['default']}` |")

    lines += [
        "",
        "### B.6 Roles and Permissions",
        "",
        "| Role | Permission Count | Permissions |",
        "| --- | --- | --- |",
    ]
    for role, perms in sorted(facts["roles"].items()):
        lines.append(f"| `{role}` | {len(perms)} | {', '.join(f'`{p}`' for p in perms)} |")

    lines += [
        "",
        "### B.7 Direct Dependencies",
        "",
        "**Backend (`chatbot/backend/pyproject.toml`):** "
        + ", ".join(f"`{d}`" for d in facts["dependencies"]["python"]),
        "",
        "**Frontend (`chatbot/frontend/package.json`):** "
        + ", ".join(f"`{d}`" for d in facts["dependencies"]["frontend"]),
    ]
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate or check Appendix B in learning.md")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--write", type=Path, help="Update Appendix B markers in target file")
    mode.add_argument("--check", type=Path, help="Fail if Appendix B is out of date")
    args = parser.parse_args()

    facts = collect_facts()
    for key in ("agents", "tools", "endpoints", "tables", "env_vars"):
        if not facts[key]:
            print(f"ERROR: required facts section '{key}' is empty", file=sys.stderr)
            return 1

    generated = render_markdown(facts)
    target: Path = args.write or args.check
    if not target.is_file():
        print(f"ERROR: target file not found: {target}", file=sys.stderr)
        return 1

    content = target.read_text(encoding="utf-8")
    if BEGIN_MARKER not in content or END_MARKER not in content:
        print(f"ERROR: markers {BEGIN_MARKER} / {END_MARKER} missing in {target}", file=sys.stderr)
        return 1

    before, rest = content.split(BEGIN_MARKER, 1)
    _, after = rest.split(END_MARKER, 1)
    expected_block = f"{BEGIN_MARKER}\n{generated}\n{END_MARKER}"
    updated = f"{before}{expected_block}{after}"

    if args.check:
        if updated != content:
            print(
                f"ERROR: Appendix B in {target} is out of date. Run: python scripts/gen_learning_facts.py --write learning.md",
                file=sys.stderr,
            )
            return 1
        print(f"OK: Appendix B in {target} matches codebase ({len(facts['tools'])} tools, {len(facts['endpoints'])} endpoints, {len(facts['tables'])} tables).")
        return 0

    target.write_text(updated, encoding="utf-8")
    print(f"Updated Appendix B in {target} ({len(facts['tools'])} tools, {len(facts['endpoints'])} endpoints, {len(facts['tables'])} tables, {len(facts['env_vars'])} env vars).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
