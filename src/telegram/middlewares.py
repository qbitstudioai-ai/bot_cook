from __future__ import annotations

import logging
from typing import Any, Awaitable, Callable, Dict

from aiogram import BaseMiddleware
from aiogram.types import CallbackQuery, Message, TelegramObject

from config import settings

from src.storage import runtime_config_store, stats_store

log = logging.getLogger(__name__)


async def effective_msg_limit() -> int:
    rt = await runtime_config_store.get_runtime()
    raw = rt.get("MAX_MSG_PER_MINUTE_PER_USER")
    if raw is None:
        return settings.max_msg_per_minute
    try:
        return int(raw)
    except (TypeError, ValueError):
        return settings.max_msg_per_minute


async def effective_image_limit() -> int:
    rt = await runtime_config_store.get_runtime()
    raw = rt.get("MAX_IMAGE_PER_HOUR_PER_USER")
    if raw is None:
        return settings.max_image_per_hour
    try:
        return int(raw)
    except (TypeError, ValueError):
        return settings.max_image_per_hour


class StatsMiddleware(BaseMiddleware):
    async def __call__(
        self,
        handler: Callable[[TelegramObject, Dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: Dict[str, Any],
    ) -> Any:
        if isinstance(event, Message) and not event.from_user:
            return await handler(event, data)
        if isinstance(event, Message):
            if event.text and event.text.startswith("/"):
                pass
            elif event.content_type in ("text", "photo", "voice", "video_note"):
                try:
                    await stats_store.inc_requests(event.from_user.id)
                except Exception:
                    log.exception("stats inc_requests")
        return await handler(event, data)
