from __future__ import annotations

import re

_PROFANITY = frozenset(
    {
        "бля",
        "бляд",
        "блять",
        "хуй",
        "хуя",
        "хуе",
        "хуи",
        "пизд",
        "еба",
        "ебл",
        "ёб",
        "сука",
        "сукин",
        "муда",
        "мудо",
    }
)


def is_full_recipe_reply(text: str) -> bool:
    return "🍽️" in text and "🧾" in text


_DISH_HINT = re.compile(
    r"\b(борщ|щи\b|солянк|окрошк|ух[ао]\b|рамен|лапш[ауе]\b|"
    r"паст[ауы]\b|карбонар|болоньез|ролл|суши|пицц|плов\b|каш[аи]\b|"
    r"стейк|котлет|тефтел|запекан|оливье|цезарь|гречк|рис\s+с\s|"
    r"пельмен|вареник|манты|хинкал|шашлык|греческ|цукини|тыкв)",
    re.IGNORECASE,
)


def needs_mandatory_clarification(user_text: str) -> bool:
    """
    True — запрос без явного блюда / вводных; первый ответ должен быть уточнением с BUTTONS:.
    Не срабатывает, если в тексте похоже названо конкретное блюдо.
    """
    t = (user_text or "").strip().lower()
    if len(t) < 10:
        return False
    if _DISH_HINT.search(t):
        return False

    vague_week = bool(re.search(r"\bнедел", t)) or "meal prep" in t or re.search(r"mealprep", t.replace(" ", ""))
    vague_what = bool(
        re.search(
            r"что[\s-]?нибудь|что[\s-]?то\b|"
            r"приготов(им|ить|лю|и|ь)\s+что|что\s+приготов|"
            r"предложи(\s+что|\s+блюд|\s+вариант|ть)?\b|"
            r"не\s+знаю\s+что|"
            r"на\s+ужин\b|на\s+обед\b|на\s+завтрак\b|"
            r"поесть\b|покушать\b",
            t,
        )
    )
    if not (vague_week or vague_what):
        return False

    # «на неделю» но уже с узким типом: «мясное на неделю» — можно не форсить (есть вводная)
    if vague_week and re.search(
        r"\b(мясн|рыбн|веган|вегетариан|курин|индейк|свинин|говядин|"
        r"суп\b|второе|гарнир|завтрак|ужин|обед)\b",
        t,
    ):
        return False

    return True


def is_clarification_reply(text: str, buttons: list[str]) -> bool:
    """Ответ без полного рецепта, но с вопросом или кнопками — считаем раундом уточнения."""
    if not text or is_full_recipe_reply(text):
        return False
    if buttons:
        return True
    return "?" in text and len(text) < 1400


def contains_profanity(text: str) -> bool:
    if not text:
        return False
    low = text.lower()
    for w in _PROFANITY:
        if w in low:
            return True
    if re.search(r"\b(?:f+u+c+k+|sh+i+t+)\b", low):
        return True
    return False


def split_telegram_message(text: str, limit: int = 4096) -> list[str]:
    if len(text) <= limit:
        return [text]
    parts: list[str] = []
    chunk: list[str] = []
    size = 0
    for line in text.split("\n"):
        line_len = len(line) + 1
        if size + line_len > limit and chunk:
            parts.append("\n".join(chunk))
            chunk = []
            size = 0
        if line_len > limit:
            for i in range(0, len(line), limit):
                parts.append(line[i : i + limit])
            continue
        chunk.append(line)
        size += line_len
    if chunk:
        parts.append("\n".join(chunk))
    return parts


def extract_dish_name_from_recipe(text: str) -> str | None:
    names = extract_dish_names(text)
    return names[0] if names else None


def favorite_title_from_recipe(recipe: str) -> str:
    """Краткое название для избранного (отдельно от полного текста рецепта)."""
    names = extract_dish_names(recipe)
    if len(names) >= 2:
        return (" + ".join(names))[:200]
    if len(names) == 1:
        return names[0][:200]
    for line in (recipe or "").split("\n"):
        s = line.strip()
        if s and len(s) > 2 and not s.startswith("#"):
            return s[:200]
    return "Рецепт"


def extract_dish_names(text: str) -> list[str]:
    out: list[str] = []
    for m in re.finditer(r"🍽️\s*([^\n]+)", text):
        line = m.group(1).strip()
        if line:
            out.append(line)
    return out


def user_wants_side_dish_image(text: str) -> bool:
    low = text.lower()
    keys = (
        "картинк",
        "фото",
        "сним",
        "изображен",
        "нарисуй",
        "покажи как выглядит",
        "для дополнен",
        "для гарнир",
        "для соус",
        "для салат",
        "второе фото",
        "ещё фото",
        "еще фото",
    )
    return any(k in low for k in keys)
