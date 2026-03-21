from __future__ import annotations

from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

from config import DATA_DIR, settings

from .file_store import JsonFileStore

_store = JsonFileStore(DATA_DIR / "stats.json")


def _today_key() -> str:
    tz = ZoneInfo(settings.tz)
    return datetime.now(tz).strftime("%Y-%m-%d")


async def touch_user_day(user_id: int) -> None:
    data = await _store.read()
    key = _today_key()
    day = data.get(key) or {
        "unique_user_ids": [],
        "requests": 0,
        "images_generated": 0,
        "voice_requests": 0,
        "photo_requests": 0,
        "errors": 0,
    }
    uids: list = day.setdefault("unique_user_ids", [])
    sid = str(user_id)
    if sid not in uids:
        uids.append(sid)
    data[key] = day
    await _store.write(data)


async def inc_requests(user_id: int) -> None:
    await touch_user_day(user_id)
    data = await _store.read()
    key = _today_key()
    day = data[key]
    day["requests"] = int(day.get("requests", 0)) + 1
    await _store.write(data)


async def inc_images() -> None:
    data = await _store.read()
    key = _today_key()
    if key not in data:
        data[key] = {
            "unique_user_ids": [],
            "requests": 0,
            "images_generated": 0,
            "voice_requests": 0,
            "photo_requests": 0,
            "errors": 0,
        }
    data[key]["images_generated"] = int(data[key].get("images_generated", 0)) + 1
    await _store.write(data)


async def inc_voice() -> None:
    data = await _store.read()
    key = _today_key()
    if key not in data:
        data[key] = {
            "unique_user_ids": [],
            "requests": 0,
            "images_generated": 0,
            "voice_requests": 0,
            "photo_requests": 0,
            "errors": 0,
        }
    data[key]["voice_requests"] = int(data[key].get("voice_requests", 0)) + 1
    await _store.write(data)


async def inc_photo() -> None:
    data = await _store.read()
    key = _today_key()
    if key not in data:
        data[key] = {
            "unique_user_ids": [],
            "requests": 0,
            "images_generated": 0,
            "voice_requests": 0,
            "photo_requests": 0,
            "errors": 0,
        }
    data[key]["photo_requests"] = int(data[key].get("photo_requests", 0)) + 1
    await _store.write(data)


async def inc_errors() -> None:
    data = await _store.read()
    key = _today_key()
    if key not in data:
        data[key] = {
            "unique_user_ids": [],
            "requests": 0,
            "images_generated": 0,
            "voice_requests": 0,
            "photo_requests": 0,
            "errors": 0,
        }
    data[key]["errors"] = int(data[key].get("errors", 0)) + 1
    await _store.write(data)


async def get_stats() -> dict[str, Any]:
    return await _store.read()


def summarize_day(day: dict[str, Any]) -> dict[str, Any]:
    uids = day.get("unique_user_ids") or []
    return {
        "unique_users": len(set(uids)),
        "requests": int(day.get("requests", 0)),
        "images_generated": int(day.get("images_generated", 0)),
        "voice_requests": int(day.get("voice_requests", 0)),
        "photo_requests": int(day.get("photo_requests", 0)),
        "errors": int(day.get("errors", 0)),
    }
