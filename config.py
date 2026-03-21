from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
LOGS_DIR = BASE_DIR / "logs"

# Явный путь: иначе при запуске не из корня проекта .env не находится
load_dotenv(BASE_DIR / ".env")
load_dotenv()  # дублирующие ключи из cwd не перезапишут уже загруженные


def _env_int(name: str, default: int) -> int:
    raw = os.getenv(name)
    if raw is None or raw.strip() == "":
        return default
    try:
        return int(raw)
    except ValueError:
        return default


@dataclass
class Settings:
    bot_token: str = field(default_factory=lambda: os.getenv("BOT_TOKEN", "").strip())
    openai_api_key: str = field(default_factory=lambda: os.getenv("OPENAI_API_KEY", "").strip())
    openai_chat_model: str = field(
        default_factory=lambda: os.getenv("OPENAI_CHAT_MODEL", "gpt-4o-mini").strip()
    )
    openai_vision_model: str = field(
        default_factory=lambda: os.getenv("OPENAI_VISION_MODEL", "gpt-4o-mini").strip()
    )
    openai_stt_model: str = field(
        default_factory=lambda: os.getenv("OPENAI_STT_MODEL", "whisper-1").strip()
    )
    openai_image_model: str = field(
        default_factory=lambda: os.getenv("OPENAI_IMAGE_MODEL", "gpt-image-1").strip()
    )
    admin_user_id: int = field(default_factory=lambda: _env_int("ADMIN_USER_ID", 8551799817))
    tz: str = field(default_factory=lambda: os.getenv("TZ", "Europe/Moscow").strip())
    max_msg_per_minute: int = field(
        default_factory=lambda: _env_int("MAX_MSG_PER_MINUTE_PER_USER", 10)
    )
    max_image_per_hour: int = field(
        default_factory=lambda: _env_int("MAX_IMAGE_PER_HOUR_PER_USER", 3)
    )

    def validate(self) -> None:
        env_path = BASE_DIR / ".env"
        if not self.bot_token:
            hint = (
                f"Укажи BOT_TOKEN=... в файле {env_path} (без кавычек и пробелов вокруг =). "
                "Токен выдаёт @BotFather."
            )
            if not env_path.is_file():
                hint += f" Файл .env не найден — скопируй .env.example в .env."
            raise RuntimeError(f"BOT_TOKEN не задан. {hint}")
        if not self.openai_api_key:
            raise RuntimeError(
                f"OPENAI_API_KEY не задан. Добавь ключ в {BASE_DIR / '.env'}."
            )


settings = Settings()
