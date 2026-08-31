import logging
from datetime import datetime, timedelta

from aiogram import Router, F, Bot
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import Message, CallbackQuery, InlineKeyboardMarkup, InlineKeyboardButton
from sqlalchemy import select, func

from db.engine import async_session
from db.models import User, Transaction, CategoryBudget
from keyboards.main import confirm_transaction_kb, category_picker_kb, undo_kb, confirm_currency_kb, confirm_date_kb
from services.ai_parser import parse_transaction, parse_receipt
from services.voice import transcribe_voice
from services.limits import (
    check_and_use_ai, check_and_use_voice,
    ai_limit_message, voice_limit_message,
)
from utils.helpers import format_amount, get_user_categories, get_family_ids, family_txn_filter

logger = logging.getLogger(__name__)

router = Router()

MENU_BUTTONS = {"📊 Статистика", "📋 История", "⚡ Шаблоны", "☰ Меню", "📥 Скачать Excel", "⚙️ Настройки", "🔄 Регулярные", "📤 Импорт выписки", "❓ Справка"}


class TransactionConfirm(StatesGroup):
    confirming = State()
    picking_category = State()
    picking_currency = State()
    editing_amount = State()
    editing_description = State()
    editing_date = State()


# ---------- Helpers ----------

def _confirm_text(parsed: dict, currency: str) -> str:
    emoji = "📉" if parsed["type"] == "expense" else "📈"
    type_label = "Расход" if parsed["type"] == "expense" else "Доход"
    desc = parsed.get("description", "")
    txn_date: datetime | None = parsed.get("date")
    lines = [
        "Проверь данные перед сохранением:\n",
        f"{emoji} {type_label}: {parsed['category']}",
        f"💰 Сумма: {format_amount(parsed['amount'], currency)}",
    ]
    if txn_date and txn_date.date() != datetime.now().date():
        lines.append(f"📅 Дата: {txn_date.strftime('%d.%m.%Y')}")
    if desc:
        lines.append(f"📝 {desc}")
    lines.append("\nВсё верно?")
    return "\n".join(lines)


def _cat_kb(user_cats: list) -> object:
    # user_cats already contains all categories (default + custom) from DB
    all_cats = [c["name"] for c in user_cats]
    if not all_cats:
        # Absolute fallback if user somehow has zero categories
        all_cats = ["Еда", "Транспорт", "Жилье", "Развлечения", "Шоппинг",
                    "Здоровье", "Услуги", "Зарплата", "Прочее"]
    return category_picker_kb(all_cats)


def _confirm_kb(data: dict) -> InlineKeyboardMarkup:
    """Build confirmation keyboard from FSM data, carrying family toggle state."""
    return confirm_transaction_kb(
        data["parsed"]["type"],
        in_family=data.get("in_family", False),
        is_family_txn=data.get("is_family_txn", False),
        expanded=data.get("edit_expanded", False),
        batch_mode=data.get("batch_edit_idx") is not None,
    )


def _confirm_full_text(data: dict) -> str:
    """Confirm text with batch header if editing a batch item."""
    text = _confirm_text(data["parsed"], data["currency"])
    idx = data.get("batch_edit_idx")
    if idx is not None:
        text = f"✏️ Редактирование #{idx + 1}:\n\n" + text
    return text


async def _get_today_expense(user_id: int, session) -> float:
    today_start = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
    txn_filter = await family_txn_filter(user_id, session)
    q = await session.execute(
        select(func.coalesce(func.sum(Transaction.amount), 0)).where(
            txn_filter,
            Transaction.type == "expense",
            Transaction.created_at >= today_start,
        )
    )
    return q.scalar()


async def _check_category_budget(user_id: int, category: str, session) -> str:
    """Check if category budget is exceeded after saving a transaction."""
    family_ids = await get_family_ids(user_id, session)
    result = await session.execute(
        select(CategoryBudget).where(
            CategoryBudget.user_id.in_(family_ids),
            CategoryBudget.category == category,
        ).limit(1)
    )
    budget = result.scalar_one_or_none()
    if not budget:
        return ""

    month_start = datetime.now().replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    txn_filter = await family_txn_filter(user_id, session)
    q = await session.execute(
        select(func.coalesce(func.sum(Transaction.amount), 0)).where(
            txn_filter,
            Transaction.type == "expense",
            Transaction.category == category,
            Transaction.created_at >= month_start,
        )
    )
    spent = q.scalar()
    remaining = budget.monthly_limit - spent
    pct = spent / budget.monthly_limit * 100 if budget.monthly_limit else 0

    if pct >= 100:
        return f"\n🔴 Бюджет «{category}» превышен! ({int(spent)}/{int(budget.monthly_limit)})"
    elif pct >= 80:
        return f"\n🟡 Бюджет «{category}» почти исчерпан ({pct:.0f}%, осталось {int(max(remaining, 0))})"
    return ""


async def _check_limit(user: User, session) -> str:
    if not user or not user.monthly_limit:
        return ""
    month_start = datetime.now().replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    txn_filter = await family_txn_filter(user.id, session)
    q = await session.execute(
        select(func.coalesce(func.sum(Transaction.amount), 0)).where(
            txn_filter,
            Transaction.type == "expense",
            Transaction.created_at >= month_start,
        )
    )
    month_total = q.scalar()
    remaining = user.monthly_limit - month_total
    pct = remaining / user.monthly_limit * 100
    currency = user.currency or "RUB"
    if pct <= 0:
        return f"\n\n🚫 Бюджет исчерпан! Лимит: {format_amount(user.monthly_limit, currency)}"
    elif pct <= 10:
        return (
            f"\n\n⚠️ Бюджет почти исчерпан! "
            f"Осталось: {format_amount(remaining, currency)} ({pct:.0f}%)"
        )
    return ""


async def _cancel_pending_confirm(bot: Bot, chat_id: int, state: FSMContext):
    """If there's a pending confirmation, quietly cancel it."""
    current = await state.get_state()
    if current and current.startswith("TransactionConfirm:"):
        data = await state.get_data()
        msg_id = data.get("confirm_msg_id")
        if msg_id:
            try:
                await bot.edit_message_text("❌ Отменено", chat_id=chat_id, message_id=msg_id)
            except Exception:
                pass
        await state.clear()


def _batch_confirm_text(parsed_list: list[dict], currency: str) -> str:
    lines = [f"Найдено {len(parsed_list)} транзакций:\n"]
    total_expense = 0
    total_income = 0
    for i, p in enumerate(parsed_list, 1):
        emoji = "📉" if p["type"] == "expense" else "📈"
        desc = p.get("description", "")
        line = f"{i}. {emoji} {p['category']} — {format_amount(p['amount'], currency)}"
        if desc:
            line += f" ({desc})"
        lines.append(line)
        if p["type"] == "expense":
            total_expense += p["amount"]
        else:
            total_income += p["amount"]
    lines.append("")
    if total_expense:
        lines.append(f"📉 Итого расходов: {format_amount(total_expense, currency)}")
    if total_income:
        lines.append(f"📈 Итого доходов: {format_amount(total_income, currency)}")
    lines.append("\nСохранить все?")
    return "\n".join(lines)


def _batch_confirm_kb(count: int) -> InlineKeyboardMarkup:
    # Edit buttons: [✏️ 1] [✏️ 2] [✏️ 3] ...
    edit_rows = []
    row = []
    for i in range(count):
        row.append(InlineKeyboardButton(text=f"✏️ {i + 1}", callback_data=f"txn_batch_edit_{i}"))
        if len(row) == 4:
            edit_rows.append(row)
            row = []
    if row:
        edit_rows.append(row)

    return InlineKeyboardMarkup(inline_keyboard=[
        *edit_rows,
        [InlineKeyboardButton(text="✅ Сохранить все", callback_data="txn_save_all")],
        [InlineKeyboardButton(text="❌ Отменить", callback_data="txn_cancel")],
    ])


async def _parse_and_show_confirm(
    text: str,
    user_id: int,
    waiting_msg: Message,
    state: FSMContext,
    *,
    parsed_override: dict | None = None,
):
    user_cats = await get_user_categories(user_id)

    if parsed_override:
        parsed_list = [parsed_override]
    else:
        parsed_list = await parse_transaction(text, user_cats)

    if not parsed_list:
        if parsed_override is not None:
            err = "Не удалось распознать чек. Попробуй сфотографировать ровнее или ввести сумму текстом."
        else:
            err = "Не удалось распознать транзакцию. Попробуй написать иначе:\n«Купил кофе 300р» или «Зарплата 80000»"
        await waiting_msg.edit_text(err)
        return

    async with async_session() as session:
        user = await session.get(User, user_id)
        currency = user.currency if user else "RUB"
        family_ids = await get_family_ids(user_id, session)
        in_family = len(family_ids) > 1

    # Single transaction → existing confirmation flow
    if len(parsed_list) == 1:
        parsed = parsed_list[0]
        fsm_data = dict(
            parsed=parsed,
            currency=currency,
            user_cats=user_cats,
            in_family=in_family,
            is_family_txn=False,
        )
        confirm_msg = await waiting_msg.edit_text(
            _confirm_text(parsed, currency),
            reply_markup=confirm_transaction_kb(parsed["type"], in_family=in_family, is_family_txn=False),
        )
        fsm_data["confirm_msg_id"] = confirm_msg.message_id
        await state.set_state(TransactionConfirm.confirming)
        await state.update_data(**fsm_data)
        return

    # Multiple transactions → batch confirmation
    fsm_data = dict(
        parsed_list=parsed_list,
        currency=currency,
        user_cats=user_cats,
        in_family=in_family,
        is_family_txn=False,
    )
    confirm_msg = await waiting_msg.edit_text(
        _batch_confirm_text(parsed_list, currency),
        reply_markup=_batch_confirm_kb(len(parsed_list)),
    )
    fsm_data["confirm_msg_id"] = confirm_msg.message_id
    await state.set_state(TransactionConfirm.confirming)
    await state.update_data(**fsm_data)


# ---------- Entry handlers ----------

@router.message(F.voice)
async def handle_voice_transaction(message: Message, bot: Bot, state: FSMContext):
    await _cancel_pending_confirm(bot, message.chat.id, state)

    allowed, used, limit = await check_and_use_voice(
        message.from_user.id, message.from_user.username
    )
    if not allowed:
        await message.answer(voice_limit_message(used, limit))
        return

    waiting_msg = await message.answer("🎙️ Распознаю голосовое...")
    try:
        file_info = await bot.get_file(message.voice.file_id)
        audio_bytes = await bot.download_file(file_info.file_path)
        text = await transcribe_voice(audio_bytes.read())
    except Exception as e:
        logger.error("Voice processing error for user %s: %s", message.from_user.id, e, exc_info=True)
        await waiting_msg.edit_text("Не удалось обработать голосовое. Попробуй ещё раз.")
        return

    if not text:
        await waiting_msg.edit_text(
            "Не удалось распознать голосовое. Попробуй написать текстом."
        )
        return

    suffix = "" if limit == 0 else f"\n📊 Голосовые: {used}/{limit}"
    await waiting_msg.edit_text(f"🎙️ Распознано: «{text}»\n⏳ Анализирую...{suffix}")
    await _parse_and_show_confirm(text, message.from_user.id, waiting_msg, state)


async def _handle_receipt_photo(message: Message, bot: Bot, state: FSMContext, file_id: str):
    await _cancel_pending_confirm(bot, message.chat.id, state)

    allowed, used, limit = await check_and_use_ai(
        message.from_user.id, message.from_user.username
    )
    if not allowed:
        await message.answer(ai_limit_message(used, limit))
        return

    waiting_msg = await message.answer("📸 Анализирую чек...")

    try:
        file_info = await bot.get_file(file_id)
        file_data = await bot.download_file(file_info.file_path)
        image_bytes = file_data.read()
    except Exception as e:
        logger.error("Photo download error for user %s: %s", message.from_user.id, e, exc_info=True)
        await waiting_msg.edit_text("Не удалось загрузить фото. Попробуй ещё раз.")
        return

    user_cats = await get_user_categories(message.from_user.id)
    parsed = await parse_receipt(image_bytes, user_cats)

    await _parse_and_show_confirm(
        "", message.from_user.id, waiting_msg, state, parsed_override=parsed
    )


@router.message(F.photo)
async def handle_photo_receipt(message: Message, bot: Bot, state: FSMContext):
    file_id = message.photo[-1].file_id
    await _handle_receipt_photo(message, bot, state, file_id)


@router.message(F.document)
async def handle_document_receipt(message: Message, bot: Bot, state: FSMContext):
    mime = message.document.mime_type or ""
    if not mime.startswith("image/"):
        return  # PDFs are handled by import_csv router (registered earlier)
    await _handle_receipt_photo(message, bot, state, message.document.file_id)


@router.message(F.text, ~F.text.startswith("/"), ~F.text.in_(MENU_BUTTONS))
async def handle_transaction(message: Message, bot: Bot, state: FSMContext):
    await _cancel_pending_confirm(bot, message.chat.id, state)

    allowed, used, limit = await check_and_use_ai(
        message.from_user.id, message.from_user.username
    )
    if not allowed:
        await message.answer(ai_limit_message(used, limit))
        return

    suffix = "" if limit == 0 else f"\n📊 AI-запросы: {used}/{limit}"
    waiting_msg = await message.answer(f"⏳ Анализирую...{suffix}")
    await _parse_and_show_confirm(message.text[:500], message.from_user.id, waiting_msg, state)


# ---------- Confirmation callbacks ----------

@router.callback_query(TransactionConfirm.confirming, F.data == "txn_save")
async def txn_save(callback: CallbackQuery, state: FSMContext):
    data = await state.get_data()
    parsed = data["parsed"]
    currency = data["currency"]

    async with async_session() as session:
        user = await session.get(User, callback.from_user.id)
        if not user:
            user = User(id=callback.from_user.id, username=callback.from_user.username)
            session.add(user)
            await session.flush()

        txn_kwargs: dict = dict(
            user_id=user.id,
            amount=parsed["amount"],
            category=parsed["category"],
            description=parsed.get("description", ""),
            type=parsed["type"],
            is_family=data.get("is_family_txn", False),
        )
        if parsed.get("date"):
            txn_kwargs["created_at"] = parsed["date"]
        txn = Transaction(**txn_kwargs)
        session.add(txn)
        await session.flush()
        txn_id = txn.id

        today_total = await _get_today_expense(callback.from_user.id, session)
        limit_warning = await _check_limit(user, session)
        cat_budget_warning = ""
        if parsed["type"] == "expense":
            cat_budget_warning = await _check_category_budget(
                callback.from_user.id, parsed["category"], session
            )
        await session.commit()

    await state.clear()

    type_emoji = "📉" if parsed["type"] == "expense" else "📈"
    type_label = "Расход" if parsed["type"] == "expense" else "Доход"
    desc = parsed.get("description", "")

    text = (
        f"✅ Записано!\n"
        f"{type_emoji} {type_label}: {parsed['category']} — "
        f"{format_amount(parsed['amount'], currency)}"
    )
    if desc:
        text += f"\n📝 {desc}"
    if parsed["type"] == "expense":
        text += f"\n\n💰 Расходы за сегодня: {format_amount(today_total, currency)}"
        text += limit_warning
        text += cat_budget_warning

    await callback.message.edit_text(text, reply_markup=undo_kb(txn_id))
    await callback.answer()


@router.callback_query(TransactionConfirm.confirming, F.data == "txn_save_all")
async def txn_save_all(callback: CallbackQuery, state: FSMContext):
    data = await state.get_data()
    parsed_list = data.get("parsed_list", [])
    currency = data["currency"]

    if not parsed_list:
        await callback.answer("Нет транзакций для сохранения.", show_alert=True)
        return

    async with async_session() as session:
        user = await session.get(User, callback.from_user.id)
        if not user:
            user = User(id=callback.from_user.id, username=callback.from_user.username)
            session.add(user)
            await session.flush()

        for parsed in parsed_list:
            txn_kwargs = dict(
                user_id=user.id,
                amount=parsed["amount"],
                category=parsed["category"],
                description=parsed.get("description", ""),
                type=parsed["type"],
                is_family=data.get("is_family_txn", False),
            )
            if parsed.get("date"):
                txn_kwargs["created_at"] = parsed["date"]
            session.add(Transaction(**txn_kwargs))

        today_total = await _get_today_expense(callback.from_user.id, session)
        limit_warning = await _check_limit(user, session)
        await session.commit()

    await state.clear()

    lines = [f"✅ Записано {len(parsed_list)} транзакций!\n"]
    for p in parsed_list:
        emoji = "📉" if p["type"] == "expense" else "📈"
        desc = f' ({p["description"]})' if p.get("description") else ""
        lines.append(f"{emoji} {p['category']} — {format_amount(p['amount'], currency)}{desc}")
    lines.append(f"\n💰 Расходы за сегодня: {format_amount(today_total, currency)}")
    lines.append(limit_warning)

    await callback.message.edit_text("\n".join(lines))
    await callback.answer()


@router.callback_query(TransactionConfirm.confirming, F.data.startswith("txn_batch_edit_"))
async def txn_batch_edit(callback: CallbackQuery, state: FSMContext):
    """Enter edit mode for a single item in the batch."""
    idx = int(callback.data.split("_")[-1])
    data = await state.get_data()
    parsed_list = data.get("parsed_list", [])

    if idx < 0 or idx >= len(parsed_list):
        await callback.answer("Некорректный номер.", show_alert=True)
        return

    # Set the active item as `parsed` so all existing edit handlers work
    await state.update_data(
        parsed=parsed_list[idx],
        batch_edit_idx=idx,
        edit_expanded=False,
    )
    data = await state.get_data()

    await callback.message.edit_text(
        f"✏️ Редактирование #{idx + 1}:\n\n" + _confirm_text(parsed_list[idx], data["currency"]),
        reply_markup=_confirm_kb(data),
    )
    await callback.answer()


@router.callback_query(TransactionConfirm.confirming, F.data == "txn_batch_done")
async def txn_batch_done(callback: CallbackQuery, state: FSMContext):
    """Return from single-item edit back to batch view."""
    data = await state.get_data()
    idx = data.get("batch_edit_idx")
    parsed_list = data.get("parsed_list", [])
    parsed = data.get("parsed")

    # Sync edited item back into the list
    if idx is not None and parsed and 0 <= idx < len(parsed_list):
        parsed_list[idx] = parsed

    await state.update_data(
        parsed_list=parsed_list,
        batch_edit_idx=None,
        parsed=None,
        edit_expanded=False,
    )

    currency = data["currency"]
    await callback.message.edit_text(
        _batch_confirm_text(parsed_list, currency),
        reply_markup=_batch_confirm_kb(len(parsed_list)),
    )
    await callback.answer()


@router.callback_query(TransactionConfirm.confirming, F.data == "txn_cancel")
async def txn_cancel(callback: CallbackQuery, state: FSMContext):
    await state.clear()
    await callback.message.edit_text("❌ Отменено.")
    await callback.answer()


@router.callback_query(TransactionConfirm.confirming, F.data == "txn_toggle_type")
async def txn_toggle_type(callback: CallbackQuery, state: FSMContext):
    data = await state.get_data()
    parsed = data["parsed"]
    parsed["type"] = "income" if parsed["type"] == "expense" else "expense"
    await state.update_data(parsed=parsed)
    await callback.message.edit_text(
        _confirm_full_text(data),
        reply_markup=_confirm_kb(data),
    )
    await callback.answer()


@router.callback_query(TransactionConfirm.confirming, F.data == "txn_toggle_family")
async def txn_toggle_family(callback: CallbackQuery, state: FSMContext):
    data = await state.get_data()
    new_val = not data.get("is_family_txn", False)
    await state.update_data(is_family_txn=new_val)
    data["is_family_txn"] = new_val
    await callback.message.edit_text(
        _confirm_full_text(data),
        reply_markup=_confirm_kb(data),
    )
    label = "👨‍👩‍👧 В группу" if new_val else "👤 Личный"
    await callback.answer(label)


@router.callback_query(TransactionConfirm.confirming, F.data == "txn_expand_edit")
async def txn_expand_edit(callback: CallbackQuery, state: FSMContext):
    data = await state.get_data()
    await state.update_data(edit_expanded=True)
    data["edit_expanded"] = True
    await callback.message.edit_reply_markup(reply_markup=_confirm_kb(data))
    await callback.answer()


@router.callback_query(TransactionConfirm.confirming, F.data == "txn_collapse_edit")
async def txn_collapse_edit(callback: CallbackQuery, state: FSMContext):
    data = await state.get_data()
    await state.update_data(edit_expanded=False)
    data["edit_expanded"] = False
    await callback.message.edit_reply_markup(reply_markup=_confirm_kb(data))
    await callback.answer()


@router.callback_query(TransactionConfirm.confirming, F.data == "txn_change_cat")
async def txn_change_cat(callback: CallbackQuery, state: FSMContext):
    data = await state.get_data()
    await callback.message.edit_text(
        "Выбери категорию:",
        reply_markup=_cat_kb(data.get("user_cats", [])),
    )
    await state.set_state(TransactionConfirm.picking_category)
    await callback.answer()


@router.callback_query(TransactionConfirm.picking_category, F.data.startswith("txn_setcat_"))
async def txn_set_category(callback: CallbackQuery, state: FSMContext):
    cat = callback.data[len("txn_setcat_"):]
    data = await state.get_data()
    parsed = data["parsed"]
    parsed["category"] = cat
    await state.update_data(parsed=parsed, edit_expanded=True)
    data["edit_expanded"] = True
    await state.set_state(TransactionConfirm.confirming)
    await callback.message.edit_text(
        _confirm_full_text(data),
        reply_markup=_confirm_kb(data),
    )
    await callback.answer()


@router.callback_query(TransactionConfirm.picking_category, F.data == "txn_back_to_confirm")
async def txn_back_to_confirm(callback: CallbackQuery, state: FSMContext):
    await state.update_data(edit_expanded=True)
    data = await state.get_data()
    await state.set_state(TransactionConfirm.confirming)
    await callback.message.edit_text(
        _confirm_full_text(data),
        reply_markup=_confirm_kb(data),
    )
    await callback.answer()


# ---------- Edit amount ----------

@router.callback_query(TransactionConfirm.confirming, F.data == "txn_edit_amount")
async def txn_edit_amount_prompt(callback: CallbackQuery, state: FSMContext):
    await state.set_state(TransactionConfirm.editing_amount)
    await callback.message.edit_text(
        "💰 Введи новую сумму:",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[[
            InlineKeyboardButton(text="◀️ Назад", callback_data="txn_back_to_confirm"),
        ]]),
    )
    await callback.answer()


@router.message(TransactionConfirm.editing_amount, F.text)
async def txn_edit_amount_input(message: Message, bot: Bot, state: FSMContext):
    raw = message.text.replace(",", ".").strip()
    try:
        amount = float(raw)
        if amount <= 0:
            raise ValueError
    except ValueError:
        await message.answer("⚠️ Введи корректную сумму (например: 1500 или 49.99)")
        return

    data = await state.get_data()
    parsed = data["parsed"]
    parsed["amount"] = amount
    await state.update_data(parsed=parsed, edit_expanded=True)
    data["edit_expanded"] = True
    await state.set_state(TransactionConfirm.confirming)

    try:
        await message.delete()
    except Exception:
        pass

    confirm_msg_id = data.get("confirm_msg_id")
    if confirm_msg_id:
        await bot.edit_message_text(
            _confirm_full_text(data),
            chat_id=message.chat.id,
            message_id=confirm_msg_id,
            reply_markup=_confirm_kb(data),
        )


# ---------- Edit description ----------

@router.callback_query(TransactionConfirm.confirming, F.data == "txn_edit_desc")
async def txn_edit_desc_prompt(callback: CallbackQuery, state: FSMContext):
    await state.set_state(TransactionConfirm.editing_description)
    await callback.message.edit_text(
        "📝 Введи описание (или «-» чтобы убрать):",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[[
            InlineKeyboardButton(text="◀️ Назад", callback_data="txn_back_to_confirm"),
        ]]),
    )
    await callback.answer()


@router.message(TransactionConfirm.editing_description, F.text)
async def txn_edit_desc_input(message: Message, bot: Bot, state: FSMContext):
    text = message.text.strip()
    new_desc = "" if text == "-" else text

    data = await state.get_data()
    parsed = data["parsed"]
    parsed["description"] = new_desc
    await state.update_data(parsed=parsed, edit_expanded=True)
    data["edit_expanded"] = True
    await state.set_state(TransactionConfirm.confirming)

    try:
        await message.delete()
    except Exception:
        pass

    confirm_msg_id = data.get("confirm_msg_id")
    if confirm_msg_id:
        await bot.edit_message_text(
            _confirm_full_text(data),
            chat_id=message.chat.id,
            message_id=confirm_msg_id,
            reply_markup=_confirm_kb(data),
        )


# ---------- Edit currency ----------

@router.callback_query(TransactionConfirm.confirming, F.data == "txn_change_currency")
async def txn_change_currency_prompt(callback: CallbackQuery, state: FSMContext):
    await state.set_state(TransactionConfirm.picking_currency)
    await callback.message.edit_text(
        "💱 Выбери валюту для этой транзакции:",
        reply_markup=confirm_currency_kb(),
    )
    await callback.answer()


@router.callback_query(TransactionConfirm.picking_currency, F.data.startswith("txn_setcur_"))
async def txn_set_currency(callback: CallbackQuery, state: FSMContext):
    currency = callback.data[len("txn_setcur_"):]
    data = await state.get_data()
    await state.update_data(currency=currency, edit_expanded=True)
    data["edit_expanded"] = True
    data["currency"] = currency
    await state.set_state(TransactionConfirm.confirming)
    await callback.message.edit_text(
        _confirm_full_text(data),
        reply_markup=_confirm_kb(data),
    )
    await callback.answer(f"Валюта: {currency}")


# Shared "back" handler works from all sub-states
@router.callback_query(
    F.data == "txn_back_to_confirm",
    TransactionConfirm.picking_currency,
)
async def txn_back_from_currency(callback: CallbackQuery, state: FSMContext):
    await state.update_data(edit_expanded=True)
    data = await state.get_data()
    await state.set_state(TransactionConfirm.confirming)
    await callback.message.edit_text(
        _confirm_full_text(data),
        reply_markup=_confirm_kb(data),
    )
    await callback.answer()


@router.callback_query(
    F.data == "txn_back_to_confirm",
    TransactionConfirm.editing_amount,
)
async def txn_back_from_amount(callback: CallbackQuery, state: FSMContext):
    await state.update_data(edit_expanded=True)
    data = await state.get_data()
    await state.set_state(TransactionConfirm.confirming)
    await callback.message.edit_text(
        _confirm_full_text(data),
        reply_markup=_confirm_kb(data),
    )
    await callback.answer()


@router.callback_query(
    F.data == "txn_back_to_confirm",
    TransactionConfirm.editing_description,
)
async def txn_back_from_desc(callback: CallbackQuery, state: FSMContext):
    await state.update_data(edit_expanded=True)
    data = await state.get_data()
    await state.set_state(TransactionConfirm.confirming)
    await callback.message.edit_text(
        _confirm_full_text(data),
        reply_markup=_confirm_kb(data),
    )
    await callback.answer()


# ---------- Edit date ----------

def _parse_date_input(text: str) -> datetime | None:
    """Parse user-entered date string. Returns datetime at start-of-day or None."""
    text = text.strip()
    now = datetime.now()
    for fmt in ("%d.%m.%Y", "%d.%m.%y", "%d.%m"):
        try:
            dt = datetime.strptime(text, fmt)
            # For formats without year, use current year
            if fmt == "%d.%m":
                dt = dt.replace(year=now.year)
            return dt.replace(hour=0, minute=0, second=0, microsecond=0)
        except ValueError:
            continue
    return None


@router.callback_query(TransactionConfirm.confirming, F.data == "txn_edit_date")
async def txn_edit_date_prompt(callback: CallbackQuery, state: FSMContext):
    await state.set_state(TransactionConfirm.editing_date)
    await callback.message.edit_text(
        "📅 Выбери дату транзакции:",
        reply_markup=confirm_date_kb(),
    )
    await callback.answer()


@router.callback_query(TransactionConfirm.editing_date, F.data.startswith("txn_setdate_"))
async def txn_set_date_quick(callback: CallbackQuery, state: FSMContext):
    suffix = callback.data[len("txn_setdate_"):]

    if suffix == "manual":
        await callback.message.edit_text(
            "📅 Введи дату в формате ДД.ММ или ДД.ММ.ГГГГ\nНапример: 15.02 или 15.02.2025",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[[
                InlineKeyboardButton(text="◀️ Назад", callback_data="txn_back_date_to_picker"),
            ]]),
        )
        await callback.answer()
        return

    days_ago = int(suffix)
    date = (datetime.now() - timedelta(days=days_ago)).replace(
        hour=0, minute=0, second=0, microsecond=0
    )
    data = await state.get_data()
    parsed = data["parsed"]
    # Store None for "today" to keep the default behavior
    parsed["date"] = None if days_ago == 0 else date
    await state.update_data(parsed=parsed, edit_expanded=True)
    data["edit_expanded"] = True
    await state.set_state(TransactionConfirm.confirming)
    await callback.message.edit_text(
        _confirm_full_text(data),
        reply_markup=_confirm_kb(data),
    )
    await callback.answer()


@router.message(TransactionConfirm.editing_date, F.text)
async def txn_edit_date_input(message: Message, bot: Bot, state: FSMContext):
    date = _parse_date_input(message.text)
    if not date:
        await message.answer(
            "⚠️ Не могу распознать дату. Введи в формате ДД.ММ или ДД.ММ.ГГГГ\n"
            "Например: 15.02 или 15.02.2025"
        )
        return

    if date.date() > datetime.now().date():
        await message.answer("⚠️ Дата не может быть в будущем.")
        return

    data = await state.get_data()
    parsed = data["parsed"]
    parsed["date"] = date
    await state.update_data(parsed=parsed, edit_expanded=True)
    data["edit_expanded"] = True
    await state.set_state(TransactionConfirm.confirming)

    try:
        await message.delete()
    except Exception:
        pass

    confirm_msg_id = data.get("confirm_msg_id")
    if confirm_msg_id:
        await bot.edit_message_text(
            _confirm_full_text(data),
            chat_id=message.chat.id,
            message_id=confirm_msg_id,
            reply_markup=_confirm_kb(data),
        )


@router.callback_query(TransactionConfirm.editing_date, F.data == "txn_back_to_confirm")
async def txn_back_from_date(callback: CallbackQuery, state: FSMContext):
    await state.update_data(edit_expanded=True)
    data = await state.get_data()
    await state.set_state(TransactionConfirm.confirming)
    await callback.message.edit_text(
        _confirm_full_text(data),
        reply_markup=_confirm_kb(data),
    )
    await callback.answer()


@router.callback_query(TransactionConfirm.editing_date, F.data == "txn_back_date_to_picker")
async def txn_back_date_to_picker(callback: CallbackQuery, state: FSMContext):
    await callback.message.edit_text(
        "📅 Выбери дату транзакции:",
        reply_markup=confirm_date_kb(),
    )
    await callback.answer()


# ---------- Undo ----------

@router.callback_query(F.data.startswith("txn_undo_"))
async def txn_undo(callback: CallbackQuery):
    try:
        txn_id = int(callback.data.split("_")[2])
    except (IndexError, ValueError):
        await callback.answer("Некорректный запрос.", show_alert=True)
        return

    async with async_session() as session:
        txn = await session.get(Transaction, txn_id)
        if not txn or txn.user_id != callback.from_user.id:
            await callback.answer("Запись уже удалена.", show_alert=True)
            return
        await session.delete(txn)
        await session.commit()

    await callback.message.edit_reply_markup(reply_markup=None)
    await callback.answer("↩️ Запись отменена.")
