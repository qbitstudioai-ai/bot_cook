from __future__ import annotations

from typing import Any

from config import DATA_DIR

from .file_store import JsonFileStore

_store = JsonFileStore(DATA_DIR / "runtime_config.json")

SAFE_KEYS = frozenset(
    {
        "MAX_MSG_PER_MINUTE_PER_USER",
        "MAX_IMAGE_PER_HOUR_PER_USER",
        "morning_facts_enabled",
        "OPENAI_CHAT_MODEL",
        "OPENAI_IMAGE_MODEL",
    }
)


async def get_runtime() -> dict[str, Any]:
    data = await _store.read()
    if not isinstance(data, dict):
        return {}
    return data


async def set_runtime_key(key: str, value: str) -> None:
    if key not in SAFE_KEYS:
        raise ValueError("Ключ недоступен для изменения")
    data = await get_runtime()
    data[key] = value
    await _store.write(data)
