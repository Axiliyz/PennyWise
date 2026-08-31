import logging
from datetime import datetime

from aiogram import Router, F, Bot
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import Message, CallbackQuery

from db.engine import async_session
from db.models import User, Transaction
from keyboards.main import import_confirm_kb
from services.csv_import import parse_csv, ImportedTransaction
from services.pdf_import import parse_pdf, extract_pdf_text
from services.ai_parser import parse_pdf_transactions
from services.limits import check_premium_feature, premium_only_message
from utils.helpers import format_amount, get_user_categories, get_family_ids

router = Router()
logger = logging.getLogger(__name__)

MAX_FILE_SIZE = 10 * 1024 * 1024  # 10 MB


class ImportState(StatesGroup):
    waiting_file = State()
    confirming = State()


def _is_csv(mime: str, name: str) -> bool:
    return (
        "csv" in mime
        or "text" in mime
        or "excel" in mime
        or "spreadsheet" in mime
        or name.endswith(".csv")
        or name.endswith(".txt")
    )


def _is_pdf(mime: str, name: str) -> bool:
    return "pdf" in mime or name.endswith(".pdf")


def _is_pdf_document(message: Message) -> bool:
    """Filter: matches only PDF documents."""
    if not message.document:
        return False
    mime = (message.document.mime_type or "").lower()
    name = (message.document.file_name or "").lower()
    return _is_pdf(mime, name)


async def _show_import_preview(
    transactions: list[ImportedTransaction],
    bank_name: str,
    user_id: int,
    waiting_msg: Message,
    state: FSMContext,
):
    """Build import preview and show confirmation keyboard."""
    async with async_session() as session:
        user = await session.get(User, user_id)
        currency = user.currency if user else "RUB"
        family_ids = await get_family_ids(user_id, session)
    in_family = len(family_ids) > 1

    expenses = [t for t in transactions if t.type == "expense"]
    incomes = [t for t in transactions if t.type == "income"]
    total_exp = sum(t.amount for t in expenses)
    total_inc = sum(t.amount for t in incomes)

    dates = [t.date for t in transactions]
    date_min = min(dates)
    date_max = max(dates)
    date_range = (
        f"{date_min.strftime('%d.%m.%Y')} — {date_max.strftime('%d.%m.%Y')}"
        if date_min.date() != date_max.date()
        else date_min.strftime("%d.%m.%Y")
    )

    cat_totals: dict[str, float] = {}
    for t in expenses:
        cat_totals[t.category] = cat_totals.get(t.category, 0) + t.amount
    top_cats = sorted(cat_totals.items(), key=lambda x: x[1], reverse=True)[:5]
    cat_lines = "\n".join(
        f"  • {cat}: {format_amount(amt, currency)}" for cat, amt in top_cats
    )

    text = (
        f"📄 Источник: {bank_name}\n"
        f"📅 Период: {date_range}\n"
        f"📊 Найдено: {len(transactions)} транзакций\n\n"
        f"📉 Расходы: {len(expenses)} на {format_amount(total_exp, currency)}\n"
        f"📈 Доходы: {len(incomes)} на {format_amount(total_inc, currency)}\n"
    )
    if cat_lines:
        text += f"\n🏷 Топ категорий расходов:\n{cat_lines}\n"
    text += "\nИмпортировать?"

    txn_dicts = [
        {
            "amount": t.amount,
            "category": t.category,
            "description": t.description,
            "type": t.type,
            "date": t.date.isoformat(),
        }
        for t in transactions
    ]

    await state.set_state(ImportState.confirming)
    await state.update_data(
        import_transactions=txn_dicts,
        import_bank=bank_name,
        in_family=in_family,
        is_family_txn=False,
    )

    await waiting_msg.edit_text(
        text,
        reply_markup=import_confirm_kb(
            len(transactions), bank_name,
            in_family=in_family,
        ),
    )


async def _download_document(message: Message, bot: Bot) -> bytes:
    """Download document from Telegram and return bytes."""
    file_info = await bot.get_file(message.document.file_id)
    file_data = await bot.download_file(file_info.file_path)
    return file_data.read()


async def _parse_pdf_with_fallback(
    file_bytes: bytes,
    user_cats_raw: list[dict],
    waiting_msg: Message,
) -> tuple[str, list[ImportedTransaction]]:
    """Try regex PDF parsing first, fall back to AI for unknown formats."""
    user_cats = [c["name"] for c in user_cats_raw]

    # 1) Try structured regex parsing (fast, works for Sber)
    try:
        bank_name, transactions = parse_pdf(file_bytes, user_cats)
        if transactions:
            return bank_name, transactions
    except ValueError:
        pass  # Fall through to AI

    # 2) Extract text and use AI
    await waiting_msg.edit_text("🤖 Распознаю операции с помощью AI...")

    pdf_text = extract_pdf_text(file_bytes)

    if not pdf_text.strip():
        raise ValueError(
            "Не удалось извлечь текст из PDF.\n"
            "Возможно, это скан — попробуй отправить как фото."
        )

    ai_results = await parse_pdf_transactions(pdf_text, user_cats_raw)
    if not ai_results:
        raise ValueError(
            "Не удалось распознать транзакции из PDF.\n"
            "Попробуй другой формат выписки или отправь как фото."
        )

    # Convert AI dicts to ImportedTransaction
    transactions = []
    for item in ai_results:
        raw_date = item.get("date", "")
        date = None
        for fmt in ("%d.%m.%Y", "%Y-%m-%d", "%d/%m/%Y", "%d.%m.%Y %H:%M"):
            try:
                date = datetime.strptime(raw_date, fmt)
                break
            except (ValueError, TypeError):
                continue
        if date is None:
            logger.warning("Could not parse AI date %r, using now()", raw_date)
            date = datetime.now()

        transactions.append(ImportedTransaction(
            amount=item["amount"],
            category=item.get("category", "Прочее"),
            description=item.get("description", "")[:256],
            type=item.get("type", "expense"),
            date=date,
        ))

    return "PDF выписка (AI)", transactions


# ---------- Entry ----------

@router.message(Command("import"))
@router.message(F.text == "📤 Импорт выписки")
async def cmd_import(message: Message, state: FSMContext):
    await state.set_state(ImportState.waiting_file)
    await message.answer(
        "📤 Отправь файл с выпиской из банка (CSV или PDF).\n\n"
        "Поддерживаемые форматы:\n"
        "• CSV — Тинькофф, Сбер, любой с колонками «дата» и «сумма»\n"
        "• PDF — любой банк (Сбер, Тинькофф, Альфа и др.)\n\n"
        "Как получить выписку:\n"
        "Тинькофф → Операции → Выписка → CSV/PDF\n"
        "Сбер → История → Выписки и справки → Расшифровка операций\n\n"
        "💡 Также можно просто отправить PDF в чат без команды."
    )


# ---------- Receive file (in import state) ----------

@router.message(ImportState.waiting_file, F.document)
async def handle_import_file(message: Message, bot: Bot, state: FSMContext):
    doc = message.document

    if doc.file_size and doc.file_size > MAX_FILE_SIZE:
        await message.answer("⚠️ Файл слишком большой. Максимум 10 МБ.")
        return

    mime = (doc.mime_type or "").lower()
    name = (doc.file_name or "").lower()

    is_csv_file = _is_csv(mime, name)
    is_pdf_file = _is_pdf(mime, name)

    if not is_csv_file and not is_pdf_file:
        await message.answer("⚠️ Отправь файл в формате CSV или PDF.")
        return

    if is_pdf_file and not await check_premium_feature(message.from_user.id):
        await message.answer(premium_only_message("Импорт PDF-выписок"))
        return

    waiting_msg = await message.answer("⏳ Обрабатываю файл...")

    try:
        file_bytes = await _download_document(message, bot)
    except Exception as e:
        logger.error("Import file download error: %s", e)
        await waiting_msg.edit_text("⚠️ Не удалось скачать файл. Попробуй ещё раз.")
        return

    user_cats_raw = await get_user_categories(message.from_user.id)

    try:
        if is_pdf_file:
            bank_name, transactions = await _parse_pdf_with_fallback(
                file_bytes, user_cats_raw, waiting_msg,
            )
        else:
            user_cats = [c["name"] for c in user_cats_raw]
            bank_name, transactions = parse_csv(file_bytes, user_cats)
    except ValueError as e:
        await waiting_msg.edit_text(f"⚠️ {e}")
        return
    except Exception as e:
        logger.error("Import parse error: %s", e)
        await waiting_msg.edit_text("⚠️ Ошибка при обработке файла. Проверь формат.")
        return

    await _show_import_preview(transactions, bank_name, message.from_user.id, waiting_msg, state)


@router.message(ImportState.waiting_file, ~F.document)
async def import_not_document(message: Message):
    await message.answer("📤 Отправь файл (CSV или PDF) как документ.")


# ---------- Auto-detect PDF in chat (no /import needed) ----------

@router.message(_is_pdf_document)
async def handle_pdf_auto(message: Message, bot: Bot, state: FSMContext):
    """Auto-detect PDF bank statements sent without going through /import."""
    current = await state.get_state()
    if current == ImportState.confirming:
        await message.answer("⚠️ Сначала подтверди или отмени текущий импорт.")
        return

    doc = message.document

    if doc.file_size and doc.file_size > MAX_FILE_SIZE:
        await message.answer("⚠️ Файл слишком большой. Максимум 10 МБ.")
        return

    if not await check_premium_feature(message.from_user.id):
        await message.answer(premium_only_message("Импорт PDF-выписок"))
        return

    await state.clear()  # Clear any pending state
    waiting_msg = await message.answer("📄 Обрабатываю PDF выписку...")

    try:
        file_bytes = await _download_document(message, bot)
    except Exception as e:
        logger.error("PDF auto-import download error: %s", e)
        await waiting_msg.edit_text("⚠️ Не удалось скачать файл. Попробуй ещё раз.")
        return

    user_cats_raw = await get_user_categories(message.from_user.id)

    try:
        bank_name, transactions = await _parse_pdf_with_fallback(
            file_bytes, user_cats_raw, waiting_msg,
        )
    except ValueError as e:
        await waiting_msg.edit_text(f"⚠️ {e}")
        return
    except Exception as e:
        logger.error("PDF auto-import parse error: %s", e)
        await waiting_msg.edit_text("⚠️ Ошибка при обработке PDF. Проверь формат файла.")
        return

    await _show_import_preview(transactions, bank_name, message.from_user.id, waiting_msg, state)


# ---------- Confirm / Cancel ----------

@router.callback_query(ImportState.confirming, F.data == "import_confirm")
async def import_confirm(callback: CallbackQuery, state: FSMContext):
    data = await state.get_data()
    txn_dicts: list[dict] = data["import_transactions"]
    bank_name = data["import_bank"]

    await callback.message.edit_text(f"⏳ Импортирую {len(txn_dicts)} записей...")

    async with async_session() as session:
        user = await session.get(User, callback.from_user.id)
        if not user:
            user = User(id=callback.from_user.id, username=callback.from_user.username)
            session.add(user)
            await session.flush()

        for td in txn_dicts:
            txn = Transaction(
                user_id=user.id,
                amount=td["amount"],
                category=td["category"],
                description=td["description"],
                type=td["type"],
                is_family=data.get("is_family_txn", False),
                created_at=datetime.fromisoformat(td["date"]),
            )
            session.add(txn)

        await session.commit()

    await state.clear()

    currency = user.currency if user else "RUB"
    expenses = [t for t in txn_dicts if t["type"] == "expense"]
    incomes = [t for t in txn_dicts if t["type"] == "income"]
    total_exp = sum(t["amount"] for t in expenses)
    total_inc = sum(t["amount"] for t in incomes)

    await callback.message.edit_text(
        f"✅ Импортировано {len(txn_dicts)} транзакций из {bank_name}!\n\n"
        f"📉 Расходов: {len(expenses)} на {format_amount(total_exp, currency)}\n"
        f"📈 Доходов: {len(incomes)} на {format_amount(total_inc, currency)}"
    )
    await callback.answer()


@router.callback_query(ImportState.confirming, F.data == "import_cancel")
async def import_cancel(callback: CallbackQuery, state: FSMContext):
    await state.clear()
    await callback.message.edit_text("❌ Импорт отменён.")
    await callback.answer()


@router.callback_query(ImportState.confirming, F.data == "import_toggle_family")
async def import_toggle_family(callback: CallbackQuery, state: FSMContext):
    data = await state.get_data()
    new_val = not data.get("is_family_txn", False)
    await state.update_data(is_family_txn=new_val)
    txn_dicts = data["import_transactions"]
    bank_name = data["import_bank"]
    await callback.message.edit_reply_markup(
        reply_markup=import_confirm_kb(
            len(txn_dicts), bank_name,
            in_family=True, is_family_txn=new_val,
        )
    )
    label = "👨‍👩‍👧 В группу" if new_val else "👤 Личный"
    await callback.answer(label)
