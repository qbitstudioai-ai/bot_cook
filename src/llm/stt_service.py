from __future__ import annotations

import io
import logging

from config import settings

from .client import client

log = logging.getLogger(__name__)


async def transcribe_voice_ogg(ogg_bytes: bytes) -> str:
    buf = io.BytesIO(ogg_bytes)
    buf.name = "voice.ogg"
    tr = await client.audio.transcriptions.create(
        model=settings.openai_stt_model,
        file=buf,
    )
    text = (getattr(tr, "text", None) or "").strip()
    return text
