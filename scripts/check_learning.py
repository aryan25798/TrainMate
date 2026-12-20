"""Validate learning.md against the real repository code.

Checks:
1. Referenced repo file paths exist on disk.
2. Annotated snippets (<!-- snippet: path#Lstart-Lend -->) match the actual file lines verbatim.
3. All agents, MCP tools, FastAPI endpoints, DB tables, and env vars in code appear in learning.md.
4. Every Mermaid diagram block has a valid diagram header and balanced brackets/quotes.
5. Every internal anchor link (#...) resolves to a heading slug in learning.md.
6. Zero secret-like strings (API keys, real connection passwords, non-fake emails).
7. Appendix A Glossary has >= 80 terms and every glossary link resolves.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
LEARNING_MD = REPO_ROOT / "learning.md"
SCRIPTS_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPTS_DIR))

from gen_learning_facts import collect_facts  # noqa: E402

VALID_MERMAID_TYPES = (
    "flowchart ",
    "graph ",
    "sequenceDiagram",
    "erDiagram",
    "stateDiagram",
    "classDiagram",
    "xychart-beta",
)

SECRET_PATTERNS = [
    (re.compile(r"sk-proj-[A-Za-z0-9_-]{12,}"), "OpenAI project API key"),
    (re.compile(r"sk-[A-Za-z0-9]{20,}"), "OpenAI API key"),
    (re.compile(r"AIza[0-9A-Za-z_-]{20,}"), "Google API key"),
    (re.compile(r"AQ\.[0-9A-Za-z_-]{20,}"), "Gemini/AQ API key"),
    (re.compile(r"eyJ[A-Za-z0-9_-]{20,}\.[A-Za-z0-9_-]{10,}\."), "JWT token literal"),
]

ALLOWED_EMAIL_DOMAINS = {"example.com", "example.org", "fake.local", "trainmate.local"}


def _slugify(heading: str) -> str:
    s = heading.strip().lower()
    s = re.sub(r"[^a-z0-9\s-]", "", s)
    s = re.sub(r"\s+", "-", s)
    return s.strip("-")


def check_file_paths(text: str, errors: list[str]) -> None:
    path_re = re.compile(r"`((?:chatbot|backend|frontend|database|scripts|docs)/[A-Za-z0-9_./-]+\.(?:py|ts|tsx|css|sql|md|yml|yaml|json|toml))`")
    for match in sorted(set(path_re.findall(text))):
        if "*" in match or "<" in match or "..." in match:
            continue
        if not (REPO_ROOT / match).is_file():
            errors.append(f"Missing referenced file path: {match}")


def check_snippets(text: str, errors: list[str]) -> None:
    snip_re = re.compile(
        r"<!--\s*snippet:\s*([^#\s]+)#L(\d+)-L(\d+)\s*-->\s*```[a-zA-Z0-9_-]*\n(.*?)```",
        re.DOTALL,
    )
    count = 0
    for m in snip_re.finditer(text):
        count += 1
        rel_path, start_s, end_s, code_block = m.group(1), m.group(2), m.group(3), m.group(4)
        fpath = REPO_ROOT / rel_path
        if not fpath.is_file():
            errors.append(f"Snippet file not found: {rel_path}")
            continue
        start, end = int(start_s), int(end_s)
        file_lines = fpath.read_text(encoding="utf-8").splitlines()
        if start < 1 or end > len(file_lines) or end < start:
            errors.append(f"Snippet range out of bounds: {rel_path}#L{start}-L{end} (file has {len(file_lines)} lines)")
            continue
        expected = "\n".join(file_lines[start - 1 : end]).rstrip()
        actual = code_block.rstrip()
        if expected != actual:
            errors.append(f"Snippet mismatch at {rel_path}#L{start}-L{end}")
    print(f"Checked {count} verbatim code snippet(s).")


def check_coverage(text: str, errors: list[str]) -> None:
    facts = collect_facts()
    for a in facts["agents"]:
        if f"`{a['name']}`" not in text:
            errors.append(f"Agent missing from learning.md: {a['name']}")
    for t in facts["tools"]:
        if f"`{t['name']}`" not in text:
            errors.append(f"MCP tool missing from learning.md: {t['name']}")
    for ep in facts["endpoints"]:
        if f"`{ep['path']}`" not in text:
            errors.append(f"Endpoint missing from learning.md: {ep['path']}")
    for tname in facts["tables"]:
        if f"`{tname}`" not in text:
            errors.append(f"Database table missing from learning.md: {tname}")
    for ev in facts["env_vars"]:
        if f"`{ev['name']}`" not in text:
            errors.append(f"Environment variable missing from learning.md: {ev['name']}")


def check_mermaid(text: str, errors: list[str]) -> None:
    blocks = re.findall(r"```mermaid\n(.*?)```", text, re.DOTALL)
    if not blocks:
        errors.append("No Mermaid diagrams found in learning.md")
        return
    for idx, block in enumerate(blocks, start=1):
        lines = [ln.strip() for ln in block.splitlines() if ln.strip() and not ln.strip().startswith("%%")]
        if not lines or not any(lines[0].startswith(t) for t in VALID_MERMAID_TYPES):
            errors.append(f"Mermaid block #{idx} has invalid header: {lines[0] if lines else '(empty)'}")
        if block.count('"') % 2 != 0:
            errors.append(f"Mermaid block #{idx} has unbalanced quotes")
        if block.count("[") != block.count("]"):
            errors.append(f"Mermaid block #{idx} has unbalanced square brackets")
        if not lines[0].startswith("erDiagram") and block.count("{") != block.count("}"):
            errors.append(f"Mermaid block #{idx} has unbalanced curly braces")
    print(f"Checked {len(blocks)} Mermaid diagram(s).")


def check_links_and_glossary(text: str, errors: list[str]) -> None:
    slugs: set[str] = set()
    for line in text.splitlines():
        if line.startswith("#"):
            heading_text = line.lstrip("#").strip()
            slugs.add(_slugify(heading_text))

    # Count Appendix A glossary terms (bold table rows or ### headings inside Appendix A)
    app_a_match = re.search(r"## Appendix A\..*?(?=## Appendix B\.)", text, re.DOTALL)
    glossary_terms: set[str] = set()
    if not app_a_match:
        errors.append("Appendix A Glossary section not found")
    else:
        for line in app_a_match.group(0).splitlines():
            m = re.match(r"^\|\s*\*\*([^*]+)\*\*\s*\|", line)
            if m:
                term = m.group(1).strip()
                glossary_terms.add(_slugify(term))
    if len(glossary_terms) < 80:
        errors.append(f"Glossary has only {len(glossary_terms)} terms (minimum 80 required)")
    else:
        print(f"Checked Glossary: {len(glossary_terms)} terms.")

    for m in re.finditer(r"\]\(#([a-z0-9-]+)\)", text):
        anchor = m.group(1)
        if anchor not in slugs and anchor not in glossary_terms:
            errors.append(f"Broken internal link: #{anchor}")


def check_secrets(text: str, errors: list[str]) -> None:
    for pattern, label in SECRET_PATTERNS:
        if pattern.search(text):
            errors.append(f"Potential secret detected: {label}")
    email_re = re.compile(r"\b([A-Za-z0-9._%+-]+@([A-Za-z0-9.-]+\.[A-Za-z]{2,}))\b")
    for full, domain in set(email_re.findall(text)):
        if domain.lower() not in ALLOWED_EMAIL_DOMAINS:
            errors.append(f"Non-placeholder email found in learning.md: {full}")


def main() -> int:
    if not LEARNING_MD.is_file():
        print(f"ERROR: {LEARNING_MD} not found", file=sys.stderr)
        return 1
    text = LEARNING_MD.read_text(encoding="utf-8")
    errors: list[str] = []
    check_file_paths(text, errors)
    check_snippets(text, errors)
    check_coverage(text, errors)
    check_mermaid(text, errors)
    check_links_and_glossary(text, errors)
    check_secrets(text, errors)

    if errors:
        print("FAILED check_learning.py:", file=sys.stderr)
        for e in errors:
            print(f"  - {e}", file=sys.stderr)
        return 1
    print("OK: learning.md passed all validation checks.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
