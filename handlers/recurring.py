from aiogram import Router, F
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import (
    Message, CallbackQuery,
    InlineKeyboardMarkup, InlineKeyboardButton,
)
from sqlalchemy import select

from db.engine import async_session
from db.models import RecurringPayment
from services.ai_parser import parse_transaction
from services.scheduler import compute_next_run
from services.limits import check_recurring_limit, recurring_limit_message
from keyboards.main import rec_delete_confirm_kb, rec_info_kb
from utils.helpers import format_amount, get_user_categories

router = Router()

DAYS_RU = ["Понедельник", "Вторник", "Среда", "Четверг", "Пятница", "Суббота", "Воскресенье"]


class RecurringForm(StatesGroup):
    waiting_text = State()
    waiting_period = State()
    waiting_day = State()


# ---------- Клавиатуры ----------

def recurring_list_kb(payments: list) -> InlineKeyboardMarkup:
    rows = []
    for p in payments:
        emoji = "📉" if p.type == "expense" else "📈"
        active = "✅" if p.is_active else "⏸"
        label = f"{active} {emoji} {p.description or p.category} — {p.amount:,.0f}"
        rows.append([
            InlineKeyboardButton(text=label[:40], callback_data=f"rec_info_{p.id}"),
            InlineKeyboardButton(text="🗑", callback_data=f"rec_del_{p.id}"),
        ])
    rows.append([InlineKeyboardButton(text="➕ Добавить", callback_data="rec_add")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def period_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text="📅 Ежемесячно", callback_data="rec_period_monthly"),
        InlineKeyboardButton(text="📆 Еженедельно", callback_data="rec_period_weekly"),
    ]])


def day_of_month_kb() -> InlineKeyboardMarkup:
    rows = []
    for start in range(1, 32, 7):
        row = [
            InlineKeyboardButton(text=str(d), callback_data=f"rec_day_{d}")
            for d in range(start, min(start + 7, 32))
        ]
        rows.append(row)
    return InlineKeyboardMarkup(inline_keyboard=rows)


def day_of_week_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=DAYS_RU[i], callback_data=f"rec_day_{i}") for i in range(5)],
        [InlineKeyboardButton(text=DAYS_RU[i], callback_data=f"rec_day_{i}") for i in range(5, 7)],
    ])


# ---------- Хэндлеры ----------

@router.message(F.text == "🔄 Регулярные")
async def show_recurring(message: Message):
    async with async_session() as session:
        rows = await session.execute(
            select(RecurringPayment)
            .where(RecurringPayment.user_id == message.from_user.id)
            .order_by(RecurringPayment.id)
        )
        payments = rows.scalars().all()

    if not payments:
        await message.answer(
            "У тебя нет регулярных платежей.\nНажми ➕ Добавить чтобы создать.",
            reply_markup=recurring_list_kb([]),
        )
        return

    await message.answer(
        "🔄 Регулярные платежи:",
        reply_markup=recurring_list_kb(payments),
    )


@router.callback_query(F.data == "rec_add")
async def rec_add_start(callback: CallbackQuery, state: FSMContext):
    allowed, count, limit = await check_recurring_limit(callback.from_user.id)
    if not allowed:
        await callback.message.answer(recurring_limit_message(count, limit))
        await callback.answer()
        return
    await callback.message.answer(
        "Напиши платёж как обычно:\n"
        "Например: «Аренда 30000» или «Зарплата 120000»"
    )
    await state.set_state(RecurringForm.waiting_text)
    await callback.answer()


@router.message(RecurringForm.waiting_text)
async def rec_got_text(message: Message, state: FSMContext):
    waiting = await message.answer("⏳ Анализирую...")
    user_cats = await get_user_categories(message.from_user.id)
    parsed = await parse_transaction(message.text, user_cats)
    if not parsed:
        await waiting.edit_text("Не удалось распознать. Попробуй ещё раз.")
        return

    await state.update_data(parsed=parsed)

    async with async_session() as session:
        from db.models import User
        user = await session.get(User, message.from_user.id)
        currency = user.currency if user else "RUB"

    type_emoji = "📉" if parsed["type"] == "expense" else "📈"
    await waiting.edit_text(
        f"{type_emoji} {parsed['category']} — {format_amount(parsed['amount'], currency)}\n"
        f"📝 {parsed.get('description', '')}\n\n"
        f"Как часто повторять?",
        reply_markup=period_kb(),
    )
    await state.set_state(RecurringForm.waiting_period)


@router.callback_query(RecurringForm.waiting_period, F.data.startswith("rec_period_"))
async def rec_got_period(callback: CallbackQuery, state: FSMContext):
    period = callback.data.split("_")[2]
    await state.update_data(period=period)

    if period == "monthly":
        await callback.message.edit_text("Какого числа каждого месяца?", reply_markup=day_of_month_kb())
    else:
        await callback.message.edit_text("Какой день недели?", reply_markup=day_of_week_kb())

    await state.set_state(RecurringForm.waiting_day)
    await callback.answer()


@router.callback_query(RecurringForm.waiting_day, F.data.startswith("rec_day_"))
async def rec_got_day(callback: CallbackQuery, state: FSMContext):
    day = int(callback.data.split("_")[2])
    data = await state.get_data()
    parsed = data["parsed"]
    period = data["period"]

    next_run = compute_next_run(period, day)

    async with async_session() as session:
        payment = RecurringPayment(
            user_id=callback.from_user.id,
            amount=parsed["amount"],
            category=parsed["category"],
            description=parsed.get("description", ""),
            type=parsed["type"],
            period=period,
            day=day,
            next_run=next_run,
        )
        session.add(payment)
        await session.commit()

    period_label = "ежемесячно" if period == "monthly" else "еженедельно"
    if period == "monthly":
        day_label = f"{day}-го числа"
    else:
        day_label = DAYS_RU[day]

    next_label = "Следующее поступление" if parsed["type"] == "income" else "Следующее списание"

    await callback.message.edit_text(
        f"✅ Регулярный платёж добавлен!\n"
        f"📝 {parsed.get('description') or parsed['category']} — {parsed['amount']:,.0f}\n"
        f"🔁 {period_label}, {day_label}\n"
        f"⏭ {next_label}: {next_run.strftime('%d.%m.%Y')}"
    )
    await state.clear()
    await callback.answer()


@router.callback_query(F.data.startswith("rec_del_"))
async def rec_delete_ask(callback: CallbackQuery):
    payment_id = int(callback.data.split("_")[2])

    async with async_session() as session:
        payment = await session.get(RecurringPayment, payment_id)
        if not payment or payment.user_id != callback.from_user.id:
            await callback.answer("Не найдено.", show_alert=True)
            return

    emoji = "📉" if payment.type == "expense" else "📈"
    label = payment.description or payment.category
    await callback.message.edit_text(
        f"Удалить регулярный платёж?\n\n{emoji} {label} — {payment.amount:,.0f}",
        reply_markup=rec_delete_confirm_kb(payment_id),
    )
    await callback.answer()


@router.callback_query(F.data.startswith("rec_del_yes_"))
async def rec_delete_confirmed(callback: CallbackQuery):
    payment_id = int(callback.data.split("_")[3])

    async with async_session() as session:
        payment = await session.get(RecurringPayment, payment_id)
        if not payment or payment.user_id != callback.from_user.id:
            await callback.answer("Не найдено.", show_alert=True)
            return
        await session.delete(payment)
        await session.commit()

        rows = await session.execute(
            select(RecurringPayment)
            .where(RecurringPayment.user_id == callback.from_user.id)
            .order_by(RecurringPayment.id)
        )
        payments = rows.scalars().all()

    await callback.answer("Удалено.")
    await callback.message.edit_text(
        "🔄 Регулярные платежи:" if payments else "У тебя нет регулярных платежей.\nНажми ➕ Добавить чтобы создать.",
        reply_markup=recurring_list_kb(payments),
    )


@router.callback_query(F.data == "rec_del_cancel")
async def rec_delete_cancel(callback: CallbackQuery):
    async with async_session() as session:
        rows = await session.execute(
            select(RecurringPayment)
            .where(RecurringPayment.user_id == callback.from_user.id)
            .order_by(RecurringPayment.id)
        )
        payments = rows.scalars().all()

    await callback.message.edit_text(
        "🔄 Регулярные платежи:" if payments else "У тебя нет регулярных платежей.\nНажми ➕ Добавить чтобы создать.",
        reply_markup=recurring_list_kb(payments),
    )
    await callback.answer()


# ---------- Info & Pause/Resume ----------

def _rec_info_text(payment: RecurringPayment) -> str:
    emoji = "📉" if payment.type == "expense" else "📈"
    period_label = "Ежемесячно" if payment.period == "monthly" else "Еженедельно"
    if payment.period == "monthly":
        day_label = f"{payment.day}-го числа"
    else:
        day_label = DAYS_RU[payment.day]
    status = "✅ Активен" if payment.is_active else "⏸ Приостановлен"
    next_label = "Следующее поступление" if payment.type == "income" else "Следующее списание"
    next_date = payment.next_run.strftime("%d.%m.%Y") if payment.is_active else "—"
    label = payment.description or payment.category
    return (
        f"{emoji} {label} — {payment.amount:,.0f}\n"
        f"🔁 {period_label}, {day_label}\n"
        f"⏭ {next_label}: {next_date}\n"
        f"Статус: {status}"
    )


@router.callback_query(F.data.startswith("rec_info_"))
async def rec_info(callback: CallbackQuery):
    payment_id = int(callback.data.split("_")[2])

    async with async_session() as session:
        payment = await session.get(RecurringPayment, payment_id)
        if not payment or payment.user_id != callback.from_user.id:
            await callback.answer("Не найдено.", show_alert=True)
            return

    await callback.message.edit_text(
        _rec_info_text(payment),
        reply_markup=rec_info_kb(payment.id, payment.is_active),
    )
    await callback.answer()


@router.callback_query(F.data.startswith("rec_toggle_"))
async def rec_toggle(callback: CallbackQuery):
    payment_id = int(callback.data.split("_")[2])

    async with async_session() as session:
        payment = await session.get(RecurringPayment, payment_id)
        if not payment or payment.user_id != callback.from_user.id:
            await callback.answer("Не найдено.", show_alert=True)
            return

        payment.is_active = not payment.is_active
        if payment.is_active:
            payment.next_run = compute_next_run(payment.period, payment.day)
        await session.commit()

    status_msg = "▶️ Возобновлён" if payment.is_active else "⏸ Приостановлен"
    await callback.answer(status_msg)
    await callback.message.edit_text(
        _rec_info_text(payment),
        reply_markup=rec_info_kb(payment.id, payment.is_active),
    )


@router.callback_query(F.data == "rec_list_back")
async def rec_list_back(callback: CallbackQuery):
    async with async_session() as session:
        rows = await session.execute(
            select(RecurringPayment)
            .where(RecurringPayment.user_id == callback.from_user.id)
            .order_by(RecurringPayment.id)
        )
        payments = rows.scalars().all()

    await callback.message.edit_text(
        "🔄 Регулярные платежи:" if payments else "У тебя нет регулярных платежей.\nНажми ➕ Добавить чтобы создать.",
        reply_markup=recurring_list_kb(payments),
    )
    await callback.answer()
