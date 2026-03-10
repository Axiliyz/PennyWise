from datetime import datetime, timedelta

from aiogram import Router, F
from aiogram.types import Message, CallbackQuery, BufferedInputFile
from sqlalchemy import select, func

from db.engine import async_session
from db.models import User, Transaction
from keyboards.main import stats_period_kb
from services.charts import generate_pie_chart, generate_trend_chart
from utils.helpers import format_amount

router = Router()


@router.message(F.text == "📊 Статистика")
async def stats_menu(message: Message):
    await message.answer("Выберите период:", reply_markup=stats_period_kb())


@router.callback_query(F.data == "stats_trend")
async def stats_trend_callback(callback: CallbackQuery):
    now = datetime.now()
    start = (now - timedelta(days=29)).replace(hour=0, minute=0, second=0, microsecond=0)

    async with async_session() as session:
        user = await session.get(User, callback.from_user.id)
        currency = user.currency if user else "RUB"

        expense_rows = await session.execute(
            select(func.date(Transaction.created_at), func.sum(Transaction.amount))
            .where(
                Transaction.user_id == callback.from_user.id,
                Transaction.type == "expense",
                Transaction.created_at >= start,
            )
            .group_by(func.date(Transaction.created_at))
        )
        expense_by_day = {str(row[0]): row[1] for row in expense_rows.all()}

        income_rows = await session.execute(
            select(func.date(Transaction.created_at), func.sum(Transaction.amount))
            .where(
                Transaction.user_id == callback.from_user.id,
                Transaction.type == "income",
                Transaction.created_at >= start,
            )
            .group_by(func.date(Transaction.created_at))
        )
        income_by_day = {str(row[0]): row[1] for row in income_rows.all()}

    await callback.answer()

    if not expense_by_day and not income_by_day:
        await callback.message.answer("За последние 30 дней транзакций нет.")
        return

    days = [(start + timedelta(days=i)).strftime("%Y-%m-%d") for i in range(30)]
    expenses = [expense_by_day.get(d, 0.0) for d in days]
    incomes = [income_by_day.get(d, 0.0) for d in days]

    total_exp = sum(expenses)
    total_inc = sum(incomes)
    balance = total_inc - total_exp
    balance_emoji = "📈" if balance >= 0 else "📉"

    caption = (
        f"📈 Тренд за последние 30 дней\n\n"
        f"📉 Расходы: {format_amount(total_exp, currency)}\n"
        f"📈 Доходы: {format_amount(total_inc, currency)}\n"
        f"{balance_emoji} Баланс: {format_amount(balance, currency)}"
    )

    chart = generate_trend_chart(days, expenses, incomes, currency)
    await callback.message.answer_photo(
        photo=BufferedInputFile(chart.read(), filename="trend.png"),
        caption=caption,
    )


@router.callback_query(F.data.startswith("stats_"))
async def stats_callback(callback: CallbackQuery):
    period = callback.data.split("_")[1]

    now = datetime.now()
    if period == "day":
        start = now.replace(hour=0, minute=0, second=0, microsecond=0)
        label = "сегодня"
    elif period == "week":
        start = now - timedelta(days=now.weekday())
        start = start.replace(hour=0, minute=0, second=0, microsecond=0)
        label = "неделю"
    else:
        start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        label = "месяц"

    async with async_session() as session:
        user = await session.get(User, callback.from_user.id)
        currency = user.currency if user else "RUB"

        expense_rows = await session.execute(
            select(Transaction.category, func.sum(Transaction.amount))
            .where(
                Transaction.user_id == callback.from_user.id,
                Transaction.type == "expense",
                Transaction.created_at >= start,
            )
            .group_by(Transaction.category)
        )
        category_totals = {row[0]: row[1] for row in expense_rows.all()}

        income_rows = await session.execute(
            select(Transaction.category, func.sum(Transaction.amount))
            .where(
                Transaction.user_id == callback.from_user.id,
                Transaction.type == "income",
                Transaction.created_at >= start,
            )
            .group_by(Transaction.category)
        )
        income_totals = {row[0]: row[1] for row in income_rows.all()}
        total_income = sum(income_totals.values())

    await callback.answer()

    total_expense = sum(category_totals.values())
    balance = total_income - total_expense

    if not category_totals and not total_income:
        await callback.message.answer(f"За {label} транзакций нет.")
        return

    balance_emoji = "📈" if balance >= 0 else "📉"

    summary = (
        f"📊 Статистика за {label}\n\n"
        f"📉 Расходы: {format_amount(total_expense, currency)}\n"
        f"📈 Доходы: {format_amount(total_income, currency)}\n"
        f"{balance_emoji} Баланс: {format_amount(balance, currency)}"
    )

    if category_totals:
        top_cat = max(category_totals, key=category_totals.get)
        summary += f"\n\n🏆 Топ расход: {top_cat} — {format_amount(category_totals[top_cat], currency)}"

    if category_totals:
        chart_buf = generate_pie_chart(category_totals, label, title_prefix="Расходы")
        await callback.message.answer_photo(
            photo=BufferedInputFile(chart_buf.read(), filename="expenses.png"),
            caption=summary,
        )
    else:
        await callback.message.answer(summary)

    if income_totals:
        income_chart = generate_pie_chart(income_totals, label, title_prefix="Доходы")
        await callback.message.answer_photo(
            photo=BufferedInputFile(income_chart.read(), filename="income.png"),
            caption="📈 Разбивка доходов",
        )
