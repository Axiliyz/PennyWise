from datetime import datetime, timedelta

from aiogram import Router, F
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import Message, CallbackQuery, InlineKeyboardMarkup, InlineKeyboardButton
from sqlalchemy import select, func

from db.engine import async_session
from db.models import User, Transaction
from keyboards.main import edit_txn_field_kb, edit_cat_kb
from utils.helpers import format_amount, get_user_categories

router = Router()

PAGE_SIZE = 10

# Filter encoding: 2-char string "{type}{period}"
#   type:   a=all  e=expense  i=income
#   period: a=all  m=month    w=week
_TYPE_LABELS   = {"a": "Все",       "e": "Расходы",    "i": "Доходы"}
_PERIOD_LABELS = {"a": "Всё время", "m": "Месяц",      "w": "Неделя"}
_ON, _OFF = "●", "○"


# ---------- FSM ----------

class EditTxnState(StatesGroup):
    choosing_field = State()
    editing_amount = State()
    editing_description = State()
    editing_category = State()


# ---------- Keyboards ----------

def _filter_rows(flt: str) -> list:
    tc, pc = flt[0], flt[1]
    type_row = [
        InlineKeyboardButton(
            text=f"{_ON if tc == c else _OFF} {_TYPE_LABELS[c]}",
            callback_data=f"hf_{c}{pc}",
        )
        for c in "aei"
    ]
    period_row = [
        InlineKeyboardButton(
            text=f"{_ON if pc == c else _OFF} {_PERIOD_LABELS[c]}",
            callback_data=f"hf_{tc}{c}",
        )
        for c in "amw"
    ]
    return [type_row, period_row]


def history_kb(transactions: list, page: int, total: int, flt: str = "aa") -> InlineKeyboardMarkup:
    rows = _filter_rows(flt)

    edit_row, del_row = [], []
    for i, txn in enumerate(transactions, start=1):
        edit_row.append(InlineKeyboardButton(text=f"✏️ {i}", callback_data=f"edit_txn_{txn.id}_{page}_{flt}"))
        del_row.append(InlineKeyboardButton(text=f"🗑 {i}", callback_data=f"del_txn_{txn.id}_{page}_{flt}"))
        if len(edit_row) == 5:
            rows.extend([edit_row, del_row])
            edit_row, del_row = [], []
    if edit_row:
        rows.extend([edit_row, del_row])

    nav = []
    if page > 0:
        nav.append(InlineKeyboardButton(text="◀️ Назад", callback_data=f"hp_{page - 1}_{flt}"))
    if (page + 1) * PAGE_SIZE < total:
        nav.append(InlineKeyboardButton(text="Вперёд ▶️", callback_data=f"hp_{page + 1}_{flt}"))
    if nav:
        rows.append(nav)

    return InlineKeyboardMarkup(inline_keyboard=rows)


def _filter_only_kb(flt: str) -> InlineKeyboardMarkup:
    """Keyboard with only filter rows — shown when no records match the filter."""
    return InlineKeyboardMarkup(inline_keyboard=_filter_rows(flt))


# ---------- Helpers ----------

async def render_history(user_id: int, page: int, flt: str = "aa") -> tuple[str, InlineKeyboardMarkup | None, bool]:
    tc, pc = flt[0], flt[1]
    now = datetime.now()

    async with async_session() as session:
        user = await session.get(User, user_id)
        currency = user.currency if user else "RUB"

        conditions = [Transaction.user_id == user_id]
        if tc == "e":
            conditions.append(Transaction.type == "expense")
        elif tc == "i":
            conditions.append(Transaction.type == "income")
        if pc == "m":
            month_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
            conditions.append(Transaction.created_at >= month_start)
        elif pc == "w":
            week_start = (now - timedelta(days=now.weekday())).replace(hour=0, minute=0, second=0, microsecond=0)
            conditions.append(Transaction.created_at >= week_start)

        total_q = await session.execute(select(func.count()).where(*conditions))
        total = total_q.scalar()

        if total == 0:
            if flt == "aa":
                return "У тебя пока нет записей.", None, False
            type_l   = {"a": "",         "e": "расходов", "i": "доходов"}[tc]
            period_l = {"a": "",         "m": "за этот месяц", "w": "за эту неделю"}[pc]
            desc = " ".join(p for p in [type_l, period_l] if p) or "по фильтру"
            return f"Записей {desc} нет.", _filter_only_kb(flt), False

        # Clamp page in case records were deleted
        max_page = (total - 1) // PAGE_SIZE
        page = min(page, max_page)

        rows = await session.execute(
            select(Transaction)
            .where(*conditions)
            .order_by(Transaction.created_at.desc())
            .offset(page * PAGE_SIZE)
            .limit(PAGE_SIZE)
        )
        transactions = rows.scalars().all()

    pages = (total + PAGE_SIZE - 1) // PAGE_SIZE
    lines = [f"📋 История (стр. {page + 1}/{pages})"]
    if flt != "aa":
        lines.append(f"Фильтр: {_TYPE_LABELS[tc]} · {_PERIOD_LABELS[pc]}")
    lines.append("✏️ — редактировать · 🗑 — удалить\n")

    for i, txn in enumerate(transactions, start=1):
        emoji = "📉" if txn.type == "expense" else "📈"
        date = txn.created_at.strftime("%d %b")
        desc = f" · {txn.description}" if txn.description else ""
        lines.append(f"{i}. {emoji} {date} · {txn.category} — {format_amount(txn.amount, currency)}{desc}")

    return "\n".join(lines), history_kb(transactions, page, total, flt), True


async def _txn_edit_text(txn: Transaction, currency: str) -> str:
    emoji = "📉" if txn.type == "expense" else "📈"
    desc = f"\n📝 {txn.description}" if txn.description else ""
    return (
        f"✏️ Редактирование записи\n\n"
        f"{emoji} {txn.category} — {format_amount(txn.amount, currency)}{desc}\n\n"
        f"Что изменить?"
    )


# ---------- History handlers ----------

@router.message(F.text == "📋 История")
async def show_history(message: Message):
    text, kb, _ = await render_history(message.from_user.id, page=0)
    await message.answer(text, reply_markup=kb)


@router.callback_query(F.data.startswith("hf_"))
async def history_filter(callback: CallbackQuery):
    flt = callback.data[3:]
    if len(flt) != 2 or flt[0] not in "aei" or flt[1] not in "amw":
        await callback.answer()
        return
    text, kb, _ = await render_history(callback.from_user.id, 0, flt)
    await callback.message.edit_text(text, reply_markup=kb)
    await callback.answer()


@router.callback_query(F.data.startswith("hp_"))
async def history_page_filtered(callback: CallbackQuery):
    parts = callback.data.split("_")
    page = int(parts[1])
    flt = parts[2] if len(parts) > 2 else "aa"
    text, kb, _ = await render_history(callback.from_user.id, page, flt)
    await callback.message.edit_text(text, reply_markup=kb)
    await callback.answer()


@router.callback_query(F.data.startswith("hist_page_"))
async def history_page_legacy(callback: CallbackQuery):
    page = int(callback.data.split("_")[2])
    text, kb, _ = await render_history(callback.from_user.id, page)
    await callback.message.edit_text(text, reply_markup=kb)
    await callback.answer()


@router.callback_query(F.data.startswith("del_txn_"))
async def delete_transaction(callback: CallbackQuery):
    parts = callback.data.split("_")
    txn_id = int(parts[2])
    page = int(parts[3])
    flt = parts[4] if len(parts) > 4 else "aa"

    async with async_session() as session:
        txn = await session.get(Transaction, txn_id)
        if not txn or txn.user_id != callback.from_user.id:
            await callback.answer("Запись не найдена.", show_alert=True)
            return
        await session.delete(txn)
        await session.commit()

    await callback.answer("Удалено.")
    text, kb, _ = await render_history(callback.from_user.id, page, flt)
    await callback.message.edit_text(text, reply_markup=kb)


# ---------- Edit transaction handlers ----------

@router.callback_query(F.data.startswith("edit_txn_"))
async def edit_txn_start(callback: CallbackQuery, state: FSMContext):
    parts = callback.data.split("_")
    txn_id = int(parts[2])
    page = int(parts[3])
    flt = parts[4] if len(parts) > 4 else "aa"

    async with async_session() as session:
        txn = await session.get(Transaction, txn_id)
        if not txn or txn.user_id != callback.from_user.id:
            await callback.answer("Запись не найдена.", show_alert=True)
            return
        user = await session.get(User, callback.from_user.id)
        currency = user.currency if user else "RUB"

    await state.set_state(EditTxnState.choosing_field)
    await state.update_data(txn_id=txn_id, page=page, currency=currency, flt=flt)
    await callback.message.edit_text(
        await _txn_edit_text(txn, currency),
        reply_markup=edit_txn_field_kb(),
    )
    await callback.answer()


@router.callback_query(EditTxnState.choosing_field, F.data == "edit_f_back")
async def edit_back_to_history(callback: CallbackQuery, state: FSMContext):
    data = await state.get_data()
    await state.clear()
    text, kb, _ = await render_history(callback.from_user.id, data.get("page", 0), data.get("flt", "aa"))
    await callback.message.edit_text(text, reply_markup=kb)
    await callback.answer()


# --- Edit amount ---

@router.callback_query(EditTxnState.choosing_field, F.data == "edit_f_amount")
async def edit_amount_start(callback: CallbackQuery, state: FSMContext):
    await state.set_state(EditTxnState.editing_amount)
    await callback.message.edit_text("Введи новую сумму:")
    await callback.answer()


@router.message(EditTxnState.editing_amount)
async def edit_amount_done(message: Message, state: FSMContext):
    try:
        amount = float(message.text.strip().replace(" ", "").replace(",", "."))
        if amount <= 0:
            raise ValueError
    except ValueError:
        await message.answer("Введи положительное число.")
        return

    data = await state.get_data()
    async with async_session() as session:
        txn = await session.get(Transaction, data["txn_id"])
        if not txn or txn.user_id != message.from_user.id:
            await message.answer("Запись не найдена.")
            await state.clear()
            return
        txn.amount = amount
        await session.commit()

    await state.clear()
    await message.answer("✅ Сумма обновлена!")
    text, kb, _ = await render_history(message.from_user.id, data.get("page", 0), data.get("flt", "aa"))
    await message.answer(text, reply_markup=kb)


# --- Edit description ---

@router.callback_query(EditTxnState.choosing_field, F.data == "edit_f_desc")
async def edit_desc_start(callback: CallbackQuery, state: FSMContext):
    await state.set_state(EditTxnState.editing_description)
    await callback.message.edit_text("Введи новое описание (или «-» чтобы очистить):")
    await callback.answer()


@router.message(EditTxnState.editing_description)
async def edit_desc_done(message: Message, state: FSMContext):
    desc = message.text.strip()
    if desc == "-":
        desc = ""

    data = await state.get_data()
    async with async_session() as session:
        txn = await session.get(Transaction, data["txn_id"])
        if not txn or txn.user_id != message.from_user.id:
            await message.answer("Запись не найдена.")
            await state.clear()
            return
        txn.description = desc[:256]
        await session.commit()

    await state.clear()
    await message.answer("✅ Описание обновлено!")
    text, kb, _ = await render_history(message.from_user.id, data.get("page", 0), data.get("flt", "aa"))
    await message.answer(text, reply_markup=kb)


# --- Edit category ---

@router.callback_query(EditTxnState.choosing_field, F.data == "edit_f_cat")
async def edit_cat_start(callback: CallbackQuery, state: FSMContext):
    user_cats = await get_user_categories(callback.from_user.id)
    cat_names = [c["name"] for c in user_cats]
    await state.update_data(edit_cat_list=cat_names)
    await state.set_state(EditTxnState.editing_category)
    await callback.message.edit_text(
        "Выбери новую категорию:",
        reply_markup=edit_cat_kb(cat_names),
    )
    await callback.answer()


@router.callback_query(EditTxnState.editing_category, F.data == "edit_back_to_field")
async def edit_cat_back(callback: CallbackQuery, state: FSMContext):
    data = await state.get_data()
    await state.set_state(EditTxnState.choosing_field)

    async with async_session() as session:
        txn = await session.get(Transaction, data["txn_id"])
        user = await session.get(User, callback.from_user.id)
        currency = user.currency if user else "RUB"

    await callback.message.edit_text(
        await _txn_edit_text(txn, currency),
        reply_markup=edit_txn_field_kb(),
    )
    await callback.answer()


@router.callback_query(EditTxnState.editing_category, F.data.startswith("edit_setcat_"))
async def edit_cat_done(callback: CallbackQuery, state: FSMContext):
    idx = int(callback.data.split("_")[2])
    data = await state.get_data()
    cat_list = data.get("edit_cat_list", [])

    if idx >= len(cat_list):
        await callback.answer("Ошибка выбора.", show_alert=True)
        return

    cat = cat_list[idx]
    async with async_session() as session:
        txn = await session.get(Transaction, data["txn_id"])
        if not txn or txn.user_id != callback.from_user.id:
            await callback.answer("Запись не найдена.", show_alert=True)
            return
        txn.category = cat
        await session.commit()

    await state.clear()
    await callback.answer("✅ Категория обновлена!")
    text, kb, _ = await render_history(callback.from_user.id, data.get("page", 0), data.get("flt", "aa"))
    await callback.message.edit_text(text, reply_markup=kb)


# --- Stray messages in edit states ---

@router.message(EditTxnState.choosing_field, F.text, ~F.text.startswith("/"))
async def edit_choosing_stray(message: Message):
    await message.answer("Нажми кнопку выше, чтобы выбрать поле для редактирования.")


@router.message(EditTxnState.editing_category, F.text, ~F.text.startswith("/"))
async def edit_category_stray(message: Message):
    await message.answer("Выбери категорию из кнопок выше.")
