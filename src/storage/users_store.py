from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from config import DATA_DIR

from .file_store import JsonFileStore

_store = JsonFileStore(DATA_DIR / "users.json")


def _uid(user_id: int) -> str:
    return str(user_id)


async def ensure_user(
    user_id: int,
    *,
    username: str | None = None,
    first_name: str | None = None,
) -> dict[str, Any]:
    data = await _store.read()
    key = _uid(user_id)
    now = datetime.now(timezone.utc).isoformat()
    if key not in data:
        data[key] = {
            "first_seen": now,
            "last_seen": now,
            "subscribed_to_facts": True,
            "blocked": False,
            "username": username,
            "first_name": first_name,
            "last_fact_sent": None,
            "admin_mode": False,
        }
    else:
        u = data[key]
        u["last_seen"] = now
        if username is not None:
            u["username"] = username
        if first_name is not None:
            u["first_name"] = first_name
    await _store.write(data)
    return data[key]


async def get_user(user_id: int) -> dict[str, Any] | None:
    data = await _store.read()
    return data.get(_uid(user_id))


async def set_subscribed(user_id: int, subscribed: bool) -> None:
    data = await _store.read()
    key = _uid(user_id)
    if key not in data:
        await ensure_user(user_id)
        data = await _store.read()
    data[key]["subscribed_to_facts"] = subscribed
    await _store.write(data)


async def mark_blocked(user_id: int, blocked: bool) -> None:
    data = await _store.read()
    key = _uid(user_id)
    if key not in data:
        data[key] = {
            "first_seen": datetime.now(timezone.utc).isoformat(),
            "last_seen": datetime.now(timezone.utc).isoformat(),
            "subscribed_to_facts": True,
            "blocked": blocked,
        }
    else:
        data[key]["blocked"] = blocked
    await _store.write(data)


async def set_last_fact_sent(user_id: int, day: str) -> None:
    data = await _store.read()
    key = _uid(user_id)
    if key not in data:
        await ensure_user(user_id)
        data = await _store.read()
    data[key]["last_fact_sent"] = day
    await _store.write(data)


async def set_admin_mode(user_id: int, enabled: bool) -> None:
    data = await _store.read()
    key = _uid(user_id)
    if key not in data:
        await ensure_user(user_id)
        data = await _store.read()
    data[key]["admin_mode"] = enabled
    await _store.write(data)


async def get_admin_mode(user_id: int) -> bool:
    u = await get_user(user_id)
    return bool(u and u.get("admin_mode"))


async def list_all_users() -> dict[str, Any]:
    return await _store.read()


async def count_users() -> int:
    data = await _store.read()
    return len(data)
