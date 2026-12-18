"""Generic date and calendar utility MCP tools (no regex/keyword parsing; exact math)."""

from __future__ import annotations

import calendar
from datetime import UTC, date, datetime, timedelta
from typing import Any

from psycopg import AsyncConnection

from app.auth.models import CallerContext
from app.mcp_server.schemas import CalculateDateInput, GetCurrentDateInput, ToolExecutionResult


def add_calendar_months(base: date, months: int) -> date:
    """Add/subtract calendar months with exact month-end clamping (e.g. Jan 31 + 1m -> Feb 28/29)."""
    total_months = (base.year * 12 + (base.month - 1)) + months
    new_year = total_months // 12
    new_month = (total_months % 12) + 1
    max_day = calendar.monthrange(new_year, new_month)[1]
    return date(new_year, new_month, min(base.day, max_day))


async def tool_get_current_date(
    _conn: AsyncConnection[dict[str, Any]],
    _caller: CallerContext,
    _args: GetCurrentDateInput,
) -> ToolExecutionResult:
    now_utc = datetime.now(UTC)
    today = now_utc.date()
    return ToolExecutionResult(
        ok=True,
        tool_name="get_current_date",
        data={
            "today": today.isoformat(),
            "weekday": today.strftime("%A"),
            "utc_now": now_utc.isoformat(),
        },
    )


async def tool_calculate_date(
    _conn: AsyncConnection[dict[str, Any]],
    _caller: CallerContext,
    args: CalculateDateInput,
) -> ToolExecutionResult:
    result = args.base_date
    total_months = args.years * 12 + args.months
    if total_months:
        result = add_calendar_months(result, total_months)
    if args.days:
        result = result + timedelta(days=args.days)
    return ToolExecutionResult(
        ok=True,
        tool_name="calculate_date",
        data={
            "base_date": args.base_date.isoformat(),
            "days": args.days,
            "months": args.months,
            "years": args.years,
            "result_date": result.isoformat(),
        },
    )
