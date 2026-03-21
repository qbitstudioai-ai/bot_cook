from __future__ import annotations

import logging

from aiogram import Bot

from src.storage import users_store

log = logging.getLogger(__name__)


async def run_broadcast(bot: Bot, text: str, only_subscribed: bool = True) -> dict[str, int]:
    data = await users_store.list_all_users()
    sent = 0
    errors = 0
    for uid_str, u in data.items():
        if only_subscribed and not u.get("subscribed_to_facts", True):
            continue
        if u.get("blocked"):
            continue
        uid = int(uid_str)
        try:
            await bot.send_message(uid, text[:4096])
            sent += 1
        except Exception as e:
            errors += 1
            log.warning("Broadcast fail uid=%s: %s", uid, e)
    log.info("Broadcast done sent=%s errors=%s", sent, errors)
    return {"sent": sent, "errors": errors}
