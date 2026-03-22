# Анастасия — Telegram-бот-повар

Мультимодальный бот на **Python 3.11+**, **aiogram 3.x**, **OpenAI API**, **APScheduler**, **Docker**. Данные — JSON в `data/` (в т.ч. `favorites.json` — избранные рецепты: `title` и `recipe` отдельно), логи — `logs/app.log` (ротация).

> Для поля **About** на GitHub и списка topics см. [.github/about-repository.md](.github/about-repository.md).

**Интерфейс Telegram:** размер шрифта на кнопках и «прозрачный» фон с рисунком **недоступны** Bot API — используются эмодзи для визуального акцента. Уточняющие и избранные пункты выводятся **одна кнопка в ряд**, чтобы длиннее помещался текст.

**Избранное:** у каждого пункта в списке есть строка **удаления**; внизу — **«Удалить всё»** с подтверждением. После открытия рецепта из избранного можно удалить его отдельным сообщением с кнопкой.

## Быстрый старт

1. Скопируйте окружение:

   ```bash
   cp .env.example .env
   ```

   Заполните `BOT_TOKEN`, `OPENAI_API_KEY`, при необходимости модели и `ADMIN_USER_ID`.

2. Запуск в Docker:

   ```bash
   docker compose up -d --build
   ```

   **Portainer:** в стеке укажите переменные (`BOT_TOKEN`, `OPENAI_API_KEY`, …) в блоке *Environment variables*. Файл `.env` на сервере не обязателен — в `docker-compose.yml` используется подстановка `${VAR}`, а не `env_file`.

   **Ошибка `Dockerfile: no such file`:** в стеке указан `build: .`, а в каталоге Portainer есть только `docker-compose.yml` — **Dockerfile и код не попали на сервер**. Варианты:
   - деплой стека **из Git** (репозиторий целиком, с `Dockerfile` в корне);
   - или **не использовать build**: собрать образ у себя, запушить в registry и задеплоить **[docker-compose.portainer.yml](docker-compose.portainer.yml)** (только `image:` + переменная `BOT_IMAGE=...`) — см. комментарии в начале этого файла.

   **GitHub → Portainer (стек из репозитория):**
   1. Локально: `git add -A`, `git commit`, создайте репозиторий на GitHub, `git remote add origin …`, `git push -u origin main` (ветка может быть `master` — укажите её в Portainer). **Не коммитьте** `.env` — он в `.gitignore`.
   2. Portainer → **Stacks** → **Add stack** → способ **Repository**.
   3. **Repository URL** — HTTPS или SSH клонирования (для приватного репо: в Portainer задайте учётные данные / токен / deploy key).
   4. **Reference** — ветка (`main` / `master`).
   5. **Compose path** — `docker-compose.yml` (если файл в корне репозитория).
   6. В **Environment variables** добавьте `BOT_TOKEN`, `OPENAI_API_KEY` и при необходимости остальные (как в `.env.example`).
   7. **Deploy**. Portainer клонирует репо, в каталоге появятся `Dockerfile` и код — сборка `build: .` пройдёт.
   8. Обновление после `git push`: в стеке **Pull and redeploy** (или аналог в вашей версии Portainer).

3. Логи:

   ```bash
   docker compose logs -f bot
   ```

   Либо смотрите файл на хосте: `logs/app.log`.

4. Обновление:

   ```bash
   git pull
   docker compose up -d --build
   ```

## Локальный запуск (без Docker)

```bash
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env
python app.py
```

## Поведение (кратко)

- Reply-клавиатура **🍽️ Меню** → подменю режимов (**На неделю**, **Изысканное**, **Высокая кухня**, **На вечер**) и **🍴 Избранное**; уточняющие варианты и избранное — инлайн-кнопками (по одной в ряд).
- Рецепт — фиксированная структура с emoji; после текста отправляется **одно** фото блюда (в режиме «На неделю» второе фото — только если в запросе есть просьба про картинку дополнения).
- Утренние факты: **10:00** по `Europe/Moscow`, с защитой от повторов через `last_fact_sent` в `users.json`.
- Админ: кнопка **АДМИН** только для `ADMIN_USER_ID`; опасные действия (рассылка, очистка истории/профиля, смена runtime-конфига) — с подтверждением.

## Переменные окружения

См. `.env.example`. Опционально: `MAX_MSG_PER_MINUTE_PER_USER`, `MAX_IMAGE_PER_HOUR_PER_USER`.

Через админку можно менять безопасные ключи в `data/runtime_config.json` (лимиты, `morning_facts_enabled`, `OPENAI_CHAT_MODEL`, `OPENAI_IMAGE_MODEL`).
