import os
from dotenv import load_dotenv

load_dotenv()

BOT_TOKEN = os.getenv("BOT_TOKEN")
OPENROUTER_API_KEY = os.getenv("OPENROUTER_API_KEY")
GROQ_API_KEY = os.getenv("GROQ_API_KEY")
DATABASE_URL = os.getenv("DATABASE_URL", "sqlite+aiosqlite:///data.db")
REDIS_URL = os.getenv("REDIS_URL", "redis://localhost:6379")
SENTRY_DSN = os.getenv("SENTRY_DSN", "")

OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1/chat/completions"
AI_MODEL = "qwen/qwen3-vl-235b-a22b-instruct"

CATEGORIES = [
    "Еда", "Транспорт", "Жилье", "Развлечения",
    "Шоппинг", "Здоровье", "Услуги", "Зарплата",
    "Перевод мне", "Перевод от меня", "Прочее",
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
