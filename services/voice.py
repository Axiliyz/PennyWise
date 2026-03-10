import io
import logging

from openai import AsyncOpenAI

from config import GROQ_API_KEY

logger = logging.getLogger(__name__)

_client = AsyncOpenAI(
    api_key=GROQ_API_KEY,
    base_url="https://api.groq.com/openai/v1",
) if GROQ_API_KEY else None


async def transcribe_voice(audio_bytes: bytes) -> str | None:
    if not _client:
        logger.error("GROQ_API_KEY не задан — транскрипция недоступна")
        return None

    try:
        audio_file = io.BytesIO(audio_bytes)
        audio_file.name = "voice.ogg"

        transcript = await _client.audio.transcriptions.create(
            model="whisper-large-v3-turbo",
            file=audio_file,
            language="ru",
        )
        return transcript.text
    except Exception as e:
        logger.error("Whisper transcription error: %s", e)
        return None
