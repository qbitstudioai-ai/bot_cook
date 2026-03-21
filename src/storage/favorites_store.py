from __future__ import annotations

import uuid
from typing import Any

from config import DATA_DIR

from .file_store import JsonFileStore

_store = JsonFileStore(DATA_DIR / "favorites.json")

MAX_FAVORITES_PER_USER = 50


def _uid(user_id: int) -> str:
    return str(user_id)


async def list_entries(user_id: int) -> list[dict[str, str]]:
    data = await _store.read()
    raw = data.get(_uid(user_id))
    if not raw:
        return []
    if isinstance(raw, list):
        return [x for x in raw if isinstance(x, dict) and x.get("id") and x.get("recipe")]
    return []


async def find_by_id(user_id: int, entry_id: str) -> dict[str, str] | None:
    eid = (entry_id or "").strip()
    if not eid:
        return None
    for e in await list_entries(user_id):
        if str(e.get("id")) == eid:
            return e
    return None


async def has_duplicate_recipe(user_id: int, recipe: str) -> bool:
    r = (recipe or "").strip()
    if not r:
        return False
    for e in await list_entries(user_id):
        if (e.get("recipe") or "").strip() == r:
            return True
    return False


async def remove_entry(user_id: int, entry_id: str) -> bool:
    eid = (entry_id or "").strip()
    if not eid:
        return False
    data = await _store.read()
    key = _uid(user_id)
    lst = list(data.get(key, []))
    new = [x for x in lst if str(x.get("id")) != eid]
    if len(new) == len(lst):
        return False
    data[key] = new
    await _store.write(data)
    return True


async def clear_all(user_id: int) -> int:
    data = await _store.read()
    key = _uid(user_id)
    lst = list(data.get(key, []))
    n = len(lst)
    if n:
        data[key] = []
        await _store.write(data)
    return n


async def add_entry(user_id: int, title: str, recipe: str) -> dict[str, str]:
    title = (title or "").strip()[:200]
    recipe = (recipe or "").strip()
    if not title:
        title = "Без названия"
    if not recipe:
        raise ValueError("empty recipe")

    data = await _store.read()
    key = _uid(user_id)
    lst: list[dict[str, Any]] = list(data.get(key, []))
    eid = uuid.uuid4().hex[:10]
    entry: dict[str, str] = {"id": eid, "title": title, "recipe": recipe}
    lst.insert(0, entry)
    lst = lst[:MAX_FAVORITES_PER_USER]
    data[key] = lst
    await _store.write(data)
    return entry
