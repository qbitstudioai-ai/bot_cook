from __future__ import annotations

from typing import Any

from config import DATA_DIR

from .file_store import JsonFileStore

_store = JsonFileStore(DATA_DIR / "histories.json")

MAX_MSG = 20
MAX_CLARIFICATION_ROUNDS = 2

MODES = ("menu", "week", "exquisite", "fine_dining", "evening")


def _uid(user_id: int) -> str:
    return str(user_id)


async def get_history(user_id: int) -> dict[str, Any]:
    data = await _store.read()
    key = _uid(user_id)
    if key not in data:
        data[key] = {
            "mode": "menu",
            "user_msgs": [],
            "bot_msgs": [],
            "clarification_rounds": 0,
        }
        await _store.write(data)
    elif "clarification_rounds" not in data[key]:
        data[key]["clarification_rounds"] = 0
        await _store.write(data)
    return data[key]


async def set_mode(user_id: int, mode: str) -> None:
    if mode not in MODES:
        mode = "menu"
    data = await _store.read()
    key = _uid(user_id)
    if key not in data:
        data[key] = {
            "mode": mode,
            "user_msgs": [],
            "bot_msgs": [],
            "clarification_rounds": 0,
        }
    else:
        data[key]["mode"] = mode
        data[key]["clarification_rounds"] = 0
    await _store.write(data)


async def append_user_msg(user_id: int, text: str) -> None:
    data = await _store.read()
    key = _uid(user_id)
    h = data.get(key) or {
        "mode": "menu",
        "user_msgs": [],
        "bot_msgs": [],
        "clarification_rounds": 0,
    }
    msgs: list[str] = h.setdefault("user_msgs", [])
    msgs.append(text)
    h["user_msgs"] = msgs[-MAX_MSG:]
    data[key] = h
    await _store.write(data)


async def append_bot_msg(user_id: int, text: str) -> None:
    data = await _store.read()
    key = _uid(user_id)
    h = data.get(key) or {
        "mode": "menu",
        "user_msgs": [],
        "bot_msgs": [],
        "clarification_rounds": 0,
    }
    msgs: list[str] = h.setdefault("bot_msgs", [])
    msgs.append(text)
    h["bot_msgs"] = msgs[-MAX_MSG:]
    data[key] = h
    await _store.write(data)


async def get_clarification_rounds(user_id: int) -> int:
    h = await get_history(user_id)
    try:
        return max(0, min(MAX_CLARIFICATION_ROUNDS, int(h.get("clarification_rounds") or 0)))
    except (TypeError, ValueError):
        return 0


async def reset_clarification_rounds(user_id: int) -> None:
    data = await _store.read()
    key = _uid(user_id)
    if key not in data:
        return
    data[key]["clarification_rounds"] = 0
    await _store.write(data)


async def increment_clarification_rounds(user_id: int) -> None:
    n = await get_clarification_rounds(user_id)
    if n >= MAX_CLARIFICATION_ROUNDS:
        return
    data = await _store.read()
    key = _uid(user_id)
    h = data.get(key) or {
        "mode": "menu",
        "user_msgs": [],
        "bot_msgs": [],
        "clarification_rounds": 0,
    }
    h["clarification_rounds"] = n + 1
    data[key] = h
    await _store.write(data)


async def clear_history(user_id: int) -> None:
    data = await _store.read()
    key = _uid(user_id)
    if key in data:
        data[key]["user_msgs"] = []
        data[key]["bot_msgs"] = []
        data[key]["clarification_rounds"] = 0
        await _store.write(data)


async def get_all_histories() -> dict[str, Any]:
    return await _store.read()
