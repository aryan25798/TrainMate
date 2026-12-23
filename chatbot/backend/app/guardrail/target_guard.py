"""Target resolution guard: blocks confirmation cards that mismatch the user's last explicit referent."""

from __future__ import annotations

import re
from typing import Any

from psycopg import AsyncConnection

from app.db import conversation_repo, snapshot_repo


def names_agree(requested_name: str, matched_name: str) -> tuple[bool, bool]:
    """Return (agrees, is_exact). Checks first name and surname tokens without guessing."""
    req_tokens = [t for t in re.split(r"\s+", requested_name.strip().lower()) if t]
    mat_tokens = [t for t in re.split(r"\s+", matched_name.strip().lower()) if t]
    if not req_tokens or not mat_tokens:
        return True, False
    if req_tokens == mat_tokens:
        return True, True
    if req_tokens[0] != mat_tokens[0]:
        return False, False
    if len(req_tokens) > 1 and len(mat_tokens) > 1 and req_tokens[-1] != mat_tokens[-1]:
        return False, False
    return True, False


async def check_single_target_matches_context(
    conn: AsyncConnection[dict[str, Any]],
    *,
    thread_id: str,
    user_id: int,
    entity: str,
    proposed_id: int,
    proposed_name: str,
    result_set_id: str | None = None,
    requested_name: str | None = None,
) -> tuple[bool, str | None]:
    """Verify a single-target mutation matches the requested name and most recent explicit referent.

    Matches ONLY against the explicit requested_name and live entity names stored in the thread's
    record snapshot — zero hardcoded keyword lists.
    """
    if requested_name and requested_name.strip():
        agrees, _exact = names_agree(requested_name, proposed_name)
        if not agrees:
            return (
                False,
                (
                    f"Target name mismatch blocked: you asked for '{requested_name.strip()}', "
                    f"but the card proposed {entity} '{proposed_name}' (#{proposed_id}). "
                    "Please confirm which record you mean."
                ),
            )

    if result_set_id:
        snap = await snapshot_repo.get_snapshot(conn, result_set_id, user_id=user_id)
        if snap is None:
            return False, f"Referenced result_set_id '{result_set_id}' was not found or has expired."
        if str(snap["entity"]) == entity:
            ids = list(snap.get("record_ids") or [])
            if ids and proposed_id not in ids:
                return (
                    False,
                    f"Target {entity} #{proposed_id} ({proposed_name}) is not in result_set_id '{result_set_id}'.",
                )

    latest_snap = await snapshot_repo.get_latest_snapshot_for_thread(
        conn, thread_id=thread_id, user_id=user_id, entity=entity
    )
    if latest_snap is None:
        return True, None

    sample_rows = list(latest_snap.get("sample_rows") or [])
    if not sample_rows:
        return True, None

    id_key = "trainer_id" if entity == "trainer" else "cohort_id"
    name_key = "name" if entity == "trainer" else "cohort_code"

    known_entities: list[tuple[int, str]] = []
    for r in sample_rows:
        if r.get(id_key) is not None and r.get(name_key):
            known_entities.append((int(r[id_key]), str(r[name_key]).strip()))

    if len(known_entities) < 2:
        return True, None

    # Fetch recent messages (newest first) to find the most recent explicit entity name
    messages, _, _ = await conversation_repo.list_messages_paginated(
        conn, thread_id=thread_id, user_id=user_id, limit=8
    )
    for msg in reversed(messages):
        content = str(msg.get("content") or "")
        if not content:
            continue
        lower_content = content.lower()
        mentioned: list[tuple[int, str]] = []
        for eid, ename in known_entities:
            token = ename.lower()
            if len(token) < 2:
                continue
            if re.search(rf"\b{re.escape(token)}\b", lower_content):
                mentioned.append((eid, ename))
        if len(mentioned) == 1:
            expected_id, expected_name = mentioned[0]
            if expected_id != proposed_id:
                return (
                    False,
                    (
                        f"Target mismatch blocked: recent conversation referred to {entity} "
                        f"'{expected_name}' (#{expected_id}), but the card proposed "
                        f"'{proposed_name}' (#{proposed_id}). Please confirm which record you mean."
                    ),
                )
            return True, None
        # Only inspect back through the most recent user message naming a single entity
        if len(mentioned) > 1 and str(msg.get("role")) == "user":
            return True, None

    return True, None
