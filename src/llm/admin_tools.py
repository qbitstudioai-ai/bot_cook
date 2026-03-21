from __future__ import annotations

import json
import logging
from datetime import datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from config import LOGS_DIR, settings

from src.storage import (
    history_store,
    profile_store,
    runtime_config_store,
    stats_store,
    users_store,
)

log = logging.getLogger(__name__)


async def admin_stats_today() -> dict[str, Any]:
    data = await stats_store.get_stats()
    tz = ZoneInfo(settings.tz)
    key = datetime.now(tz).strftime("%Y-%m-%d")
    day = data.get(key) or {}
    return {"date": key, **stats_store.summarize_day(day)}


async def admin_activity_for_date(date: str | None = None) -> dict[str, Any]:
    """Статистика за день + список user_id с именами из users.json (Telegram first_name / username)."""
    tz = ZoneInfo(settings.tz)
    key = (date or "").strip() or datetime.now(tz).strftime("%Y-%m-%d")
    data = await stats_store.get_stats()
    day = data.get(key) or {}
    uids_raw = day.get("unique_user_ids") or []
    order: list[int] = []
    seen: set[int] = set()
    for x in uids_raw:
        try:
            uid = int(x)
        except (TypeError, ValueError):
            continue
        if uid not in seen:
            seen.add(uid)
            order.append(uid)
    writers: list[dict[str, Any]] = []
    for uid in order:
        u = await users_store.get_user(uid) or {}
        fn = (u.get("first_name") or "").strip() or None
        un = (u.get("username") or "").strip() or None
        parts: list[str] = []
        if fn:
            parts.append(fn)
        if un:
            parts.append(f"@{un}")
        display = " ".join(parts) if parts else f"id {uid}"
        writers.append(
            {
                "user_id": uid,
                "first_name": fn,
                "username": un and f"@{un}" or None,
                "display": display,
            }
        )
    summary = stats_store.summarize_day(day)
    return {
        "date": key,
        **summary,
        "writers": writers,
        "writers_count": len(writers),
        "note": "requests — все входящие сообщения (текст/фото/голос). unique_users = len(writers). Имена — как в Telegram при последнем визите.",
    }


def format_activity_report_ru(d: dict[str, Any]) -> str:
    """Текст отчёта для админа без второго вызова LLM (факты из JSON)."""
    lines = [
        f"📅 Дата: {d.get('date')} (часовой пояс учёта: {settings.tz})",
        f"• Входящих обращений (текст, фото, голос): {d.get('requests', 0)}",
        f"• Уникальных пользователей: {d.get('unique_users', 0)}",
        f"• Сгенерировано картинок к рецептам: {d.get('images_generated', 0)}",
        f"• Голосовых сообщений: {d.get('voice_requests', 0)}",
        f"• Загрузок фото: {d.get('photo_requests', 0)}",
        "",
        "Кто заходил (имя и @username из Telegram, если сохранялись при сообщениях):",
    ]
    writers = d.get("writers") or []
    if not writers:
        lines.append("— за этот день в stats пока пусто или никто не писал.")
    else:
        for w in writers:
            uid = w.get("user_id")
            disp = w.get("display") or f"id {uid}"
            lines.append(f"• {disp} — id `{uid}`")
    lines.append("")
    lines.append(
        "Если у кого-то только числовой id — у человека мог быть скрыт username, а имя ещё не подтянулось; данные обновляются при каждом сообщении."
    )
    return "\n".join(lines)[:4090]


def admin_text_looks_like_today_activity_question(text: str) -> bool:
    """Эвристика: вопрос про сегодняшнюю активность — отчёт из БД без фантазий модели."""
    t = text.lower()
    if "вчера" in t or "позавчера" in t:
        return False
    if "сегодня" not in t and (
        "всего пользовател" in t
        or "всех пользовател" in t
        or "в системе зарегистрирован" in t
        or "полный список" in t
        or "вся база" in t
    ):
        return False
    if "сегодня" in t:
        return True
    return any(
        x in t
        for x in (
            "кто писал",
            "кто тебе",
            "какие пользовател",
            "список пользовател",
            "сколько пользовател",
            "уникальн",
            "имен",
            "напиши имен",
            "имя пользовател",
            "юзеров",
            "юзеры",
            "активност",
            "статистик",
            "общались",
        )
    )


async def admin_stats_range(days: int) -> list[dict[str, Any]]:
    days = max(1, min(int(days), 90))
    tz = ZoneInfo(settings.tz)
    end = datetime.now(tz).date()
    data = await stats_store.get_stats()
    out: list[dict[str, Any]] = []
    for i in range(days):
        d = (end - timedelta(days=i)).isoformat()
        day = data.get(d) or {}
        row = stats_store.summarize_day(day)
        row["date"] = d
        out.append(row)
    return out


async def admin_top_users_by_requests(date: str, limit: int) -> list[dict[str, Any]]:
    """Пользователи, попавшие в статистику за дату (порядок — как в unique_user_ids), с именами."""
    data = await stats_store.get_stats()
    day = data.get(date) or {}
    uids = day.get("unique_user_ids") or []
    lim = max(1, min(int(limit), 50))
    out: list[dict[str, Any]] = []
    for x in uids[:lim]:
        try:
            uid = int(x)
        except (TypeError, ValueError):
            continue
        u = await users_store.get_user(uid) or {}
        fn = (u.get("first_name") or "").strip() or None
        un = (u.get("username") or "").strip() or None
        parts = [p for p in (fn, f"@{un}" if un else None) if p]
        display = " ".join(parts) if parts else f"id {uid}"
        out.append({"user_id": uid, "first_name": fn, "username": f"@{un}" if un else None, "display": display})
    return out


async def admin_users_count() -> dict[str, Any]:
    n = await users_store.count_users()
    return {"count": n}


async def admin_list_users(limit: int, offset: int) -> list[dict[str, Any]]:
    data = await users_store.list_all_users()
    items = sorted(data.items(), key=lambda kv: kv[0])
    off = max(0, int(offset))
    lim = max(1, min(int(limit), 100))
    chunk = items[off : off + lim]
    out = []
    for uid, u in chunk:
        out.append({"user_id": int(uid), **u})
    return out


async def admin_user_get(user_id: int) -> dict[str, Any] | None:
    return await users_store.get_user(user_id)


async def admin_user_set_subscribed(user_id: int, subscribed: bool) -> str:
    await users_store.set_subscribed(user_id, subscribed)
    return "ok"


async def admin_user_mark_blocked(user_id: int, blocked: bool) -> str:
    await users_store.mark_blocked(user_id, blocked)
    return "ok"


async def admin_get_history(user_id: int) -> dict[str, Any]:
    return await history_store.get_history(user_id)


async def admin_clear_history(user_id: int) -> str:
    await history_store.clear_history(user_id)
    return "ok"


async def admin_get_profile(user_id: int) -> dict[str, Any]:
    return await profile_store.get_profile(user_id)


async def admin_update_profile(user_id: int, patch: dict[str, Any]) -> dict[str, Any]:
    return await profile_store.update_profile(user_id, patch)


async def admin_clear_profile(user_id: int) -> str:
    await profile_store.clear_profile(user_id)
    return "ok"


async def admin_broadcast(text: str, only_subscribed: bool = True) -> dict[str, Any]:
    raise RuntimeError("Используйте очередь подтверждения — не вызывать напрямую")


async def admin_send_fact_now(test_user_id: int | None) -> str:
    raise RuntimeError("Используйте scheduler.send_morning_fact_to_user из приложения")


async def admin_scheduler_status() -> dict[str, Any]:
    from src.scheduler.jobs import scheduler_snapshot

    return scheduler_snapshot()


async def admin_get_config() -> dict[str, Any]:
    rt = await runtime_config_store.get_runtime()
    return {
        "env": {
            "OPENAI_CHAT_MODEL": settings.openai_chat_model,
            "OPENAI_VISION_MODEL": settings.openai_vision_model,
            "OPENAI_STT_MODEL": settings.openai_stt_model,
            "OPENAI_IMAGE_MODEL": settings.openai_image_model,
            "TZ": settings.tz,
            "MAX_MSG_PER_MINUTE_PER_USER": settings.max_msg_per_minute,
            "MAX_IMAGE_PER_HOUR_PER_USER": settings.max_image_per_hour,
            "ADMIN_USER_ID": settings.admin_user_id,
        },
        "runtime_overrides": rt,
        "note": "OPENAI_CHAT_MODEL / OPENAI_IMAGE_MODEL из runtime переопределяют env для чата и картинок.",
    }


async def admin_set_config(key: str, value: str) -> str:
    await runtime_config_store.set_runtime_key(key, value)
    return "ok"


async def admin_get_last_errors(limit: int) -> str:
    lim = max(1, min(int(limit), 500))
    path = LOGS_DIR / "app.log"
    if not path.exists():
        return ""
    lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    tail = lines[-lim:]
    return "\n".join(tail)


DANGEROUS_TOOLS = frozenset(
    {
        "admin_broadcast",
        "admin_clear_history",
        "admin_clear_profile",
        "admin_set_config",
    }
)


def tool_definitions_openai() -> list[dict[str, Any]]:
    return [
        {"type": "function", "function": {"name": "admin_stats_today", "parameters": {"type": "object", "properties": {}}}},
        {
            "type": "function",
            "function": {
                "name": "admin_activity_for_date",
                "description": "Кто писал/стучался в бота за день: уникальные user_id, имена из Telegram, счётчики запросов/фото/голоса/картинок. Для «сегодня» date не передавать.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "date": {
                            "type": "string",
                            "description": "YYYY-MM-DD или пусто = сегодня по TZ бота",
                        },
                    },
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "admin_stats_range",
                "parameters": {
                    "type": "object",
                    "properties": {"days": {"type": "integer"}},
                    "required": ["days"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "admin_top_users_by_requests",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "date": {"type": "string"},
                        "limit": {"type": "integer"},
                    },
                    "required": ["date"],
                },
            },
        },
        {"type": "function", "function": {"name": "admin_users_count", "parameters": {"type": "object", "properties": {}}}},
        {
            "type": "function",
            "function": {
                "name": "admin_list_users",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "limit": {"type": "integer"},
                        "offset": {"type": "integer"},
                    },
                    "required": ["limit", "offset"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "admin_user_get",
                "parameters": {
                    "type": "object",
                    "properties": {"user_id": {"type": "integer"}},
                    "required": ["user_id"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "admin_user_set_subscribed",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "user_id": {"type": "integer"},
                        "subscribed": {"type": "boolean"},
                    },
                    "required": ["user_id", "subscribed"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "admin_user_mark_blocked",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "user_id": {"type": "integer"},
                        "blocked": {"type": "boolean"},
                    },
                    "required": ["user_id", "blocked"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "admin_get_history",
                "parameters": {
                    "type": "object",
                    "properties": {"user_id": {"type": "integer"}},
                    "required": ["user_id"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "admin_clear_history",
                "parameters": {
                    "type": "object",
                    "properties": {"user_id": {"type": "integer"}},
                    "required": ["user_id"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "admin_get_profile",
                "parameters": {
                    "type": "object",
                    "properties": {"user_id": {"type": "integer"}},
                    "required": ["user_id"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "admin_update_profile",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "user_id": {"type": "integer"},
                        "patch": {"type": "object"},
                    },
                    "required": ["user_id", "patch"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "admin_clear_profile",
                "parameters": {
                    "type": "object",
                    "properties": {"user_id": {"type": "integer"}},
                    "required": ["user_id"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "admin_broadcast",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "text": {"type": "string"},
                        "only_subscribed": {"type": "boolean"},
                    },
                    "required": ["text"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "admin_send_fact_now",
                "parameters": {
                    "type": "object",
                    "properties": {"test_user_id": {"type": ["integer", "null"]}},
                },
            },
        },
        {"type": "function", "function": {"name": "admin_scheduler_status", "parameters": {"type": "object", "properties": {}}}},
        {"type": "function", "function": {"name": "admin_get_config", "parameters": {"type": "object", "properties": {}}}},
        {
            "type": "function",
            "function": {
                "name": "admin_set_config",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "key": {"type": "string"},
                        "value": {"type": "string"},
                    },
                    "required": ["key", "value"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "admin_get_last_errors",
                "parameters": {
                    "type": "object",
                    "properties": {"limit": {"type": "integer"}},
                    "required": ["limit"],
                },
            },
        },
    ]


def _as_int(v: Any, default: int | None = None) -> int | None:
    if v is None:
        return default
    try:
        return int(v)
    except (TypeError, ValueError):
        return default


async def dispatch_tool(name: str, args: dict[str, Any]) -> Any:
    if name == "admin_broadcast":
        return {"pending_broadcast": args}
    if name == "admin_send_fact_now":
        return {"pending_fact": args}
    a = args or {}
    try:
        if name == "admin_stats_today":
            return await admin_stats_today()
        if name == "admin_activity_for_date":
            ds = a.get("date")
            return await admin_activity_for_date(str(ds).strip() if ds else None)
        if name == "admin_stats_range":
            days = _as_int(a.get("days"), 7) or 7
            return await admin_stats_range(days)
        if name == "admin_top_users_by_requests":
            if not a.get("date"):
                return {"error": "нужен параметр date (YYYY-MM-DD)"}
            lim = _as_int(a.get("limit"), 10) or 10
            return await admin_top_users_by_requests(str(a["date"]), lim)
        if name == "admin_users_count":
            return await admin_users_count()
        if name == "admin_list_users":
            lim = _as_int(a.get("limit"), 20) or 20
            off = _as_int(a.get("offset"), 0) or 0
            return await admin_list_users(lim, off)
        if name == "admin_user_get":
            uid = _as_int(a.get("user_id"))
            if uid is None:
                return {"error": "нужен user_id"}
            return await admin_user_get(uid)
        if name == "admin_user_set_subscribed":
            uid = _as_int(a.get("user_id"))
            if uid is None or "subscribed" not in a:
                return {"error": "нужны user_id и subscribed"}
            return await admin_user_set_subscribed(uid, bool(a["subscribed"]))
        if name == "admin_user_mark_blocked":
            uid = _as_int(a.get("user_id"))
            if uid is None or "blocked" not in a:
                return {"error": "нужны user_id и blocked"}
            return await admin_user_mark_blocked(uid, bool(a["blocked"]))
        if name == "admin_get_history":
            uid = _as_int(a.get("user_id"))
            if uid is None:
                return {"error": "нужен user_id"}
            return await admin_get_history(uid)
        if name == "admin_clear_history":
            uid = _as_int(a.get("user_id"))
            if uid is None:
                return {"error": "нужен user_id"}
            return await admin_clear_history(uid)
        if name == "admin_get_profile":
            uid = _as_int(a.get("user_id"))
            if uid is None:
                return {"error": "нужен user_id"}
            return await admin_get_profile(uid)
        if name == "admin_update_profile":
            uid = _as_int(a.get("user_id"))
            if uid is None:
                return {"error": "нужен user_id"}
            return await admin_update_profile(uid, dict(a.get("patch") or {}))
        if name == "admin_clear_profile":
            uid = _as_int(a.get("user_id"))
            if uid is None:
                return {"error": "нужен user_id"}
            return await admin_clear_profile(uid)
        if name == "admin_get_config":
            return await admin_get_config()
        if name == "admin_set_config":
            if not a.get("key") or a.get("value") is None:
                return {"error": "нужны key и value"}
            return await admin_set_config(str(a["key"]), str(a["value"]))
        if name == "admin_get_last_errors":
            lim = _as_int(a.get("limit"), 50) or 50
            return await admin_get_last_errors(lim)
        if name == "admin_scheduler_status":
            return await admin_scheduler_status()
    except Exception as e:
        log.exception("dispatch_tool %s", name)
        return {"error": str(e)}
    return {"error": f"unknown tool {name}"}


def format_tool_result(name: str, result: Any) -> str:
    if isinstance(result, (dict, list)):
        try:
            return json.dumps(result, ensure_ascii=False, indent=2)[:3500]
        except Exception:
            return str(result)[:3500]
    return str(result)[:3500]
