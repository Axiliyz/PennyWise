"""
CSV import service for bank statements.
Supported banks: Tinkoff, Sber, universal CSV.
"""

import csv
import io
import re
from dataclasses import dataclass
from datetime import datetime


@dataclass
class ImportedTransaction:
    amount: float
    category: str
    description: str
    type: str  # "income" | "expense"
    date: datetime


# --------------- Category mapping ---------------

_CATEGORY_MAP: dict[str, str] = {
    # Tinkoff MCC / category names
    "Супермаркеты": "Еда",
    "Рестораны": "Еда",
    "Фастфуд": "Еда",
    "Продукты": "Еда",
    "Транспорт": "Транспорт",
    "Такси": "Транспорт",
    "Топливо": "Транспорт",
    "Аренда": "Жилье",
    "ЖКХ": "Жилье",
    "Коммунальные услуги": "Жилье",
    "Развлечения": "Развлечения",
    "Кино": "Развлечения",
    "Музыка": "Развлечения",
    "Одежда и обувь": "Шоппинг",
    "Красота": "Шоппинг",
    "Маркетплейсы": "Шоппинг",
    "Здоровье": "Здоровье",
    "Аптеки": "Здоровье",
    "Медицина": "Здоровье",
    "Связь": "Услуги",
    "Мобильная связь": "Услуги",
    "Интернет": "Услуги",
    "Образование": "Услуги",
    "Переводы": "Прочее",
    "Наличные": "Прочее",
    "Другое": "Прочее",
    # Sber
    "Зарплата": "Зарплата",
    # Transfers
    "Переводы": "Перевод",
    "Перевод": "Перевод",
    "Наличные": "Прочее",
}

# Bank categories that indicate a transfer (need type-aware mapping)
_TRANSFER_KEYWORDS = ("перевод", "переводы", "p2p", "transfer")


def _map_category(raw: str, user_cats: list[str], txn_type: str = "expense") -> str:
    """Map bank category to user's categories."""
    if not raw:
        return "Прочее"

    raw_lower = raw.lower()

    # Check if this is a transfer — pick direction based on type
    is_transfer = any(kw in raw_lower for kw in _TRANSFER_KEYWORDS)
    if is_transfer:
        if txn_type == "income" and "Перевод мне" in user_cats:
            return "Перевод мне"
        if txn_type == "expense" and "Перевод от меня" in user_cats:
            return "Перевод от меня"

    # Exact match with user categories
    for uc in user_cats:
        if uc.lower() == raw_lower:
            return uc
    # Mapping table
    for pattern, target in _CATEGORY_MAP.items():
        if pattern.lower() in raw_lower:
            if target in user_cats:
                return target
            return target  # fallback to default name
    # Fuzzy: if user has a category that contains the raw string
    for uc in user_cats:
        if uc.lower() in raw_lower or raw_lower in uc.lower():
            return uc
    return "Прочее"


# --------------- Date parsing ---------------

_DATE_FORMATS = [
    "%d.%m.%Y %H:%M:%S",
    "%d.%m.%Y %H:%M",
    "%d.%m.%Y",
    "%Y-%m-%dT%H:%M:%S",
    "%Y-%m-%d %H:%M:%S",
    "%Y-%m-%d",
]


def _parse_date(raw: str) -> datetime | None:
    raw = raw.strip()
    for fmt in _DATE_FORMATS:
        try:
            return datetime.strptime(raw, fmt)
        except ValueError:
            continue
    return None


# --------------- Amount parsing ---------------

def _parse_amount(raw: str) -> float | None:
    """Parse amount string, handling commas as decimal separators."""
    raw = raw.strip().replace("\xa0", "").replace(" ", "")
    raw = raw.replace(",", ".")
    raw = re.sub(r"[^\d.\-]", "", raw)
    try:
        return float(raw)
    except ValueError:
        return None


# --------------- Bank-specific parsers ---------------

def _detect_delimiter(text: str) -> str:
    """Detect CSV delimiter (semicolon or comma)."""
    first_line = text.split("\n", 1)[0]
    if first_line.count(";") > first_line.count(","):
        return ";"
    return ","


def _normalize_header(h: str) -> str:
    """Normalize header: strip BOM, whitespace, quotes, lowercase."""
    return h.strip().strip('"').strip("'").strip("\ufeff").lower()


class _BankParser:
    """Base class for bank CSV parsers."""

    name: str = ""

    @staticmethod
    def detect(headers: list[str]) -> bool:
        raise NotImplementedError

    @staticmethod
    def parse_row(row: dict, user_cats: list[str]) -> ImportedTransaction | None:
        raise NotImplementedError


class TinkoffParser(_BankParser):
    name = "Тинькофф"

    @staticmethod
    def detect(headers: list[str]) -> bool:
        # Tinkoff CSV has: Дата операции, Дата платежа, Номер карты, Статус, Сумма операции, ...
        h_set = {h for h in headers}
        return "дата операции" in h_set and "сумма операции" in h_set

    @staticmethod
    def parse_row(row: dict, user_cats: list[str]) -> ImportedTransaction | None:
        status = row.get("статус", "").strip()
        if status and status.upper() not in ("OK", "ВЫПОЛНЕНА"):
            return None

        date = _parse_date(row.get("дата операции", "") or row.get("дата платежа", ""))
        if not date:
            return None

        amount = _parse_amount(row.get("сумма операции", "") or row.get("сумма платежа", ""))
        if amount is None or amount == 0:
            return None

        raw_category = row.get("категория", "")
        description = row.get("описание", "").strip()

        if amount > 0:
            txn_type = "income"
        else:
            txn_type = "expense"
            amount = abs(amount)

        category = _map_category(raw_category, user_cats, txn_type)

        return ImportedTransaction(
            amount=amount,
            category=category,
            description=description,
            type=txn_type,
            date=date,
        )


class SberParser(_BankParser):
    name = "Сбер"

    @staticmethod
    def detect(headers: list[str]) -> bool:
        h_set = {h for h in headers}
        # Sber variants: different export formats
        return (
            ("сумма" in h_set and "категория" in h_set and "дата" in h_set)
            or ("дата операции" in h_set and "сумма" in h_set and "описание операции" in h_set)
        )

    @staticmethod
    def parse_row(row: dict, user_cats: list[str]) -> ImportedTransaction | None:
        # Try various Sber column name formats
        date_raw = row.get("дата", "") or row.get("дата операции", "")
        date = _parse_date(date_raw)
        if not date:
            return None

        amount = _parse_amount(row.get("сумма", "") or row.get("сумма операции", ""))
        if amount is None or amount == 0:
            return None

        raw_category = row.get("категория", "")
        description = (
            row.get("описание", "")
            or row.get("описание операции", "")
            or row.get("назначение платежа", "")
        ).strip()

        if amount > 0:
            txn_type = "income"
        else:
            txn_type = "expense"
            amount = abs(amount)

        category = _map_category(raw_category, user_cats, txn_type)

        return ImportedTransaction(
            amount=amount,
            category=category,
            description=description,
            type=txn_type,
            date=date,
        )


class UniversalParser(_BankParser):
    """Fallback parser — tries to find date, amount, and description columns."""

    name = "Универсальный"

    # Column name patterns
    _DATE_KEYS = ("дата", "date", "время", "datetime", "дата операции", "дата платежа")
    _AMOUNT_KEYS = ("сумма", "amount", "sum", "сумма операции", "сумма платежа")
    _DESC_KEYS = ("описание", "description", "назначение", "комментарий", "memo", "описание операции")
    _CAT_KEYS = ("категория", "category", "тип")

    @staticmethod
    def detect(headers: list[str]) -> bool:
        h_set = {h for h in headers}
        has_date = any(k in h_set for k in UniversalParser._DATE_KEYS)
        has_amount = any(k in h_set for k in UniversalParser._AMOUNT_KEYS)
        return has_date and has_amount

    @staticmethod
    def _find_col(row: dict, keys: tuple) -> str:
        for k in keys:
            if k in row and row[k].strip():
                return row[k].strip()
        return ""

    @staticmethod
    def parse_row(row: dict, user_cats: list[str]) -> ImportedTransaction | None:
        date_raw = UniversalParser._find_col(row, UniversalParser._DATE_KEYS)
        date = _parse_date(date_raw)
        if not date:
            return None

        amount_raw = UniversalParser._find_col(row, UniversalParser._AMOUNT_KEYS)
        amount = _parse_amount(amount_raw)
        if amount is None or amount == 0:
            return None

        description = UniversalParser._find_col(row, UniversalParser._DESC_KEYS)
        raw_category = UniversalParser._find_col(row, UniversalParser._CAT_KEYS)

        if amount > 0:
            txn_type = "income"
        else:
            txn_type = "expense"
            amount = abs(amount)

        category = _map_category(raw_category, user_cats, txn_type)

        return ImportedTransaction(
            amount=amount,
            category=category,
            description=description,
            type=txn_type,
            date=date,
        )


_PARSERS: list[type[_BankParser]] = [TinkoffParser, SberParser, UniversalParser]


# --------------- Main entry point ---------------

def parse_csv(
    file_bytes: bytes,
    user_cats: list[str],
) -> tuple[str, list[ImportedTransaction]]:
    """
    Parse a bank CSV file.

    Returns:
        (bank_name, list_of_transactions)
    Raises:
        ValueError with user-friendly message on failure.
    """
    # Try UTF-8, then Windows-1251 (common for Russian bank exports)
    text = None
    for encoding in ("utf-8-sig", "cp1251", "utf-8", "latin-1"):
        try:
            text = file_bytes.decode(encoding)
            break
        except (UnicodeDecodeError, ValueError):
            continue

    if not text or not text.strip():
        raise ValueError("Не удалось прочитать файл. Убедитесь, что это CSV-файл.")

    delimiter = _detect_delimiter(text)

    reader = csv.DictReader(io.StringIO(text), delimiter=delimiter)
    if not reader.fieldnames:
        raise ValueError("CSV-файл пуст или имеет неверный формат.")

    headers = [_normalize_header(h) for h in reader.fieldnames]
    # Create normalized-key dict reader
    rows_raw = list(reader)

    # Detect bank
    parser: type[_BankParser] | None = None
    for p in _PARSERS:
        if p.detect(headers):
            parser = p
            break

    if parser is None:
        raise ValueError(
            "Не удалось определить формат CSV.\n"
            "Поддерживаются: Тинькофф, Сбер.\n"
            "Или CSV с колонками: дата, сумма."
        )

    # Parse rows
    transactions: list[ImportedTransaction] = []
    for raw_row in rows_raw:
        # Normalize keys
        row = {_normalize_header(k): v for k, v in raw_row.items() if k}
        txn = parser.parse_row(row, user_cats)
        if txn:
            transactions.append(txn)

    if not transactions:
        raise ValueError("В файле не найдено ни одной транзакции.")

    return parser.name, transactions
