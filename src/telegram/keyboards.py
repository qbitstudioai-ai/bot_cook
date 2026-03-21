from __future__ import annotations

from aiogram.types import (
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    KeyboardButton,
    ReplyKeyboardMarkup,
)

from config import settings

# Telegram не даёт менять шрифт и фон инлайн-кнопок — только текст (и эмодзи как «иллюстрация»).
INLINE_DECO = ("🥘", "🍳", "🥗", "🍲", "🍜", "🧁", "🥙", "🫕", "🍛", "🥟")

BTN_MENU = "🍽️ Меню"
BTN_ADMIN = "АДМИН"
BTN_FAVORITES = "🍴 Избранное"

MODE_LABELS = {
    "menu": "Меню",
    "week": "📅 На неделю",
    "exquisite": "✨ Изысканное",
    "fine_dining": "🍷 Высокая кухня",
    "evening": "🌙 На вечер",
}

# Текст с reply-кнопок режимов (без универсального «Меню») → внутренний код режима
REPLY_MODE_BY_LABEL: dict[str, str] = {
    MODE_LABELS["week"]: "week",
    MODE_LABELS["exquisite"]: "exquisite",
    MODE_LABELS["fine_dining"]: "fine_dining",
    MODE_LABELS["evening"]: "evening",
}


def _inline_caption(i: int, label: str, max_len: int = 58) -> str:
    d = INLINE_DECO[i % len(INLINE_DECO)]
    s = f"{d} {label}".strip()
    return s if len(s) <= max_len else s[: max_len - 1] + "…"


def reply_main_menu(user_id: int) -> ReplyKeyboardMarkup:
    """Основная клавиатура у поля ввода: Меню (+ АДМИН для админа)."""
    rows: list[list[KeyboardButton]] = [[KeyboardButton(text=BTN_MENU)]]
    if user_id == settings.admin_user_id:
        rows.append([KeyboardButton(text=BTN_ADMIN)])
    return ReplyKeyboardMarkup(keyboard=rows, resize_keyboard=True)


def reply_mode_submenu() -> ReplyKeyboardMarkup:
    """Подменю после нажатия «Меню»: режимы + избранное + свернуть."""
    return ReplyKeyboardMarkup(
        keyboard=[
            [
                KeyboardButton(text=MODE_LABELS["week"]),
                KeyboardButton(text=MODE_LABELS["exquisite"]),
            ],
            [
                KeyboardButton(text=MODE_LABELS["fine_dining"]),
                KeyboardButton(text=MODE_LABELS["evening"]),
            ],
            [KeyboardButton(text=BTN_FAVORITES)],
            [KeyboardButton(text=BTN_MENU)],
        ],
        resize_keyboard=True,
    )


def admin_exit_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="🚪 Выход из админки", callback_data="admin:off")],
        ]
    )


def confirm_keyboard(pending_id: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="✅ Подтвердить", callback_data=f"admok:{pending_id}")],
            [InlineKeyboardButton(text="🙅 Отмена", callback_data=f"admcn:{pending_id}")],
        ]
    )


def vision_options_keyboard(options: list[str]) -> InlineKeyboardMarkup:
    opts = options[:3]
    rows: list[list[InlineKeyboardButton]] = []
    for i, t in enumerate(opts):
        rows.append(
            [
                InlineKeyboardButton(
                    text=_inline_caption(i, t, max_len=58),
                    callback_data=f"vis:{i}",
                )
            ]
        )
    return InlineKeyboardMarkup(inline_keyboard=rows)


def dynamic_choices_keyboard(labels: list[str]) -> InlineKeyboardMarkup:
    labels = labels[:3]
    rows: list[list[InlineKeyboardButton]] = []
    for i, lab in enumerate(labels):
        rows.append(
            [
                InlineKeyboardButton(
                    text=_inline_caption(i, lab, max_len=58),
                    callback_data=f"dyn:{i}",
                )
            ]
        )
    return InlineKeyboardMarkup(inline_keyboard=rows)


def add_favorite_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="⭐ В избранное", callback_data="favadd")],
        ]
    )


def _fav_delete_label(title: str, max_len: int = 34) -> str:
    """Текст кнопки ≤ ~64 символов (лимит Telegram для подписи инлайн-кнопки)."""
    t = (title or "").strip() or "блюдо"
    if len(t) > max_len:
        t = t[: max_len - 1] + "…"
    return f"🗑 «{t}»"


def favorite_delete_keyboard(entry_id: str, *, context: str) -> InlineKeyboardMarkup:
    """context: list | card — для корректного обновления сообщения после удаления."""
    suf = "list" if context == "list" else "card"
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="🗑 Удалить из избранного",
                    callback_data=f"favdel:{entry_id}:{suf}",
                )
            ],
        ]
    )


def favorites_clear_confirm_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="✅ Да, удалить всё", callback_data="favclr_yes")],
            [InlineKeyboardButton(text="🙅 Отмена", callback_data="favclr_no")],
        ]
    )


def favorites_list_keyboard(entries: list[dict[str, str]]) -> InlineKeyboardMarkup:
    rows: list[list[InlineKeyboardButton]] = []
    for i, e in enumerate(entries):
        eid = str(e.get("id") or "")
        title = str(e.get("title") or "Без названия").strip() or "Без названия"
        if not eid:
            continue
        rows.append(
            [
                InlineKeyboardButton(
                    text=_inline_caption(i, title, max_len=58),
                    callback_data=f"favget:{eid}",
                )
            ]
        )
        rows.append(
            [
                InlineKeyboardButton(
                    text=_fav_delete_label(title),
                    callback_data=f"favdel:{eid}:list",
                )
            ]
        )
    if entries:
        rows.append(
            [InlineKeyboardButton(text="🧹 Удалить всё из избранного", callback_data="favclrask")]
        )
    return InlineKeyboardMarkup(inline_keyboard=rows)
