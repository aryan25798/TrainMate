"""Output contract guard (outside app/agents): prevents phantom cards, false success claims, and duplicate tables."""

from __future__ import annotations

import re
from typing import Any

from app.mcp_server.registry import TOOL_REGISTRY

MISSING_CARD_MESSAGE = "Confirmation card could not be created. Please repeat the request."

_CARD_CLAIM_RE = re.compile(
    r"(please\s+confirm\s+or\s+cancel\s+using\s+the\s+confirmation\s+card"
    r"|using\s+the\s+confirmation\s+card\s+(?:above|below)"
    r"|confirmation\s+card\s+(?:has\s+been\s+created|is\s+ready|below|above)"
    r"|i\s+will\s+proceed\s+to\s+(?:delete|remove|update|override|cancel)\b)",
    re.IGNORECASE,
)

_SUCCESS_CLAIM_RE = re.compile(
    r"\b(has\s+been\s+(?:deleted|removed|permanently\s+deleted|updated|reassigned|overridden|cancelled|restored)"
    r"|have\s+been\s+(?:deleted|removed|permanently\s+deleted|updated|reassigned|overridden|cancelled|restored)"
    r"|successfully\s+(?:deleted|removed|updated|reassigned|overridden|cancelled|restored))\b",
    re.IGNORECASE,
)

_PIPE_TABLE_SEP_RE = re.compile(r"^\s*\|?[\s:]*-{2,}[\s:]*\|", re.MULTILINE)
_FILLER_RE = re.compile(
    r"(here\s+are\s+the\s+details|feel\s+free\s+to\s+ask|let\s+me\s+know\s+if\s+you\s+need)",
    re.IGNORECASE,
)
_LIST_LINE_RE = re.compile(r"^\s*(?:\d+\.|-|\*)\s+\S+", re.MULTILINE)


def has_markdown_pipe_table(text: str) -> bool:
    """Return True if text contains a Markdown pipe table (CI check helper for Section 10.6)."""
    if not text or "|" not in text:
        return False
    pipe_lines = sum(1 for line in text.splitlines() if line.count("|") >= 2)
    return pipe_lines >= 2 and bool(_PIPE_TABLE_SEP_RE.search(text))


def _has_executed_mutation(specialist_outputs: list[dict[str, Any]]) -> bool:
    for item in specialist_outputs:
        tname = str(item.get("tool") or "")
        spec = TOOL_REGISTRY.get(tname)
        if spec is None or not spec.is_mutating:
            continue
        res = item.get("result")
        if isinstance(res, dict) and res.get("ok") is True:
            return True
    return False


def _short_result_line(card: dict[str, Any]) -> str:
    """Build a concise <= 15-word summary line from a result_table card (Section 10.2)."""
    entity = str(card.get("entity") or "record").strip()
    total = int(card.get("total_count") or 0)
    raw_filter = str(card.get("filter_summary") or "").strip()
    noun = f"{entity}{'' if total == 1 else 's'}"
    if total == 0:
        if raw_filter and raw_filter.lower() not in {f"all active {entity}s", "all active records"}:
            words = f"No {entity}s match {raw_filter}.".split()
        else:
            words = f"No active {entity}s found.".split()
    elif raw_filter:
        cleaned = raw_filter.strip().rstrip(".")
        if cleaned.lower().startswith("all "):
            cleaned = cleaned[4:]
        words = f"{total:,} {cleaned}.".split()
        if entity not in cleaned.lower():
            words = f"{total:,} {noun} ({cleaned}).".split()
    else:
        words = f"{total:,} active {noun}.".split()
    if len(words) > 15:
        words = [*words[:14], words[14].rstrip(".,;:") + "."]
    out = " ".join(words)
    return out if out.endswith(".") else f"{out}."


def _find_result_table(cards: list[dict[str, Any]] | None) -> dict[str, Any] | None:
    if not cards:
        return None
    for card in cards:
        if not isinstance(card, dict):
            continue
        if card.get("type") == "result_table" or card.get("result_set_id") or card.get("snapshot_id"):
            return card
    return None


def enforce_output_contract(
    *,
    reply_text: str,
    pending_hitl: dict[str, Any] | None,
    specialist_outputs: list[dict[str, Any]],
    expects_confirmation_card: bool = False,
    cards: list[dict[str, Any]] | None = None,
) -> tuple[str, str | None]:
    """Verify the assistant reply obeys confirmation, grounding, and one-component-no-duplicate-table rules.

    Returns (final_reply_text, error_code_or_none).
    """
    text = reply_text.strip()
    if pending_hitl is None and (expects_confirmation_card or _CARD_CLAIM_RE.search(text)):
        return MISSING_CARD_MESSAGE, "missing_confirmation_card"

    if pending_hitl is None and not _has_executed_mutation(specialist_outputs) and _SUCCESS_CLAIM_RE.search(text):
        return (
            "No changes have been applied. Please confirm the action using a confirmation card first.",
            "ungrounded_success_claim",
        )

    # Section 10.1 & 10.2: when a result_table card is rendered, never duplicate rows as text/markdown table
    result_table = _find_result_table(cards)
    if pending_hitl is None and result_table is not None:
        too_long = len(text.split()) > 15
        has_table = has_markdown_pipe_table(text)
        has_list = len(_LIST_LINE_RE.findall(text)) >= 2
        has_filler = bool(_FILLER_RE.search(text))
        if not text or has_table or has_list or too_long or has_filler:
            return _short_result_line(result_table), None

    return reply_text, None
