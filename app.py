from __future__ import annotations

import asyncio
import logging

from aiogram import Bot, Dispatcher
from aiogram.exceptions import TelegramNetworkError
from aiogram.fsm.storage.memory import MemoryStorage

from config import DATA_DIR, LOGS_DIR, settings
from src.scheduler.jobs import setup_scheduler
from src.telegram.handlers import router
from src.telegram.middlewares import StatsMiddleware
from src.utils.logging import setup_logging

log = logging.getLogger(__name__)

_START_RETRIES = 5
_START_RETRY_DELAY_SEC = 5.0


async def _wait_for_telegram(bot: Bot) -> None:
    """Проверка доступности api.telegram.org до старта long polling (DNS/сеть/VPN)."""
    last_err: BaseException | None = None
    for attempt in range(1, _START_RETRIES + 1):
        try:
            me = await bot.get_me()
            log.info("Подключение к Telegram OK, бот: @%s", me.username or me.id)
            return
        except TelegramNetworkError as e:
            last_err = e
            log.warning(
                "Нет связи с Telegram (попытка %s/%s): %s",
                attempt,
                _START_RETRIES,
                e,
            )
            if attempt < _START_RETRIES:
                await asyncio.sleep(_START_RETRY_DELAY_SEC)
    log.error("Не удалось подключиться к Telegram после %s попыток", _START_RETRIES)
    print(
        "\n---\n"
        "Не удаётся открыть соединение с api.telegram.org (ошибка DNS или сети).\n"
        "Что проверить:\n"
        "  • Есть ли интернет.\n"
        "  • Не блокирует ли провайдер/офис Telegram — попробуй VPN.\n"
        "  • DNS: смена на 8.8.8.8 / 1.1.1.1 в настройках сети Windows.\n"
        "  • Антивирус и фаервол.\n"
        f"Последняя ошибка: {last_err}\n---\n"
    )
    raise SystemExit(1) from last_err


async def main() -> None:
    settings.validate()
    setup_logging()
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    LOGS_DIR.mkdir(parents=True, exist_ok=True)

    bot = Bot(token=settings.bot_token)
    dp = Dispatcher(storage=MemoryStorage())
    dp.update.middleware(StatsMiddleware())
    dp.include_router(router)
    setup_scheduler(bot)

    log.info("Анастасия запускается (long polling)…")
    await _wait_for_telegram(bot)
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
