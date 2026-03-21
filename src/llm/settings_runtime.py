from __future__ import annotations

from config import settings

from src.storage.runtime_config_store import get_runtime


async def effective_chat_model() -> str:
    rt = await get_runtime()
    m = rt.get("OPENAI_CHAT_MODEL")
    if m is not None and str(m).strip():
        return str(m).strip()
    return settings.openai_chat_model


async def effective_image_model() -> str:
    rt = await get_runtime()
    m = rt.get("OPENAI_IMAGE_MODEL")
    if m is not None and str(m).strip():
        return str(m).strip()
    return settings.openai_image_model
