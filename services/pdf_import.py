"""
PDF import service for bank statements.
Parses Sber PDF statements using pdfplumber table extraction + regex fallback.
"""

import re
from datetime import datetime

import pdfplumber

from services.csv_import import ImportedTransaction, _map_category, _parse_amount


def extract_pdf_text(file_bytes: bytes) -> str:
    """Extract all text from a PDF file using pdfplumber."""
    import io as _io

    try:
        pdf = pdfplumber.open(_io.BytesIO(file_bytes))
    except Exception as e:
        raise ValueError("Не удалось открыть PDF-файл. Убедитесь, что файл не повреждён.") from e

    try:
        if not pdf.pages:
            raise ValueError("PDF-файл пуст.")

        texts = []
        for page in pdf.pages:
            text = page.extract_text() or ""
            if text.strip():
                texts.append(text)
    finally:
        pdf.close()
    return "\n\n".join(texts)


# Regex for Sber operation lines:
# "09.03.2026 15:27 069270 Рестораны и кафе 316,00 46 730,47"
# or with "+" for income: "+1 205,94"
_SBER_ROW_RE = re.compile(
    r"(\d{2}\.\d{2}\.\d{4})\s+"  # date
    r"(\d{2}:\d{2})\s+"  # time
    r"(\d{4,6})\s+"  # auth code
    r"(.+?)\s+"  # category (non-greedy)
    r"([+\-]?\d[\d\s]*(?:,\d{1,2})?)\s+"  # amount (with possible spaces as thousand sep)
    r"(\d[\d\s]*(?:,\d{1,2})?)"  # balance
)

# Simpler pattern for lines where auth code is missing or format varies
_SBER_ROW_SIMPLE_RE = re.compile(
    r"(\d{2}\.\d{2}\.\d{4})\s+"  # date
    r"(\d{2}:\d{2})\s+"  # time
    r"(.+?)\s{2,}"  # category (separated by 2+ spaces)
    r"([+\-]?\d[\d\s]*(?:,\d{1,2})?)\s+"  # amount
    r"(\d[\d\s]*(?:,\d{1,2})?)"  # balance
)


def _parse_sber_amount(raw: str) -> tuple[float, str]:
    """Parse Sber amount. Returns (abs_amount, 'income'|'expense').

    In Sber statements expenses have no sign prefix, income has '+'.
    """
    raw = raw.strip()
    is_income = raw.startswith("+")
    amount = _parse_amount(raw)
    if amount is None:
        return 0.0, "expense"
    txn_type = "income" if is_income else "expense"
    return abs(amount), txn_type


def _try_table_extraction(pdf: pdfplumber.PDF, user_cats: list[str]) -> list[ImportedTransaction]:
    """Try extracting transactions via pdfplumber table extraction."""
    transactions: list[ImportedTransaction] = []

    for page in pdf.pages:
        tables = page.extract_tables()
        for table in tables:
            if not table:
                continue
            for row in table:
                if not row or len(row) < 4:
                    continue
                # Skip header rows
                first_cell = (row[0] or "").strip()
                if not re.match(r"\d{2}\.\d{2}\.\d{4}", first_cell):
                    continue

                # Try to parse the row — Sber tables vary in column count
                # Find amount cell — look for numeric values from the right
                amount_raw = None
                category_raw = ""
                description = ""

                # Typical Sber table: [date+time, auth_code, category+desc, amount, balance]
                # or sometimes merged differently
                cells = [c.strip() if c else "" for c in row]

                # Extract date+time
                date_match = re.match(r"(\d{2}\.\d{2}\.\d{4})\s*(\d{2}:\d{2})?", cells[0])
                if not date_match:
                    continue
                date_part = date_match.group(1)
                time_part = date_match.group(2) or "00:00"

                try:
                    date = datetime.strptime(f"{date_part} {time_part}", "%d.%m.%Y %H:%M")
                except ValueError:
                    continue

                # Search for amount in cells (right-to-left, skip last = balance)
                for i in range(len(cells) - 2, 0, -1):
                    val = _parse_amount(cells[i])
                    if val is not None and val != 0:
                        raw_amount = cells[i].strip()
                        amount_val, txn_type = _parse_sber_amount(raw_amount)
                        if amount_val > 0:
                            amount_raw = (amount_val, txn_type)
                            # Category is typically 1-2 cells before amount
                            cat_parts = [cells[j] for j in range(1, i) if cells[j].strip()]
                            if cat_parts:
                                # First non-numeric part is likely category
                                for cp in cat_parts:
                                    if not re.match(r"^[\d\s]+$", cp):
                                        if not category_raw:
                                            category_raw = cp.split("\n")[0].strip()
                                        elif not description:
                                            description = cp.replace("\n", " ").strip()
                            break

                if not amount_raw:
                    continue

                amount_val, txn_type = amount_raw
                category = _map_category(category_raw, user_cats, txn_type)

                transactions.append(
                    ImportedTransaction(
                        amount=amount_val,
                        category=category,
                        description=description[:256],
                        type=txn_type,
                        date=date,
                    )
                )

    return transactions


def _try_text_extraction(pdf: pdfplumber.PDF, user_cats: list[str]) -> list[ImportedTransaction]:
    """Fallback: extract transactions from raw PDF text using regex."""
    transactions: list[ImportedTransaction] = []
    full_text = ""

    for page in pdf.pages:
        page_text = page.extract_text() or ""
        full_text += page_text + "\n"

    lines = full_text.split("\n")
    i = 0
    while i < len(lines):
        line = lines[i].strip()

        # Try full pattern with auth code
        m = _SBER_ROW_RE.match(line)
        if not m:
            m = _SBER_ROW_SIMPLE_RE.match(line)

        if m:
            groups = m.groups()
            if len(groups) == 6:
                # Full pattern: date, time, auth, category, amount, balance
                date_str, time_str, _, category_raw, amount_raw, _ = groups
            else:
                # Simple pattern: date, time, category, amount, balance
                date_str, time_str, category_raw, amount_raw, _ = groups

            try:
                date = datetime.strptime(f"{date_str} {time_str}", "%d.%m.%Y %H:%M")
            except ValueError:
                i += 1
                continue

            amount_val, txn_type = _parse_sber_amount(amount_raw)
            if amount_val == 0:
                i += 1
                continue

            # Next line might be the description
            description = ""
            if i + 1 < len(lines):
                next_line = lines[i + 1].strip()
                # Description lines don't start with a date and are not empty
                if next_line and not re.match(r"\d{2}\.\d{2}\.\d{4}", next_line):
                    # Skip header-like lines
                    if not any(
                        kw in next_line.lower()
                        for kw in ("дата операции", "категория", "сумма в валюте", "продолжение")
                    ):
                        description = next_line
                        i += 1  # skip description line

            category_raw = category_raw.strip()
            category = _map_category(category_raw, user_cats, txn_type)

            transactions.append(
                ImportedTransaction(
                    amount=amount_val,
                    category=category,
                    description=description[:256],
                    type=txn_type,
                    date=date,
                )
            )

        i += 1

    return transactions


def parse_pdf(
    file_bytes: bytes,
    user_cats: list[str],
) -> tuple[str, list[ImportedTransaction]]:
    """
    Parse a bank PDF statement.

    Returns:
        (bank_name, list_of_transactions)
    Raises:
        ValueError with user-friendly message on failure.
    """
    try:
        import io

        pdf = pdfplumber.open(io.BytesIO(file_bytes))
    except Exception as e:
        raise ValueError("Не удалось открыть PDF-файл. Убедитесь, что файл не повреждён.") from e

    if not pdf.pages:
        raise ValueError("PDF-файл пуст.")

    # Check if it looks like a Sber statement
    first_page_text = (pdf.pages[0].extract_text() or "").lower()
    is_sber = any(
        kw in first_page_text
        for kw in (
            "сбербанк",
            "сбер",
            "расшифровка операций",
            "сбербанк онлайн",
            "дата операции",
            "остаток средств",
        )
    )

    bank_name = "Сбер (PDF)" if is_sber else "PDF выписка"

    # Try table extraction first, then text fallback
    transactions = _try_table_extraction(pdf, user_cats)

    if not transactions:
        transactions = _try_text_extraction(pdf, user_cats)

    pdf.close()

    if not transactions:
        raise ValueError(
            "Не удалось извлечь транзакции из PDF.\nУбедитесь, что это выписка из банка, а не скан/фотография."
        )

    return bank_name, transactions
