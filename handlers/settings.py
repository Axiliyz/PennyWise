from aiogram import Router, F
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import Message, CallbackQuery
from sqlalchemy import select, desc

from db.engine import async_session
from db.models import User, Transaction, SummarySettings, ReminderSettings, FamilyMember
from keyboards.main import (
    settings_kb, currency_kb,
    summary_settings_kb, summary_period_kb, summary_day_kb, summary_hour_kb,
    delete_last_preview_kb,
    reminder_settings_kb, reminder_hour_kb,
)
from services.limits import check_premium_feature, premium_only_message
from utils.helpers import format_amount

router = Router()


class LimitState(StatesGroup):
    waiting_for_limit = State()


def _settings_text(currency: str, user) -> str:
    has_limit = bool(user and user.monthly_limit)
    limit_str = format_amount(user.monthly_limit, currency) if has_limit else "не задан"
    return (
        "⚙️ <b>Настройки</b>\n\n"
        f"💱 Валюта: {currency}\n"
        f"💰 Лимит: {limit_str}/мес"
    )


@router.message(F.text == "⚙️ Настройки")
async def settings_menu(message: Message):
    async with async_session() as session:
        user = await session.get(User, message.from_user.id)
        currency = user.currency if user else "RUB"
        has_limit = bool(user and user.monthly_limit)
        fm = await session.execute(
            select(FamilyMember).where(FamilyMember.user_id == message.from_user.id)
        )
        in_family = fm.scalar_one_or_none() is not None

    await message.answer(_settings_text(currency, user), reply_markup=settings_kb(currency, has_limit, in_family), parse_mode="HTML")


@router.callback_query(F.data == "set_currency")
async def set_currency(callback: CallbackQuery):
    await callback.message.edit_text("Выберите валюту:", reply_markup=currency_kb())
    await callback.answer()


@router.callback_query(F.data.startswith("currency_"))
async def currency_selected(callback: CallbackQuery):
    currency = callback.data.removeprefix("currency_")
    async with async_session() as session:
        user = await session.get(User, callback.from_user.id)
        if user:
            user.currency = currency
            has_limit = bool(user.monthly_limit)
            await session.commit()
        else:
            has_limit = False
        fm = await session.execute(
            select(FamilyMember).where(FamilyMember.user_id == callback.from_user.id)
        )
        in_family = fm.scalar_one_or_none() is not None

    await callback.message.edit_text(
        f"✅ Валюта изменена на {currency}\n\n⚙️ Настройки:",
        reply_markup=settings_kb(currency, has_limit, in_family),
    )
    await callback.answer()


@router.callback_query(F.data == "set_limit")
async def set_limit_start(callback: CallbackQuery, state: FSMContext):
    await callback.message.answer("Введите месячный лимит расходов (число):")
    await state.set_state(LimitState.waiting_for_limit)
    await callback.answer()


@router.message(LimitState.waiting_for_limit)
async def set_limit_value(message: Message, state: FSMContext):
    try:
        limit = float(message.text.replace(" ", "").replace(",", "."))
        if limit <= 0:
            raise ValueError
    except ValueError:
        await message.answer("Введите положительное число.")
        return

    async with async_session() as session:
        user = await session.get(User, message.from_user.id)
        if user:
            user.monthly_limit = limit
            await session.commit()
            currency = user.currency
        else:
            currency = "RUB"

    await state.clear()
    await message.answer(f"✅ Лимит установлен: {format_amount(limit, currency)} в месяц")


async def _get_or_create_summary(session, user_id: int) -> SummarySettings:
    s = await session.get(SummarySettings, user_id)
    if not s:
        s = SummarySettings(user_id=user_id)
        session.add(s)
        await session.flush()
    return s


@router.callback_query(F.data == "summary_settings")
async def summary_settings_menu(callback: CallbackQuery):
    if not await check_premium_feature(callback.from_user.id):
        await callback.message.answer(premium_only_message("Автосводка"))
        await callback.answer()
        return
    async with async_session() as session:
        s = await _get_or_create_summary(session, callback.from_user.id)
        await session.commit()

    await callback.message.edit_text(
        "📬 Автосводка\n\nБот будет сам присылать сводку расходов и доходов.",
        reply_markup=summary_settings_kb(s.enabled, s.period, s.day, s.hour),
    )
    await callback.answer()


@router.callback_query(F.data == "sum_toggle")
async def sum_toggle(callback: CallbackQuery):
    async with async_session() as session:
        s = await _get_or_create_summary(session, callback.from_user.id)
        s.enabled = not s.enabled
        await session.commit()

    await callback.message.edit_reply_markup(
        reply_markup=summary_settings_kb(s.enabled, s.period, s.day, s.hour)
    )
    await callback.answer("Включено" if s.enabled else "Выключено")


@router.callback_query(F.data == "sum_period")
async def sum_period_menu(callback: CallbackQuery):
    await callback.message.edit_reply_markup(reply_markup=summary_period_kb())
    await callback.answer()


@router.callback_query(F.data.startswith("sum_set_period_"))
async def sum_set_period(callback: CallbackQuery):
    period = callback.data.split("_")[3]
    async with async_session() as session:
        s = await _get_or_create_summary(session, callback.from_user.id)
        s.period = period
        s.day = 0  # сброс дня при смене периода
        await session.commit()

    await callback.message.edit_reply_markup(
        reply_markup=summary_settings_kb(s.enabled, s.period, s.day, s.hour)
    )
    await callback.answer()


@router.callback_query(F.data == "sum_day")
async def sum_day_menu(callback: CallbackQuery):
    async with async_session() as session:
        s = await _get_or_create_summary(session, callback.from_user.id)

    await callback.message.edit_reply_markup(reply_markup=summary_day_kb(s.period))
    await callback.answer()


@router.callback_query(F.data.startswith("sum_set_day_"))
async def sum_set_day(callback: CallbackQuery):
    day = int(callback.data.split("_")[3])
    async with async_session() as session:
        s = await _get_or_create_summary(session, callback.from_user.id)
        s.day = day
        await session.commit()

    await callback.message.edit_reply_markup(
        reply_markup=summary_settings_kb(s.enabled, s.period, s.day, s.hour)
    )
    await callback.answer()


@router.callback_query(F.data == "sum_hour")
async def sum_hour_menu(callback: CallbackQuery):
    await callback.message.edit_reply_markup(reply_markup=summary_hour_kb())
    await callback.answer()


@router.callback_query(F.data.startswith("sum_set_hour_"))
async def sum_set_hour(callback: CallbackQuery):
    hour = int(callback.data.split("_")[3])
    async with async_session() as session:
        s = await _get_or_create_summary(session, callback.from_user.id)
        s.hour = hour
        await session.commit()

    await callback.message.edit_reply_markup(
        reply_markup=summary_settings_kb(s.enabled, s.period, s.day, s.hour)
    )
    await callback.answer()


# ---------- Reminder settings ----------

async def _get_or_create_reminder(session, user_id: int) -> "ReminderSettings":
    r = await session.get(ReminderSettings, user_id)
    if not r:
        r = ReminderSettings(user_id=user_id)
        session.add(r)
        await session.flush()
    return r


@router.callback_query(F.data == "reminder_settings")
async def reminder_settings_menu(callback: CallbackQuery):
    async with async_session() as session:
        r = await _get_or_create_reminder(session, callback.from_user.id)
        await session.commit()

    await callback.message.edit_text(
        "🔔 Напоминания\n\n"
        "Бот напомнит вечером, если вы сегодня не записали ни одной траты.",
        reply_markup=reminder_settings_kb(r.enabled, r.hour),
    )
    await callback.answer()


@router.callback_query(F.data == "rem_toggle")
async def rem_toggle(callback: CallbackQuery):
    async with async_session() as session:
        r = await _get_or_create_reminder(session, callback.from_user.id)
        r.enabled = not r.enabled
        await session.commit()

    await callback.message.edit_reply_markup(
        reply_markup=reminder_settings_kb(r.enabled, r.hour)
    )
    await callback.answer("Включено" if r.enabled else "Выключено")


@router.callback_query(F.data == "rem_hour")
async def rem_hour_menu(callback: CallbackQuery):
    await callback.message.edit_reply_markup(reply_markup=reminder_hour_kb())
    await callback.answer()


@router.callback_query(F.data.startswith("rem_set_hour_"))
async def rem_set_hour(callback: CallbackQuery):
    hour = int(callback.data.split("_")[3])
    async with async_session() as session:
        r = await _get_or_create_reminder(session, callback.from_user.id)
        r.hour = hour
        await session.commit()

    await callback.message.edit_reply_markup(
        reply_markup=reminder_settings_kb(r.enabled, r.hour)
    )
    await callback.answer()


# ---------- Delete last ----------

@router.callback_query(F.data == "delete_last")
async def delete_last(callback: CallbackQuery):
    async with async_session() as session:
        result = await session.execute(
            select(Transaction)
            .where(Transaction.user_id == callback.from_user.id)
            .order_by(desc(Transaction.created_at))
            .limit(1)
        )
        txn = result.scalar_one_or_none()

        if not txn:
            await callback.message.edit_text("Нет записей для удаления.")
            await callback.answer()
            return

        user = await session.get(User, callback.from_user.id)
        currency = user.currency if user else "RUB"

    emoji = "📉" if txn.type == "expense" else "📈"
    date = txn.created_at.strftime("%d.%m %H:%M")
    desc = f" · {txn.description}" if txn.description else ""
    preview = f"{emoji} {txn.category} — {format_amount(txn.amount, currency)}{desc} ({date})"

    await callback.message.edit_text(
        f"Удалить последнюю запись?\n\n{preview}",
        reply_markup=delete_last_preview_kb(txn.id),
    )
    await callback.answer()


@router.callback_query(F.data.startswith("del_last_yes_"))
async def delete_last_confirmed(callback: CallbackQuery):
    txn_id = int(callback.data.split("_")[3])

    async with async_session() as session:
        txn = await session.get(Transaction, txn_id)
        if not txn or txn.user_id != callback.from_user.id:
            await callback.answer("Запись не найдена.", show_alert=True)
            return

        user = await session.get(User, callback.from_user.id)
        currency = user.currency if user else "RUB"
        emoji = "📉" if txn.type == "expense" else "📈"
        desc = f" · {txn.description}" if txn.description else ""
        text = f"🗑 Удалено: {emoji} {txn.category} — {format_amount(txn.amount, currency)}{desc}"

        await session.delete(txn)
        await session.commit()

    await callback.message.edit_text(text)
    await callback.answer("Удалено.")


@router.callback_query(F.data == "settings_back")
async def settings_back(callback: CallbackQuery):
    async with async_session() as session:
        user = await session.get(User, callback.from_user.id)
        currency = user.currency if user else "RUB"
        has_limit = bool(user and user.monthly_limit)
        fm = await session.execute(
            select(FamilyMember).where(FamilyMember.user_id == callback.from_user.id)
        )
        in_family = fm.scalar_one_or_none() is not None

    await callback.message.edit_text(_settings_text(currency, user), reply_markup=settings_kb(currency, has_limit, in_family), parse_mode="HTML")
    await callback.answer()
