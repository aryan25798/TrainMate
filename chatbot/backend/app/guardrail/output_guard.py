"""Output contract guard (outside app/agents): prevents phantom confirmation cards and false success claims."""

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


def enforce_output_contract(
    *,
    reply_text: str,
    pending_hitl: dict[str, Any] | None,
    specialist_outputs: list[dict[str, Any]],
    expects_confirmation_card: bool = False,
) -> tuple[str, str | None]:
    """Verify the assistant reply never claims a missing confirmation card or unexecuted mutation.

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

    return reply_text, None
