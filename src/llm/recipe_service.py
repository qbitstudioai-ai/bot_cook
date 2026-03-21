from __future__ import annotations

import logging
import re
from typing import Any

from src.storage import history_store, profile_store
from src.utils.text import is_full_recipe_reply, needs_mandatory_clarification

from .client import client
from .prompts import (
    BASE_SYSTEM_PROMPT,
    MANDATORY_CLARIFICATION_BLOCK,
    MODE_PROMPTS,
    clarification_counter_block,
)
from .settings_runtime import effective_chat_model

log = logging.getLogger(__name__)


def _user_identity_block(first_name: str | None, username: str | None) -> str:
    fn = (first_name or "").strip()
    un = (username or "").strip().lstrip("@")
    if not fn and not un:
        return ""
    lines = ["Собеседник в Telegram:"]
    if fn:
        lines.append(f"• Имя (first_name): {fn}")
    if un:
        lines.append(f"• Username: @{un}")
    lines.append("Используй имя для обращения, если оно указано.")
    return "\n".join(lines)


def _profile_block(p: dict[str, Any]) -> str:
    parts = [
        f"Аллергии: {', '.join(p.get('allergies') or []) or '—'}",
        f"Не люблю: {', '.join(p.get('dislikes') or []) or '—'}",
        f"Диета: {', '.join(p.get('diet') or []) or '—'}",
        f"Предпочтения: {', '.join(p.get('preferences') or []) or '—'}",
    ]
    if (p.get("notes") or "").strip():
        parts.append(f"Заметки: {p['notes'].strip()}")
    return "Профиль пользователя:\n" + "\n".join(parts)


def _history_messages(user_msgs: list[str], bot_msgs: list[str]) -> list[dict[str, str]]:
    out: list[dict[str, str]] = []
    n = min(len(user_msgs), len(bot_msgs))
    for i in range(n):
        out.append({"role": "user", "content": user_msgs[i]})
        out.append({"role": "assistant", "content": bot_msgs[i]})
    if len(user_msgs) > n:
        out.append({"role": "user", "content": user_msgs[-1]})
    return out[-40:]


def parse_buttons_line(text: str) -> tuple[str, list[str]]:
    if "BUTTONS:" not in text:
        return text, []
    idx = text.rfind("BUTTONS:")
    main = text[:idx].rstrip()
    tail = text[idx + len("BUTTONS:") :].strip()
    opts = [o.strip() for o in tail.split("|") if o.strip()]
    return main, opts[:3]


async def chat_reply(
    user_id: int,
    user_text: str,
    *,
    extra_system: str | None = None,
    image_context_note: str | None = None,
    user_first_name: str | None = None,
    user_username: str | None = None,
) -> tuple[str, list[str]]:
    hist = await history_store.get_history(user_id)
    mode = hist.get("mode") or "menu"
    mode_prompt = MODE_PROMPTS.get(mode, MODE_PROMPTS["menu"])
    prof = await profile_store.get_profile(user_id)

    rounds = await history_store.get_clarification_rounds(user_id)
    force_clarification = rounds < history_store.MAX_CLARIFICATION_ROUNDS and needs_mandatory_clarification(
        user_text
    )
    system = (
        BASE_SYSTEM_PROMPT
        + "\n\n"
        + clarification_counter_block(rounds)
        + "\n\n"
        + mode_prompt
    )
    if extra_system:
        system += "\n\n" + extra_system
    if image_context_note:
        system += "\n\n" + image_context_note

    uid_block = _user_identity_block(user_first_name, user_username)
    if uid_block:
        system += "\n\n" + uid_block

    system += "\n\n" + _profile_block(prof)

    if force_clarification:
        system += "\n\n" + MANDATORY_CLARIFICATION_BLOCK

    msgs: list[dict[str, Any]] = [{"role": "system", "content": system}]
    msgs.extend(_history_messages(hist.get("user_msgs") or [], hist.get("bot_msgs") or []))
    if not msgs or msgs[-1]["role"] != "user":
        msgs.append({"role": "user", "content": user_text})
    else:
        msgs[-1] = {"role": "user", "content": user_text}

    model = await effective_chat_model()
    resp = await client.chat.completions.create(
        model=model,
        messages=msgs,
        temperature=0.5 if force_clarification else 0.85,
        max_tokens=3500,
    )
    raw = (resp.choices[0].message.content or "").strip()
    main, buttons = parse_buttons_line(raw)

    model_ignored_clar = force_clarification and is_full_recipe_reply(main)
    if model_ignored_clar:
        log.warning(
            "chat_reply: model returned full recipe despite force_clarification uid=%s rounds=%s",
            user_id,
            rounds,
        )
        low = user_text.lower()
        if re.search(r"\bнедел", low) or "meal prep" in low or "mealprep" in low.replace(" ", ""):
            fallback = (
                "Запрос на неделю понятен, но тип блюда неясен — без этого я только угадываю. "
                "Что ближе?\n\n"
                "BUTTONS: Суп или другое первое | Второе с гарниром | Без разницы — удиви"
            )
        else:
            fallback = (
                "Формулировка слишком общая — давай сузим. Какое направление?\n\n"
                "BUTTONS: что-то мясное | рыба / морепродукты | вегетарианское"
            )
        main, buttons = parse_buttons_line(fallback)

    if force_clarification:
        log.info(
            "chat_reply force_clar uid=%s rounds=%s model_ignored=%s final_buttons=%s",
            user_id,
            rounds,
            model_ignored_clar,
            len(buttons),
        )

    return main, buttons


async def recipe_for_dish_guess(
    user_id: int,
    dish_guess: str,
    *,
    user_first_name: str | None = None,
    user_username: str | None = None,
) -> tuple[str, list[str]]:
    note = (
        "Пользователь прислал фото блюда. Ты примерно распознала его как: "
        f"«{dish_guess}». Дай полноценный рецепт в нужном формате с учётом этого. "
        "Дозировки соли и специй — реалистичные, как в базовых правилах бота (без завышения)."
    )
    return await chat_reply(
        user_id,
        f"Вот что на фото (наш guess): {dish_guess}. Дай рецепт.",
        extra_system=note,
        user_first_name=user_first_name,
        user_username=user_username,
    )
