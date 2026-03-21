from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from config import DATA_DIR

from .file_store import JsonFileStore

_store = JsonFileStore(DATA_DIR / "profiles.json")


def _uid(user_id: int) -> str:
    return str(user_id)


def _default_profile() -> dict[str, Any]:
    return {
        "allergies": [],
        "dislikes": [],
        "diet": [],
        "preferences": [],
        "notes": "",
        "updated_at": datetime.now(timezone.utc).isoformat(),
    }


async def get_profile(user_id: int) -> dict[str, Any]:
    data = await _store.read()
    key = _uid(user_id)
    if key not in data:
        data[key] = _default_profile()
        await _store.write(data)
    return data[key]


async def update_profile(user_id: int, patch: dict[str, Any]) -> dict[str, Any]:
    data = await _store.read()
    key = _uid(user_id)
    cur = data.get(key) or _default_profile()
    for k, v in patch.items():
        if k in ("allergies", "dislikes", "diet", "preferences") and isinstance(v, list):
            cur[k] = list(dict.fromkeys([str(x).strip() for x in v if str(x).strip()]))
        elif k == "notes" and isinstance(v, str):
            cur["notes"] = v.strip()
    cur["updated_at"] = datetime.now(timezone.utc).isoformat()
    data[key] = cur
    await _store.write(data)
    return cur


async def clear_profile(user_id: int) -> None:
    data = await _store.read()
    key = _uid(user_id)
    data[key] = _default_profile()
    await _store.write(data)


async def merge_profile_lists(
    user_id: int,
    *,
    allergies: list[str] | None = None,
    dislikes: list[str] | None = None,
    diet: list[str] | None = None,
    preferences: list[str] | None = None,
    notes_append: str | None = None,
) -> dict[str, Any]:
    cur = await get_profile(user_id)

    def merge(field: str, new: list[str] | None) -> None:
        if not new:
            return
        existing = set(cur.get(field) or [])
        for x in new:
            t = str(x).strip()
            if t:
                existing.add(t)
        cur[field] = sorted(existing)

    merge("allergies", allergies)
    merge("dislikes", dislikes)
    merge("diet", diet)
    merge("preferences", preferences)
    if notes_append:
        n = (cur.get("notes") or "").strip()
        add = notes_append.strip()
        if add:
            cur["notes"] = f"{n}\n{add}".strip() if n else add
    cur["updated_at"] = datetime.now(timezone.utc).isoformat()
    data = await _store.read()
    data[_uid(user_id)] = cur
    await _store.write(data)
    return cur
