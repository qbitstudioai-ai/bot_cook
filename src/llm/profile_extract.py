from __future__ import annotations

import json
import logging

from .client import client
from .prompts import PROFILE_EXTRACTOR_SYSTEM
from .settings_runtime import effective_chat_model

log = logging.getLogger(__name__)


async def extract_profile_from_message(user_text: str) -> dict | None:
    if len(user_text.strip()) < 8:
        return None
    low = user_text.lower()
    triggers = (
        "аллерг",
        "не ем",
        "не люблю",
        "нелюблю",
        "веган",
        "вегетариан",
        "кето",
        "безлактоз",
        "без глютен",
        "диет",
        "не переношу",
    )
    if not any(t in low for t in triggers):
        return None

    try:
        model = await effective_chat_model()
        resp = await client.chat.completions.create(
            model=model,
            messages=[
                {"role": "system", "content": PROFILE_EXTRACTOR_SYSTEM},
                {"role": "user", "content": user_text[:2000]},
            ],
            temperature=0,
            max_tokens=400,
        )
        raw = (resp.choices[0].message.content or "").strip()
        start = raw.find("{")
        end = raw.rfind("}") + 1
        if start < 0 or end <= start:
            return None
        data = json.loads(raw[start:end])
        if not isinstance(data, dict):
            return None
        return data
    except Exception:
        log.exception("profile extract failed")
        return None
