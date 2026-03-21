from __future__ import annotations

import asyncio
import logging
from datetime import datetime
from typing import TYPE_CHECKING, Any

from aiogram import Bot
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger
from zoneinfo import ZoneInfo

from config import settings

from src.llm.client import client
from src.llm.prompts import BASE_SYSTEM_PROMPT
from src.llm.settings_runtime import effective_chat_model
from src.storage import stats_store, users_store

if TYPE_CHECKING:
    pass

log = logging.getLogger(__name__)

_scheduler: AsyncIOScheduler | None = None


def scheduler_snapshot() -> dict[str, Any]:
    sch = _scheduler
    if not sch:
        return {"running": False}
    jobs = []
    for j in sch.get_jobs():
        jobs.append({"id": j.id, "next_run": str(j.next_run_time)})
    return {"running": sch.running, "jobs": jobs}


async def _generate_morning_fact_text() -> str:
    tz = ZoneInfo(settings.tz)
    now = datetime.now(tz)
    human = now.strftime("%d %B")
    sys_msg = (
        BASE_SYSTEM_PROMPT
        + "\n\nСейчас утренняя рассылка. Напиши 5–10 строк интересных фактов о еде на русском, дружелюбно, на «ты». "
        f"В начале можно: «Сегодня {human}…» (месяц по-русски в тексте сама). "
        "Без канцелярита. В конце СТРОГО одна строка: Если хочешь отказаться от рассылки интересных фактов — нажми /stop"
    )
    model = await effective_chat_model()
    resp = await client.chat.completions.create(
        model=model,
        messages=[{"role": "system", "content": sys_msg}],
        temperature=0.9,
        max_tokens=800,
    )
    return (resp.choices[0].message.content or "").strip()


async def send_morning_facts_job(bot: Bot) -> None:
    from src.storage import runtime_config_store

    rt = await runtime_config_store.get_runtime()
    if str(rt.get("morning_facts_enabled", "true")).lower() in ("0", "false", "no"):
        log.info("Morning facts disabled by runtime config")
        return

    tz = ZoneInfo(settings.tz)
    today = datetime.now(tz).strftime("%Y-%m-%d")
    data = await users_store.list_all_users()
    text = await _generate_morning_fact_text()
    sent = 0
    errors = 0
    for uid_str, u in data.items():
        if not u.get("subscribed_to_facts", True):
            continue
        if u.get("blocked"):
            continue
        if u.get("last_fact_sent") == today:
            continue
        uid = int(uid_str)
        try:
            await bot.send_message(uid, text)
            await users_store.set_last_fact_sent(uid, today)
            sent += 1
            await asyncio.sleep(0.05)
        except Exception as e:
            errors += 1
            log.warning("Morning fact fail uid=%s: %s", uid, e)
            try:
                await users_store.mark_blocked(uid, True)
            except Exception:
                pass
            await stats_store.inc_errors()
    log.info("Morning facts done: sent=%s errors=%s", sent, errors)


async def send_morning_fact_to_user(bot: Bot, user_id: int) -> None:
    text = await _generate_morning_fact_text()
    await bot.send_message(user_id, text)


def setup_scheduler(bot: Bot) -> AsyncIOScheduler:
    global _scheduler
    sch = AsyncIOScheduler(timezone=settings.tz)
    trigger = CronTrigger(hour=10, minute=0, timezone=settings.tz)
    sch.add_job(
        send_morning_facts_job,
        trigger,
        args=[bot],
        id="morning_facts",
        replace_existing=True,
        misfire_grace_time=3600,
        coalesce=True,
        max_instances=1,
    )
    sch.start()
    _scheduler = sch
    log.info("APScheduler started (10:00 %s morning facts)", settings.tz)
    return sch
