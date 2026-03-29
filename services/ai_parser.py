import base64
import json
import logging

import httpx

from config import OPENROUTER_API_KEY, OPENROUTER_BASE_URL, AI_MODEL

logger = logging.getLogger(__name__)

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
        f"Ты финансовый ассистент. Твоя задача — извлечь из текста данные о транзакции в формате JSON.\n"
        f"{cat_section}\n"
        f"Выбирай категорию строго из списка выше. Если не подходит ни одна — используй 'Прочее'.\n"
        f"Если тип транзакции не ясен, по умолчанию считай расходом (expense).\n"
        f"Доходы (income) — это: зарплата, аванс, премия, бонус, стипендия, пенсия, пособие, алименты, "
        f"фриланс, подработка, дивиденды, проценты, кэшбэк, возврат, возврат денег, выручка, доход, "
        f"прибыль, гонорар, вознаграждение, получил, пришло, перевод мне, подарок деньгами.\n"
        f"Расходы (expense) — всё остальное, включая переводы другим людям.\n"
        f"ВАЖНО про переводы:\n"
        f"- Если кто-то перевёл ТЕБЕ деньги (входящий перевод, получение) → type=income, category=\"Перевод мне\"\n"
        f"- Если ТЫ перевёл кому-то деньги (исходящий перевод, отправка) → type=expense, category=\"Перевод от меня\"\n\n"
        f"Верни ТОЛЬКО валидный JSON без markdown-обёртки, без ```json```, просто чистый JSON:\n"
        f'{{"amount": число, "category": "строка", "description": "краткое описание", "type": "expense" или "income"}}'
    )


async def parse_transaction(text: str, user_categories: list[dict] | None = None) -> dict | None:
    text = text[:500]
    headers = {
        "Authorization": f"Bearer {OPENROUTER_API_KEY}",
        "Content-Type": "application/json",
    }
    payload = {
        "model": AI_MODEL,
        "messages": [
            {"role": "system", "content": _build_prompt(user_categories)},
            {"role": "user", "content": text},
        ],
        "temperature": 0.1,
    }

    try:
        async with httpx.AsyncClient(timeout=30) as client:
            resp = await client.post(OPENROUTER_BASE_URL, json=payload, headers=headers)
            resp.raise_for_status()

        data = resp.json()
        content = data["choices"][0]["message"]["content"].strip()

        # Убираем markdown-обёртку если LLM всё-таки добавила
        if content.startswith("```"):
            content = content.split("\n", 1)[1]
            content = content.rsplit("```", 1)[0].strip()

        result = json.loads(content)
        return _validate_parsed(result, user_categories, fallback_desc=text)

    except Exception as e:
        logger.error("AI parse error: %s", e)
        return None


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
    headers = {
        "Authorization": f"Bearer {OPENROUTER_API_KEY}",
        "Content-Type": "application/json",
    }

    # Truncate very long PDFs to avoid token limits
    max_chars = 15000
    if len(pdf_text) > max_chars:
        pdf_text = pdf_text[:max_chars] + "\n\n[... текст обрезан ...]"

    payload = {
        "model": AI_MODEL,
        "messages": [
            {"role": "system", "content": _build_pdf_prompt(user_categories)},
            {"role": "user", "content": pdf_text},
        ],
        "temperature": 0.1,
    }

    try:
        async with httpx.AsyncClient(timeout=60) as client:
            resp = await client.post(OPENROUTER_BASE_URL, json=payload, headers=headers)
            resp.raise_for_status()

        data = resp.json()
        content = data["choices"][0]["message"]["content"].strip()

        if content.startswith("```"):
            content = content.split("\n", 1)[1]
            content = content.rsplit("```", 1)[0].strip()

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
    headers = {
        "Authorization": f"Bearer {OPENROUTER_API_KEY}",
        "Content-Type": "application/json",
    }
    b64 = base64.b64encode(image_bytes).decode()
    payload = {
        "model": AI_MODEL,
        "messages": [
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
        ],
        "temperature": 0.1,
    }

    try:
        async with httpx.AsyncClient(timeout=30) as client:
            resp = await client.post(OPENROUTER_BASE_URL, json=payload, headers=headers)
            resp.raise_for_status()

        data = resp.json()
        content = data["choices"][0]["message"]["content"].strip()

        if content.startswith("```"):
            content = content.split("\n", 1)[1]
            content = content.rsplit("```", 1)[0].strip()

        result = json.loads(content)
        return _validate_parsed(result, user_categories)

    except Exception as e:
        logger.error("Receipt parse error: %s", e)
        return None
