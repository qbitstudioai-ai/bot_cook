from __future__ import annotations

import base64
import json
import logging
from typing import Any

from config import settings

from .client import client
from .prompts import VISION_SYSTEM

log = logging.getLogger(__name__)


async def describe_dish_from_image(image_bytes: bytes, mime: str = "image/jpeg") -> dict[str, Any]:
    b64 = base64.standard_b64encode(image_bytes).decode("ascii")
    url = f"data:{mime};base64,{b64}"

    resp = await client.chat.completions.create(
        model=settings.openai_vision_model,
        messages=[
            {"role": "system", "content": VISION_SYSTEM},
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": "Что за блюдо на фото?"},
                    {"type": "image_url", "image_url": {"url": url}},
                ],
            },
        ],
        temperature=0.3,
        max_tokens=400,
    )
    raw = (resp.choices[0].message.content or "").strip()
    try:
        start = raw.find("{")
        end = raw.rfind("}") + 1
        if start >= 0 and end > start:
            return json.loads(raw[start:end])
    except json.JSONDecodeError:
        log.warning("Vision JSON parse fail: %s", raw[:200])
    return {"dish": "неизвестное блюдо", "confidence": 0.2, "alternatives": []}
