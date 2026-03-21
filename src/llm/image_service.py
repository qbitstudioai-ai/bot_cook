from __future__ import annotations

import base64
import logging

from .client import client
from .prompts import IMAGE_PROMPT_TEMPLATE
from .settings_runtime import effective_image_model

log = logging.getLogger(__name__)


async def generate_food_image_bytes(dish_name: str) -> bytes:
    prompt = IMAGE_PROMPT_TEMPLATE.format(dish_name=dish_name)
    primary = (await effective_image_model()) or "gpt-image-1"

    try:
        return await _generate_with_model(primary, prompt)
    except Exception as e:
        log.warning("Primary image model failed (%s): %s", primary, e)
        if primary != "dall-e-3":
            try:
                return await _generate_with_model("dall-e-3", prompt)
            except Exception as e2:
                log.exception("Fallback dall-e-3 failed: %s", e2)
                raise
        raise


async def _generate_with_model(model: str, prompt: str) -> bytes:
    kwargs: dict = {
        "model": model,
        "prompt": prompt,
        "n": 1,
    }
    if model.startswith("dall-e"):
        kwargs["size"] = "1024x1024"
        kwargs["quality"] = "standard"
        kwargs["response_format"] = "b64_json"
    else:
        kwargs["size"] = "1024x1024"

    try:
        resp = await client.images.generate(**kwargs)
    except TypeError:
        kwargs.pop("response_format", None)
        resp = await client.images.generate(**kwargs)

    item = resp.data[0]
    if getattr(item, "b64_json", None):
        return base64.b64decode(item.b64_json)
    if getattr(item, "url", None):
        import httpx

        async with httpx.AsyncClient(timeout=120.0) as h:
            r = await h.get(item.url)
            r.raise_for_status()
            return r.content
    raise RuntimeError("Пустой ответ генерации изображения")
