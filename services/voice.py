import asyncio
import io
import logging
import os
import tempfile

import httpx

from config import HF_TOKEN

logger = logging.getLogger(__name__)

_local_model = None


async def _transcribe_hf(audio_bytes: bytes) -> str | None:
    url = "https://api-inference.huggingface.co/models/openai/whisper-large-v3"
    headers = {"Authorization": f"Bearer {HF_TOKEN}"}
    try:
        async with httpx.AsyncClient(timeout=30) as client:
            resp = await client.post(url, headers=headers, content=audio_bytes)
            if resp.status_code == 200:
                return resp.json().get("text") or None
            logger.warning("HF API returned %s: %s", resp.status_code, resp.text[:200])
            return None
    except Exception as e:
        logger.error("HF transcription error: %s", e)
        return None


def _load_local_model():
    global _local_model
    if _local_model is None:
        from faster_whisper import WhisperModel
        logger.info("Загружаю локальный Whisper small...")
        _local_model = WhisperModel("small", device="cpu", compute_type="int8",
                                    download_root="/app/data/whisper")
        logger.info("Локальная модель загружена")
    return _local_model


def _transcribe_local(audio_bytes: bytes) -> str | None:
    try:
        model = _load_local_model()
        with tempfile.NamedTemporaryFile(suffix=".ogg", delete=False) as f:
            f.write(audio_bytes)
            tmp_path = f.name
        try:
            segments, _ = model.transcribe(tmp_path, language="ru")
            text = " ".join(s.text for s in segments).strip()
            return text or None
        finally:
            os.unlink(tmp_path)
    except Exception as e:
        logger.error("Local Whisper error: %s", e)
        return None


async def transcribe_voice(audio_bytes: bytes) -> str | None:
    if HF_TOKEN:
        text = await _transcribe_hf(audio_bytes)
        if text:
            return text
        logger.warning("HF API не сработал, пробую локальную модель...")

    loop = asyncio.get_event_loop()
    return await loop.run_in_executor(None, _transcribe_local, audio_bytes)
