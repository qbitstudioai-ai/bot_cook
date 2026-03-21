from __future__ import annotations

import json
import logging
import uuid
from dataclasses import dataclass
from typing import Any

from aiogram import Bot

from .admin_tools import (
    DANGEROUS_TOOLS,
    admin_activity_for_date,
    admin_text_looks_like_today_activity_question,
    dispatch_tool,
    format_activity_report_ru,
    format_tool_result,
    tool_definitions_openai,
)
from .client import client
from .settings_runtime import effective_chat_model

log = logging.getLogger(__name__)

_PENDING: dict[str, dict[str, Any]] = {}


@dataclass
class AdminRouteResult:
    text: str
    pending_id: str | None = None
    pending_summary: str | None = None


def get_pending(pending_id: str) -> dict[str, Any] | None:
    return _PENDING.get(pending_id)


def pop_pending(pending_id: str) -> dict[str, Any] | None:
    return _PENDING.pop(pending_id, None)


def _store_pending(actions: list[dict[str, Any]]) -> tuple[str, str]:
    pid = str(uuid.uuid4())
    _PENDING[pid] = {"actions": actions}
    lines = []
    for a in actions:
        lines.append(f"- {a['name']}: {json.dumps(a.get('args') or {}, ensure_ascii=False)[:200]}")
    summary = "\n".join(lines)
    return pid, summary


def _assistant_tool_payload(msg: Any) -> dict[str, Any]:
    tool_calls = getattr(msg, "tool_calls", None) or []
    calls = []
    for tc in tool_calls:
        calls.append(
            {
                "id": tc.id,
                "type": "function",
                "function": {"name": tc.function.name, "arguments": tc.function.arguments or "{}"},
            }
        )
    out: dict[str, Any] = {
        "role": "assistant",
        "content": msg.content if msg.content is not None else "",
        "tool_calls": calls,
    }
    return out


async def run_admin_turn(user_text: str, bot: Bot | None = None) -> AdminRouteResult:
    if admin_text_looks_like_today_activity_question(user_text):
        d = await admin_activity_for_date(None)
        return AdminRouteResult(text=format_activity_report_ru(d))

    tools = tool_definitions_openai()
    sys = (
        "Ты админ-маршрутизатор Telegram-бота Анастасия. Пользователь — администратор.\n"
        "КРИТИЧНО: любые факты о пользователях, цифрах, датах, статистике, именах, id — ТОЛЬКО из результатов инструментов. "
        "Никогда не выдумывай числа и не противоречь данным инструментов. Если спрашивают «кто писал», «имена», «сколько пользователей за день» — "
        "вызови admin_activity_for_date (date пусто = сегодня) или admin_stats_today / admin_list_users.\n"
        "admin_activity_for_date даёт список writers с display (имя и @username из Telegram) и user_id.\n"
        "Опасные действия (рассылка, очистка, смена настроек через admin_set_config) — вызов инструмента → система запросит подтверждение.\n"
        "После tool-ответов сформируй короткий ответ по-русски, опираясь дословно на JSON инструментов."
    )
    messages: list[dict[str, Any]] = [
        {"role": "system", "content": sys},
        {"role": "user", "content": user_text},
    ]

    model = await effective_chat_model()
    resp = await client.chat.completions.create(
        model=model,
        messages=messages,
        tools=tools,
        tool_choice="auto",
        temperature=0,
    )
    msg = resp.choices[0].message
    tool_calls = getattr(msg, "tool_calls", None) or []

    if not tool_calls:
        return AdminRouteResult(text=(msg.content or "Ок.").strip())

    actions: list[dict[str, Any]] = []
    for tc in tool_calls:
        name = tc.function.name
        try:
            args = json.loads(tc.function.arguments or "{}")
        except json.JSONDecodeError:
            args = {}
        actions.append({"name": name, "args": args})

    dangerous = [a for a in actions if a["name"] in DANGEROUS_TOOLS]
    if dangerous:
        pid, summary = _store_pending(actions)
        return AdminRouteResult(
            text="Это действие требует подтверждения. Проверь и нажми «Подтвердить»:\n" + summary,
            pending_id=pid,
            pending_summary=summary,
        )

    tool_messages: list[dict[str, Any]] = []
    for tc in tool_calls:
        name = tc.function.name
        try:
            args = json.loads(tc.function.arguments or "{}")
        except json.JSONDecodeError:
            args = {}
        if name == "admin_send_fact_now":
            tid = args.get("test_user_id")
            if bot and tid is not None:
                from src.scheduler.jobs import send_morning_fact_to_user

                await send_morning_fact_to_user(bot, int(tid))
                result = "ok"
            else:
                result = await dispatch_tool(name, args)
        else:
            result = await dispatch_tool(name, args)
        log.info("admin_tool safe name=%s args=%s", name, args)
        tool_messages.append(
            {
                "role": "tool",
                "tool_call_id": tc.id,
                "content": format_tool_result(name, result),
            }
        )

    messages2 = messages + [_assistant_tool_payload(msg)] + tool_messages
    resp2 = await client.chat.completions.create(
        model=model,
        messages=messages2,
        temperature=0,
        max_tokens=2000,
    )
    out = (resp2.choices[0].message.content or "").strip()
    return AdminRouteResult(text=out or "Готово.")


async def execute_pending(pending_id: str, bot: Bot | None = None) -> str:
    from src.telegram.admin_actions import run_broadcast

    data = pop_pending(pending_id)
    if not data:
        return "Просрочено или уже выполнено."
    parts: list[str] = []
    for a in data.get("actions") or []:
        name = a["name"]
        args = a.get("args") or {}
        if name == "admin_broadcast":
            if not bot:
                parts.append("admin_broadcast: нет bot")
                continue
            text = str(args.get("text") or "")
            sub = bool(args.get("only_subscribed", True))
            res = await run_broadcast(bot, text, sub)
            parts.append(f"{name}: {format_tool_result(name, res)}")
            continue
        if name == "admin_send_fact_now":
            tid = args.get("test_user_id")
            if bot and tid is not None:
                from src.scheduler.jobs import send_morning_fact_to_user

                await send_morning_fact_to_user(bot, int(tid))
                parts.append("admin_send_fact_now: ok")
            else:
                parts.append("admin_send_fact_now: укажи test_user_id и bot")
            continue
        res = await dispatch_tool(name, args)
        parts.append(f"{name}: {format_tool_result(name, res)}")
    log.info("Admin pending executed id=%s", pending_id)
    return "\n\n".join(parts)[:4000]
