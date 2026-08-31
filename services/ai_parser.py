import base64
import json
import logging

import httpx

from config import (
    OPENROUTER_API_KEY, OPENROUTER_BASE_URL, AI_MODEL,
    GROQ_API_KEY, GROQ_BASE_URL, GROQ_MODEL,
)

logger = logging.getLogger(__name__)

# Reusable HTTP clients — avoid connection setup overhead per request
_groq_client: httpx.AsyncClient | None = None
_openrouter_client: httpx.AsyncClient | None = None


def _get_groq_client() -> httpx.AsyncClient:
    global _groq_client
    if _groq_client is None or _groq_client.is_closed:
        _groq_client = httpx.AsyncClient(
            headers={"Authorization": f"Bearer {GROQ_API_KEY}", "Content-Type": "application/json"},
            timeout=10,
        )
    return _groq_client


def _get_openrouter_client() -> httpx.AsyncClient:
    global _openrouter_client
    if _openrouter_client is None or _openrouter_client.is_closed:
        _openrouter_client = httpx.AsyncClient(
            headers={"Authorization": f"Bearer {OPENROUTER_API_KEY}", "Content-Type": "application/json"},
            timeout=30,
        )
    return _openrouter_client


DEFAULT_CATEGORIES = [
    "Еда", "Транспорт", "Жилье", "Развлечения",
    "Шоппинг", "Здоровье", "Услуги", "Зарплата",
    "Перевод мне", "Перевод от меня", "Прочее",
]


def _build_prompt(user_categories: list[dict] | None) -> str:
    if user_categories:
        income_cats = [c["name"] for c in user_categories if c["type"] == "income"]
        expense_cats = [c["name"] for c in user_categories if c["type"] == "expense"]
        all_cats_str = ", ".join(c["name"] for c in user_categories)
        income_line = f"Категории доходов: [{', '.join(income_cats)}]." if income_cats else ""
        expense_line = f"Категории расходов: [{', '.join(expense_cats)}]." if expense_cats else ""
        cat_section = (
            f"Доступные категории пользователя: [{all_cats_str}].\n"
            f"{income_line}\n{expense_line}"
        )
    else:
        # Fallback when no DB categories available
        cat_section = (
            "Категории: [Еда, Транспорт, Жилье, Развлечения, Шоппинг, Здоровье, Услуги, Зарплата, Перевод мне, Перевод от меня, Прочее].\n"
            "Категории доходов: [Зарплата, Перевод мне].\n"
            "Категории расходов: [Еда, Транспорт, Жилье, Развлечения, Шоппинг, Здоровье, Услуги, Перевод от меня, Прочее]."
        )

    return (
        f"Извлеки транзакции из текста. Верни ТОЛЬКО JSON-массив, без обёртки.\n"
        f"{cat_section}\n"
        f"Категория строго из списка. Если не подходит — \"Прочее\".\n"
        f"income: зарплата, премия, кэшбэк, возврат, получил, перевод мне.\n"
        f"expense: всё остальное. Перевод кому-то → expense, category=\"Перевод от меня\".\n"
        f"Входящий перевод → income, category=\"Перевод мне\".\n"
        f"По умолчанию type=expense.\n"
        f"Если в тексте несколько транзакций — верни все.\n"
        f'[{{"amount": число, "category": "строка", "description": "кратко", "type": "expense"|"income"}}]'
    )


async def _call_llm(url: str, api_key: str, model: str, messages: list, timeout: int = 15) -> str | None:
    """Unified LLM call — returns content string or None."""
    payload = {"model": model, "messages": messages, "temperature": 0.1}
    try:
        # Use persistent clients for known providers, fallback to one-shot
        if api_key == GROQ_API_KEY and GROQ_API_KEY:
            client = _get_groq_client()
            resp = await client.post(url, json=payload, timeout=timeout)
        elif api_key == OPENROUTER_API_KEY:
            client = _get_openrouter_client()
            resp = await client.post(url, json=payload, timeout=timeout)
        else:
            headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
            async with httpx.AsyncClient(timeout=timeout) as c:
                resp = await c.post(url, json=payload, headers=headers)
        resp.raise_for_status()
        content = resp.json()["choices"][0]["message"]["content"].strip()
        # Strip markdown wrapper if LLM added one
        if content.startswith("```"):
            content = content.split("\n", 1)[1]
            content = content.rsplit("```", 1)[0].strip()
        return content
    except Exception as e:
        logger.error("LLM call error (%s): %s", model, e)
        return None


async def parse_transaction(text: str, user_categories: list[dict] | None = None) -> list[dict] | None:
    """Parse one or more transactions from text. Returns a list of validated dicts."""
    text = text[:500]
    messages = [
        {"role": "system", "content": _build_prompt(user_categories)},
        {"role": "user", "content": text},
    ]

    # 1. Try Groq first — fast (< 1 sec)
    content = None
    if GROQ_API_KEY:
        content = await _call_llm(GROQ_BASE_URL, GROQ_API_KEY, GROQ_MODEL, messages, timeout=10)

    # 2. Fallback to OpenRouter
    if not content:
        content = await _call_llm(OPENROUTER_BASE_URL, OPENROUTER_API_KEY, AI_MODEL, messages, timeout=30)

    if not content:
        return None

    try:
        result = json.loads(content)
    except json.JSONDecodeError as e:
        logger.error("JSON parse error: %s — content: %s", e, content[:200])
        return None

    # Normalize: single dict → list
    if isinstance(result, dict):
        result = [result]
    if not isinstance(result, list):
        return None

    validated = []
    for item in result:
        v = _validate_parsed(item, user_categories, fallback_desc=text if len(result) == 1 else "")
        if v:
            validated.append(v)

    return validated or None


def _build_receipt_prompt(user_categories: list[dict] | None) -> str:
    base = _build_prompt(user_categories)
    return (
        f"{base}\n\n"
        "Дополнительно: тебе отправлено ФОТО ЧЕКА. "
        "Найди ИТОГОВУЮ сумму чека (поле «ИТОГО» или сумма внизу). "
        "Определи категорию по содержимому чека и составь краткое описание покупки (магазин + основные позиции). "
        "Тип по умолчанию — expense."
    )


def _validate_parsed(result: dict, user_categories: list[dict] | None, fallback_desc: str = "") -> dict | None:
    if not isinstance(result.get("amount"), (int, float)) or result["amount"] <= 0:
        return None
    if user_categories:
        valid_categories = {c["name"] for c in user_categories}
    else:
        valid_categories = set(DEFAULT_CATEGORIES)
    valid_categories.add("Прочее")
    if result.get("category") not in valid_categories:
        result["category"] = "Прочее"
    if result.get("type") not in ("income", "expense"):
        result["type"] = "expense"
    if not result.get("description"):
        result["description"] = fallback_desc[:128] if fallback_desc else "Чек"
    return result


def _build_pdf_prompt(user_categories: list[dict] | None) -> str:
    if user_categories:
        income_cats = [c["name"] for c in user_categories if c["type"] == "income"]
        expense_cats = [c["name"] for c in user_categories if c["type"] == "expense"]
        all_cats_str = ", ".join(c["name"] for c in user_categories)
        income_line = f"Категории доходов: [{', '.join(income_cats)}]." if income_cats else ""
        expense_line = f"Категории расходов: [{', '.join(expense_cats)}]." if expense_cats else ""
        cat_section = (
            f"Доступные категории пользователя: [{all_cats_str}].\n"
            f"{income_line}\n{expense_line}"
        )
    else:
        cat_section = (
            "Категории: [Еда, Транспорт, Жилье, Развлечения, Шоппинг, Здоровье, Услуги, Зарплата, Перевод мне, Перевод от меня, Прочее].\n"
            "Категории доходов: [Зарплата, Перевод мне].\n"
            "Категории расходов: [Еда, Транспорт, Жилье, Развлечения, Шоппинг, Здоровье, Услуги, Перевод от меня, Прочее]."
        )

    return (
        "Ты финансовый ассистент. Тебе дан текст, извлечённый из банковской выписки (PDF).\n"
        "Извлеки ВСЕ транзакции (операции) из этого текста.\n\n"
        f"{cat_section}\n\n"
        "Верни JSON-массив транзакций. Каждая транзакция:\n"
        '{"amount": число, "category": "строка из списка", '
        '"description": "краткое описание операции", '
        '"type": "expense" или "income", "date": "ДД.ММ.ГГГГ"}\n\n'
        "Правила:\n"
        "- amount всегда положительное число\n"
        "- Списания, покупки, оплаты → type = \"expense\"\n"
        "- Зачисления, пополнения, зарплата, кэшбэк, возврат → type = \"income\"\n"
        "- Исходящие переводы (отправка денег) → type = \"expense\", category = \"Перевод от меня\"\n"
        "- Входящие переводы (получение денег) → type = \"income\", category = \"Перевод мне\"\n"
        "- Категорию выбирай строго из списка выше. Если не подходит — \"Прочее\"\n"
        "- НЕ пропускай транзакции, извлеки ВСЕ\n"
        "- Верни ТОЛЬКО валидный JSON-массив, без markdown-обёртки, без ```json```, просто чистый JSON"
    )


async def parse_pdf_transactions(
    pdf_text: str, user_categories: list[dict] | None = None,
) -> list[dict] | None:
    """Extract all transactions from bank statement text using AI."""
    # Truncate very long PDFs to avoid token limits
    max_chars = 15000
    if len(pdf_text) > max_chars:
        pdf_text = pdf_text[:max_chars] + "\n\n[... текст обрезан ...]"

    messages = [
        {"role": "system", "content": _build_pdf_prompt(user_categories)},
        {"role": "user", "content": pdf_text},
    ]

    # Try Groq first (fast), fallback to OpenRouter
    content = None
    if GROQ_API_KEY:
        content = await _call_llm(GROQ_BASE_URL, GROQ_API_KEY, GROQ_MODEL, messages, timeout=30)
    if not content:
        content = await _call_llm(OPENROUTER_BASE_URL, OPENROUTER_API_KEY, AI_MODEL, messages, timeout=60)

    if not content:
        return None

    try:
        result = json.loads(content)
        if not isinstance(result, list):
            return None

        validated = []
        for item in result:
            v = _validate_parsed(item, user_categories)
            if v:
                validated.append(v)

        return validated if validated else None

    except Exception as e:
        logger.error("PDF AI parse error: %s", e)
        return None


async def parse_receipt(image_bytes: bytes, user_categories: list[dict] | None = None) -> dict | None:
    """Receipt parsing — requires vision model, stays on OpenRouter."""
    b64 = base64.b64encode(image_bytes).decode()
    messages = [
        {"role": "system", "content": _build_receipt_prompt(user_categories)},
        {
            "role": "user",
            "content": [
                {
                    "type": "image_url",
                    "image_url": {"url": f"data:image/jpeg;base64,{b64}"},
                },
                {"type": "text", "text": "Распознай этот чек."},
            ],
        },
    ]

    content = await _call_llm(OPENROUTER_BASE_URL, OPENROUTER_API_KEY, AI_MODEL, messages, timeout=30)
    if not content:
        return None

    try:
        result = json.loads(content)
        return _validate_parsed(result, user_categories)
    except Exception as e:
        logger.error("Receipt parse error: %s", e)
        return None
