from __future__ import annotations

import asyncio
import logging
import random
from io import BytesIO

from aiogram import Bot, F, Router
from aiogram.exceptions import TelegramBadRequest
from aiogram.filters import Command, CommandStart
from aiogram.types import BufferedInputFile, CallbackQuery, Message

from config import settings

from src.llm.admin_router import execute_pending, run_admin_turn
from src.llm.image_service import generate_food_image_bytes
from src.llm.profile_extract import extract_profile_from_message
from src.llm.prompts import WAITING_PHRASES
from src.llm.recipe_service import chat_reply, recipe_for_dish_guess
from src.llm.stt_service import transcribe_voice_ogg
from src.llm.vision_service import describe_dish_from_image
from src.storage import favorites_store, history_store, profile_store, stats_store, users_store
from src.telegram import keyboards
from src.telegram.middlewares import effective_image_limit, effective_msg_limit
from src.utils.rate_limit import SlidingWindowLimiter
from src.utils.text import (
    contains_profanity,
    extract_dish_names,
    favorite_title_from_recipe,
    is_clarification_reply,
    is_full_recipe_reply,
    split_telegram_message,
    user_wants_side_dish_image,
)

log = logging.getLogger(__name__)

router = Router(name="main")

_msg_limiter = SlidingWindowLimiter(max_events=settings.max_msg_per_minute, window_seconds=60.0)
_img_limiter = SlidingWindowLimiter(max_events=settings.max_image_per_hour, window_seconds=3600.0)

_vision_options: dict[int, list[str]] = {}
_dyn_choices: dict[int, list[str]] = {}
_pending_favorite: dict[int, tuple[str, str]] = {}
_last_user_text: dict[int, str] = {}
# True = у пользователя открыто reply-подменю режимов (второе «Меню» сворачивает)
_menu_submenu_open: dict[int, bool] = {}


async def _apply_profile_extract(user_id: int, text: str) -> None:
    try:
        data = await extract_profile_from_message(text)
        if not data:
            return
        await profile_store.merge_profile_lists(
            user_id,
            allergies=list(data.get("allergies") or []),
            dislikes=list(data.get("dislikes") or []),
            diet=list(data.get("diet") or []),
            preferences=list(data.get("preferences") or []),
            notes_append=(data.get("notes") or "").strip() or None,
        )
    except Exception:
        log.exception("profile extract merge")


async def _delete_waiting(bot: Bot, chat_id: int, message_id: int | None) -> None:
    if message_id is None:
        return
    try:
        await bot.delete_message(chat_id, message_id)
    except Exception:
        pass


async def _send_waiting(bot: Bot, chat_id: int) -> int | None:
    phrase = random.choice(WAITING_PHRASES)
    try:
        m = await bot.send_message(chat_id, phrase)
        return m.message_id
    except Exception:
        return None


async def _sync_clarification_counter(uid: int, reply: str, buttons: list[str]) -> None:
    if is_full_recipe_reply(reply):
        await history_store.reset_clarification_rounds(uid)
    elif is_clarification_reply(reply, buttons):
        await history_store.increment_clarification_rounds(uid)


def _tg_display_names(message: Message) -> tuple[str | None, str | None]:
    u = message.from_user
    if not u:
        return None, None
    return u.first_name, u.username


async def allow_user_message(user_id: int) -> bool:
    ml = await effective_msg_limit()
    return await _msg_limiter.check(user_id, max_events=ml)


async def allow_user_image(user_id: int) -> bool:
    il = await effective_image_limit()
    return await _img_limiter.check(user_id, max_events=il)


@router.message(CommandStart())
async def cmd_start(message: Message, bot: Bot) -> None:
    uid = message.from_user.id
    await users_store.ensure_user(
        uid,
        username=message.from_user.username,
        first_name=message.from_user.first_name,
    )
    await users_store.set_subscribed(uid, True)
    _menu_submenu_open.pop(uid, None)
    await history_store.reset_clarification_rounds(uid)
    await message.answer(
        "Привет, это я, Анастасия! Жми «🍽️ Меню» под полем ввода — там режимы и избранное. Или просто напиши, что хочешь поесть.",
        reply_markup=keyboards.reply_main_menu(uid),
    )


@router.message(Command("stop"))
async def cmd_stop(message: Message) -> None:
    uid = message.from_user.id
    await users_store.set_subscribed(uid, False)
    _menu_submenu_open.pop(uid, None)
    await message.answer(
        "Окей, утренние факты отключила. Если передумаешь — жми /start",
        reply_markup=keyboards.reply_main_menu(uid),
    )


@router.callback_query(F.data == "admin:off")
async def cb_admin_off(query: CallbackQuery) -> None:
    uid = query.from_user.id
    if uid != settings.admin_user_id:
        await query.answer()
        return
    await users_store.set_admin_mode(uid, False)
    log.info("Admin mode OFF uid=%s", uid)
    await query.answer()
    if query.message:
        _menu_submenu_open.pop(uid, None)
        await query.message.answer(
            "Вышла из админки. Приятного аппетита!",
            reply_markup=keyboards.reply_main_menu(uid),
        )


@router.callback_query(F.data.startswith("admok:"))
async def cb_admin_ok(query: CallbackQuery, bot: Bot) -> None:
    uid = query.from_user.id
    if uid != settings.admin_user_id:
        await query.answer()
        return
    parts = query.data.split(":", 1)
    pid = parts[1].strip() if len(parts) > 1 else ""
    if not pid:
        await query.answer("Пустой id", show_alert=True)
        return
    log.info("Admin confirm OK pending=%s", pid)
    res = await execute_pending(pid, bot=bot)
    await query.answer()
    if query.message:
        await query.message.answer(res[:4096])


@router.callback_query(F.data.startswith("admcn:"))
async def cb_admin_cancel(query: CallbackQuery) -> None:
    uid = query.from_user.id
    if uid != settings.admin_user_id:
        await query.answer()
        return
    from src.llm.admin_router import pop_pending

    parts = query.data.split(":", 1)
    pid = parts[1].strip() if len(parts) > 1 else ""
    if pid:
        pop_pending(pid)
    await query.answer("Отменила.")
    if query.message:
        await query.message.answer("Ок, отменила.")


@router.callback_query(F.data.startswith("vis:"))
async def cb_vision_pick(query: CallbackQuery, bot: Bot) -> None:
    if not query.message:
        await query.answer("Нет сообщения", show_alert=True)
        return
    uid = query.from_user.id
    try:
        idx = int(query.data.split(":", 1)[1])
    except (IndexError, ValueError):
        await query.answer("Битая кнопка", show_alert=True)
        return
    opts = _vision_options.get(uid) or []
    if idx < 0 or idx >= len(opts):
        await query.answer("Устарело, пришли фото снова", show_alert=True)
        return
    dish = opts[idx]
    await query.answer()
    _menu_submenu_open.pop(uid, None)
    wid = await _send_waiting(bot, query.message.chat.id)
    try:
        await history_store.append_user_msg(uid, f"[выбор по фото: {dish}]")
        fn, un = _tg_display_names(query.message)
        text, buttons = await recipe_for_dish_guess(uid, dish, user_first_name=fn, user_username=un)
        await history_store.append_bot_msg(uid, text)
        await _sync_clarification_counter(uid, text, buttons)
        rm = keyboards.reply_main_menu(uid)
        first = True
        for part in split_telegram_message(text):
            kw: dict = {"reply_markup": rm} if first else {}
            first = False
            await query.message.answer(part, **kw)
        await _deliver_recipe_followups(
            bot,
            query.message,
            uid,
            text,
            (buttons or [])[:3],
            _last_user_text.get(uid, ""),
        )
    except Exception:
        log.exception("vision recipe")
        await stats_store.inc_errors()
        await query.message.answer("Упс, что-то пошло не так. Попробуй ещё раз чуть позже.")
    finally:
        await _delete_waiting(bot, query.message.chat.id, wid)


@router.callback_query(F.data.startswith("dyn:"))
async def cb_dynamic(query: CallbackQuery, bot: Bot) -> None:
    if not query.message:
        await query.answer("Нет сообщения", show_alert=True)
        return
    uid = query.from_user.id
    try:
        idx = int(query.data.split(":", 1)[1])
    except (IndexError, ValueError):
        await query.answer("Битая кнопка", show_alert=True)
        return
    opts = _dyn_choices.get(uid) or []
    if idx < 0 or idx >= len(opts):
        await query.answer("Эти кнопки уже не актуальны", show_alert=True)
        return
    choice = opts[idx]
    await query.answer()
    message = query.message
    await process_user_text(bot, message, choice, uid)


@router.callback_query(F.data == "favadd")
async def cb_fav_add(query: CallbackQuery) -> None:
    uid = query.from_user.id
    pending = _pending_favorite.pop(uid, None)
    if not pending:
        await query.answer(
            "Сначала получи от меня полный рецепт, потом жми «В избранное».",
            show_alert=True,
        )
        return
    title, recipe = pending
    if await favorites_store.has_duplicate_recipe(uid, recipe):
        await query.answer("Уже сохраняла этот рецепт.")
        return
    try:
        await favorites_store.add_entry(uid, title, recipe)
    except ValueError:
        await query.answer("Не получилось сохранить.", show_alert=True)
        return
    await query.answer("В избранном ⭐")


@router.callback_query(F.data.startswith("favget:"))
async def cb_fav_get(query: CallbackQuery) -> None:
    if not query.message:
        await query.answer()
        return
    uid = query.from_user.id
    parts = query.data.split(":", 1)
    eid = parts[1].strip() if len(parts) > 1 else ""
    entry = await favorites_store.find_by_id(uid, eid)
    if not entry:
        await query.answer("Такого пункта уже нет.", show_alert=True)
        return
    await query.answer()
    text = entry.get("recipe") or ""
    rm = keyboards.reply_main_menu(uid)
    first = True
    for part in split_telegram_message(text):
        kw: dict = {"reply_markup": rm} if first else {}
        first = False
        await query.message.answer(part, **kw)
    await query.message.answer(
        "Убрать этот рецепт из избранного?",
        reply_markup=keyboards.favorite_delete_keyboard(eid, context="card"),
    )


def _parse_favdel(data: str) -> tuple[str, str] | None:
    if not data.startswith("favdel:"):
        return None
    body = data[7:].strip()
    if not body:
        return None
    if ":" in body:
        eid, _, ctx = body.rpartition(":")
        if not eid or ctx not in ("list", "card"):
            return None
        return eid, ctx
    return body, "list"


@router.callback_query(F.data.startswith("favdel:"))
async def cb_fav_del(query: CallbackQuery) -> None:
    if not query.message:
        await query.answer()
        return
    uid = query.from_user.id
    parsed = _parse_favdel(query.data)
    if not parsed:
        await query.answer("Битая кнопка", show_alert=True)
        return
    eid, ctx = parsed
    ok = await favorites_store.remove_entry(uid, eid)
    if not ok:
        await query.answer("Уже удалено или не найдено.", show_alert=True)
        return
    await query.answer("Удалила из избранного")
    try:
        if ctx == "list":
            items = await favorites_store.list_entries(uid)
            if items:
                await query.message.edit_reply_markup(
                    reply_markup=keyboards.favorites_list_keyboard(items),
                )
            else:
                await query.message.edit_text(
                    "Избранное пустое. Добавь рецепт кнопкой «⭐ В избранное» после ответа с рецептом.",
                    reply_markup=None,
                )
        else:
            await query.message.edit_text("Убрала из избранного ✅", reply_markup=None)
    except TelegramBadRequest:
        if ctx == "card":
            try:
                await query.message.edit_reply_markup(reply_markup=None)
            except TelegramBadRequest:
                pass


@router.callback_query(F.data == "favclrask")
async def cb_fav_clear_ask(query: CallbackQuery) -> None:
    if not query.message:
        await query.answer()
        return
    uid = query.from_user.id
    items = await favorites_store.list_entries(uid)
    if not items:
        await query.answer("Уже пусто", show_alert=True)
        return
    await query.answer()
    try:
        await query.message.edit_text(
            f"Удалить все рецепты из избранного? ({len(items)} шт.)",
            reply_markup=keyboards.favorites_clear_confirm_keyboard(),
        )
    except TelegramBadRequest:
        await query.message.answer(
            f"Удалить все рецепты из избранного? ({len(items)} шт.)",
            reply_markup=keyboards.favorites_clear_confirm_keyboard(),
        )


@router.callback_query(F.data == "favclr_no")
async def cb_fav_clear_no(query: CallbackQuery) -> None:
    if not query.message:
        await query.answer()
        return
    uid = query.from_user.id
    await query.answer("Отменила")
    items = await favorites_store.list_entries(uid)
    try:
        if items:
            await query.message.edit_text(
                "Твои сохранённые блюда (жми строку — пришлю рецепт):",
                reply_markup=keyboards.favorites_list_keyboard(items),
            )
        else:
            await query.message.edit_text(
                "Избранное пустое. Добавь рецепт кнопкой «⭐ В избранное» после ответа с рецептом.",
                reply_markup=None,
            )
    except TelegramBadRequest:
        pass


@router.callback_query(F.data == "favclr_yes")
async def cb_fav_clear_yes(query: CallbackQuery) -> None:
    if not query.message:
        await query.answer()
        return
    uid = query.from_user.id
    n = await favorites_store.clear_all(uid)
    await query.answer("Очистила избранное" if n else "Уже было пусто")
    try:
        await query.message.edit_text(
            "Избранное пустое. Добавь рецепт кнопкой «⭐ В избранное» после ответа с рецептом.",
            reply_markup=None,
        )
    except TelegramBadRequest:
        pass


async def _deliver_recipe_followups(
    bot: Bot,
    message: Message,
    uid: int,
    reply: str,
    dyn_labels: list[str],
    original_user_text: str,
) -> None:
    await _send_recipe_images_if_needed(bot, message.chat.id, uid, reply, original_user_text)
    merged = (dyn_labels or [])[:3]
    if merged:
        _dyn_choices[uid] = merged
        await message.answer(
            "Можешь ткнуть вариант:",
            reply_markup=keyboards.dynamic_choices_keyboard(merged),
        )
    if is_full_recipe_reply(reply):
        _pending_favorite[uid] = (favorite_title_from_recipe(reply), reply)
        await message.answer(
            "Добавить в избранное?",
            reply_markup=keyboards.add_favorite_keyboard(),
        )


async def _send_recipe_images_if_needed(
    bot: Bot,
    chat_id: int,
    user_id: int,
    recipe_text: str,
    original_user_text: str,
) -> None:
    if not is_full_recipe_reply(recipe_text):
        return
    if not await allow_user_image(user_id):
        await bot.send_message(
            chat_id,
            "Притормози, я не робот на стероидах — картинки я рисую с душой, но не каждую секунду. Загляни чуть позже, ок?",
        )
        return
    hist = await history_store.get_history(user_id)
    mode = hist.get("mode") or "menu"
    names = extract_dish_names(recipe_text)
    if not names:
        return
    main_name = names[0]
    try:
        img_bytes = await generate_food_image_bytes(main_name)
        await stats_store.inc_images()
        await bot.send_photo(
            chat_id,
            photo=BufferedInputFile(img_bytes, filename="dish.jpg"),
        )
    except Exception:
        log.exception("image main")
        await stats_store.inc_errors()
        await bot.send_message(chat_id, "Текст есть, а вот с фото чуть не сложилось — но блюдо всё равно вкусное!")

    if mode == "week" and len(names) > 1 and user_wants_side_dish_image(original_user_text):
        if not await allow_user_image(user_id):
            return
        side = names[1]
        try:
            img2 = await generate_food_image_bytes(side)
            await stats_store.inc_images()
            await bot.send_photo(
                chat_id,
                photo=BufferedInputFile(img2, filename="side.jpg"),
            )
        except Exception:
            log.exception("image side")
            await stats_store.inc_errors()


async def process_user_text(
    bot: Bot,
    message: Message,
    user_text: str,
    uid: int | None = None,
    *,
    skip_message_limit: bool = False,
) -> None:
    uid = uid or message.from_user.id
    _last_user_text[uid] = user_text
    await users_store.ensure_user(
        uid,
        username=message.from_user.username,
        first_name=message.from_user.first_name,
    )
    asyncio.create_task(_apply_profile_extract(uid, user_text))

    if await users_store.get_admin_mode(uid) and uid == settings.admin_user_id:
        wid = await _send_waiting(bot, message.chat.id)
        try:
            res = await run_admin_turn(user_text, bot=bot)
            if res.pending_id:
                await message.answer(
                    res.text,
                    reply_markup=keyboards.confirm_keyboard(res.pending_id),
                )
            else:
                await message.answer(res.text[:4096])
        except Exception:
            log.exception("admin turn")
            await stats_store.inc_errors()
            await message.answer("Админка чуть подвисла, глянь логи.")
        finally:
            await _delete_waiting(bot, message.chat.id, wid)
        return

    _menu_submenu_open.pop(uid, None)

    if not skip_message_limit and not await allow_user_message(uid):
        await message.answer(
            "Эй, ты сейчас как блендер на максималках! Дай мне минутку передохнуть и напиши чуть позже, ладно?",
            reply_markup=keyboards.reply_main_menu(uid),
        )
        return

    await history_store.append_user_msg(uid, user_text)

    extra = None
    if contains_profanity(user_text):
        extra = "Пользователь использовал ненормативную лексику: слегка подколни, скажи что так некрасиво, но продолжай помогать с едой."

    wid = await _send_waiting(bot, message.chat.id)
    try:
        fn, un = _tg_display_names(message)
        reply, buttons = await chat_reply(
            uid,
            user_text,
            extra_system=extra,
            user_first_name=fn,
            user_username=un,
        )
        await history_store.append_bot_msg(uid, reply)
        await _sync_clarification_counter(uid, reply, buttons)
        rm = keyboards.reply_main_menu(uid)
        first = True
        for part in split_telegram_message(reply):
            kw: dict = {"reply_markup": rm} if first else {}
            first = False
            await message.answer(part, **kw)
        await _deliver_recipe_followups(bot, message, uid, reply, (buttons or [])[:3], user_text)
    except Exception:
        log.exception("chat_reply")
        await stats_store.inc_errors()
        await message.answer(
            "Ой, у меня тут на кухне что-то коротнуло. Попробуй ещё раз через минуту.",
            reply_markup=keyboards.reply_main_menu(uid),
        )
    finally:
        await _delete_waiting(bot, message.chat.id, wid)


@router.message(F.text)
async def on_text(message: Message, bot: Bot) -> None:
    if not message.text:
        return
    t = message.text.strip()
    uid = message.from_user.id

    if t == keyboards.BTN_MENU or t == "Меню":
        if _menu_submenu_open.get(uid):
            _menu_submenu_open[uid] = False
            await message.answer(
                "Ок, спрятала подменю. Пиши, что хочешь поесть, или снова жми «Меню», если режим сменить.",
                reply_markup=keyboards.reply_main_menu(uid),
            )
        else:
            _menu_submenu_open[uid] = True
            await message.answer(
                "Выбери режим — я подстроюсь под настроение.",
                reply_markup=keyboards.reply_mode_submenu(),
            )
        return

    if t == keyboards.BTN_FAVORITES or t.strip() == "Избранное":
        _menu_submenu_open[uid] = False
        items = await favorites_store.list_entries(uid)
        if not items:
            await message.answer(
                "Пока пусто. Когда пришлю рецепт — внизу будет «⭐ В избранное».",
                reply_markup=keyboards.reply_main_menu(uid),
            )
            return
        await message.answer(
            "Твои сохранённые блюда (жми строку — пришлю рецепт):",
            reply_markup=keyboards.favorites_list_keyboard(items),
        )
        return

    mode_code = keyboards.REPLY_MODE_BY_LABEL.get(t)
    if mode_code:
        _menu_submenu_open[uid] = False
        await history_store.set_mode(uid, mode_code)
        label = keyboards.MODE_LABELS.get(mode_code, t)
        await message.answer(
            f"Переключила на «{label}». Ну что готовим?",
            reply_markup=keyboards.reply_main_menu(uid),
        )
        return

    if t == keyboards.BTN_ADMIN and uid == settings.admin_user_id:
        await users_store.set_admin_mode(uid, True)
        log.info("Admin mode ON uid=%s (reply keyboard)", uid)
        await message.answer(
            "Админка включена. Спрашивай что угодно про статистику, юзеров, логи — но опасные штуки подтверждай кнопкой.",
            reply_markup=keyboards.admin_exit_keyboard(),
        )
        return

    await process_user_text(bot, message, t)


@router.message(F.photo)
async def on_photo(message: Message, bot: Bot) -> None:
    uid = message.from_user.id
    await users_store.ensure_user(uid)
    if not await allow_user_message(uid):
        await message.answer(
            "Слишком быстро шлёшь — я же не конвейер! Подожди чуток и снова кинь фото.",
            reply_markup=keyboards.reply_main_menu(uid),
        )
        return
    await stats_store.inc_photo()
    photo = message.photo[-1]
    _menu_submenu_open.pop(uid, None)
    wid = await _send_waiting(bot, message.chat.id)
    try:
        file = await bot.get_file(photo.file_id)
        buf = BytesIO()
        await bot.download_file(file.file_path, buf)
        raw = buf.getvalue()
        info = await describe_dish_from_image(raw)
        dish = str(info.get("dish") or "блюдо")
        conf = float(info.get("confidence") or 0)
        alts = [str(x) for x in (info.get("alternatives") or []) if x]
        opts = [dish] + [a for a in alts if a and a.lower() != dish.lower()]
        opts = list(dict.fromkeys(opts))[:3]
        if conf < 0.55 and len(opts) > 1:
            _vision_options[uid] = opts
            await message.answer(
                "Хм, на фото не до конца уверена… Что ближе?",
                reply_markup=keyboards.vision_options_keyboard(opts),
            )
            return
        await history_store.append_user_msg(uid, "[фото блюда]")
        pfn, pun = _tg_display_names(message)
        text, buttons = await recipe_for_dish_guess(uid, dish, user_first_name=pfn, user_username=pun)
        await history_store.append_bot_msg(uid, text)
        await _sync_clarification_counter(uid, text, buttons)
        rm = keyboards.reply_main_menu(uid)
        first = True
        for part in split_telegram_message(text):
            kw: dict = {"reply_markup": rm} if first else {}
            first = False
            await message.answer(part, **kw)
        await _deliver_recipe_followups(
            bot,
            message,
            uid,
            text,
            (buttons or [])[:3],
            _last_user_text.get(uid, "[фото]"),
        )
    except Exception:
        log.exception("photo flow")
        await stats_store.inc_errors()
        await message.answer(
            "Фото не разобрала — давай ещё раз или опиши словами, что там за вкусняшка.",
            reply_markup=keyboards.reply_main_menu(uid),
        )
    finally:
        await _delete_waiting(bot, message.chat.id, wid)


@router.message(F.voice)
async def on_voice(message: Message, bot: Bot) -> None:
    uid = message.from_user.id
    await users_store.ensure_user(uid)
    if not await allow_user_message(uid):
        await message.answer(
            "Ты сейчас как подкаст без пауз! Подожди немного и запиши ещё разок.",
            reply_markup=keyboards.reply_main_menu(uid),
        )
        return
    await stats_store.inc_voice()
    _menu_submenu_open.pop(uid, None)
    try:
        f = await bot.get_file(message.voice.file_id)
        buf = BytesIO()
        await bot.download_file(f.file_path, buf)
        text = await transcribe_voice_ogg(buf.getvalue())
        if not text.strip():
            await message.answer(
                "Не расслышала ни слова — может, чуть громче или покороче?",
                reply_markup=keyboards.reply_main_menu(uid),
            )
            return
        await message.answer(
            f"Я услышала: «{text[:500]}»",
            reply_markup=keyboards.reply_main_menu(uid),
        )
        await process_user_text(bot, message, text.strip(), uid=uid, skip_message_limit=True)
    except Exception:
        log.exception("voice")
        await stats_store.inc_errors()
        await message.answer(
            "С голосом техника накосячила. Напиши текстом, ладно?",
            reply_markup=keyboards.reply_main_menu(uid),
        )
