import os

from dotenv import load_dotenv

load_dotenv()

BOT_TOKEN = os.getenv("BOT_TOKEN")
OPENROUTER_API_KEY = os.getenv("OPENROUTER_API_KEY")
GROQ_API_KEY = os.getenv("GROQ_API_KEY")
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY")
HF_TOKEN = os.getenv("HF_TOKEN")
DATABASE_URL = os.getenv("DATABASE_URL", "sqlite+aiosqlite:////app/data/data.db")
REDIS_URL = os.getenv("REDIS_URL", "redis://localhost:6379")
SENTRY_DSN = os.getenv("SENTRY_DSN", "")
ADMIN_ID = int(os.getenv("ADMIN_ID", "0"))

OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1/chat/completions"
AI_MODEL = "qwen/qwen3-vl-235b-a22b-instruct"

# Groq — fast inference for text parsing & voice transcription
GROQ_BASE_URL = "https://api.groq.com/openai/v1/chat/completions"
GROQ_WHISPER_URL = "https://api.groq.com/openai/v1/audio/transcriptions"
GROQ_MODEL = "llama-3.1-8b-instant"
GROQ_WHISPER_MODEL = "whisper-large-v3-turbo"

CATEGORIES = [
    "Еда",
    "Транспорт",
    "Жилье",
    "Развлечения",
    "Шоппинг",
    "Здоровье",
    "Услуги",
    "Зарплата",
    "Перевод мне",
    "Перевод от меня",
    "Прочее",
]

CURRENCY_SYMBOLS = {
    "RUB": "₽",
    "USD": "$",
    "EUR": "€",
    "GBP": "£",
    "CNY": "¥",
    "TRY": "₺",
    "UAH": "₴",
    "KZT": "₸",
    "BYN": "Br",
    "GEL": "₾",
    "AED": "د.إ",
    "UZS": "сўм",
}
