from datetime import datetime, timedelta

from aiogram import Router, F
from aiogram.types import Message, CallbackQuery, BufferedInputFile
from sqlalchemy import select, func

from db.engine import async_session
from db.models import User, Transaction, CategoryBudget
from keyboards.main import stats_period_kb, compare_period_kb
from services.charts import generate_pie_chart, generate_trend_chart, generate_comparison_chart
from utils.helpers import format_amount, get_family_ids, family_txn_filter

router = Router()


def _mode_hint(in_family: bool, family_mode: bool) -> str:
    if not in_family:
        return ""
    return "\n👁 Режим: " + ("👨‍👩‍👧 группа" if family_mode else "👤 личное")


async def _toggle_family_mode(user_id: int) -> bool:
    """Flip user.family_mode and return new value."""
    async with async_session() as session:
        user = await session.get(User, user_id)
        if not user:
            return True
        user.family_mode = not user.family_mode
        await session.commit()
        return user.family_mode


async def _budget_bars(user_id: int, category_totals: dict[str, float], currency: str, family_mode: bool = True) -> str:
    """Build text progress bars for categories that have budgets."""
    async with async_session() as session:
        all_family_ids = await get_family_ids(user_id, session, family_mode=True)
        in_family = len(all_family_ids) > 1

        if in_family and family_mode:
            search_ids, is_fam = all_family_ids, True
        else:
            search_ids, is_fam = [user_id], False

        result = await session.execute(
            select(CategoryBudget).where(
                CategoryBudget.user_id.in_(search_ids),
                CategoryBudget.is_family == is_fam,
            )
        )
        budgets = result.scalars().all()

    if not budgets:
        return ""

    lines = ["\n\n📊 Бюджеты:"]
    for b in sorted(budgets, key=lambda x: x.category):
        spent = category_totals.get(b.category, 0)
        limit = b.monthly_limit
        pct = spent / limit * 100 if limit else 0
        filled = min(int(pct / 10), 10)
        bar = "▓" * filled + "░" * (10 - filled)

        if pct >= 100:
            icon = "🔴"
        elif pct >= 80:
            icon = "🟡"
        else:
            icon = "🟢"

        lines.append(
            f"{icon} {b.category}: {bar} {int(spent)}/{int(limit)} {format_amount(0, currency).split()[-1]}"
        )

    return "\n".join(lines)


@router.message(F.text == "📊 Статистика")
async def stats_menu(message: Message):
    async with async_session() as session:
        user = await session.get(User, message.from_user.id)
        all_family_ids = await get_family_ids(message.from_user.id, session, family_mode=True)
        in_family = len(all_family_ids) > 1
        fm = user.family_mode if user else True
    await message.answer(
        "Выберите период:" + (_mode_hint(in_family, fm)),
        reply_markup=stats_period_kb(in_family, fm),
    )


@router.callback_query(F.data == "stats_trend")
async def stats_trend_callback(callback: CallbackQuery):
    now = datetime.now()
    start = (now - timedelta(days=29)).replace(hour=0, minute=0, second=0, microsecond=0)

    async with async_session() as session:
        user = await session.get(User, callback.from_user.id)
        currency = user.currency if user else "RUB"
        fm = user.family_mode if user else True
        txn_filter = await family_txn_filter(callback.from_user.id, session, family_mode=fm)

        expense_rows = await session.execute(
            select(func.date(Transaction.created_at), func.sum(Transaction.amount))
            .where(
                txn_filter,
                Transaction.type == "expense",
                Transaction.created_at >= start,
            )
            .group_by(func.date(Transaction.created_at))
        )
        expense_by_day = {str(row[0]): row[1] for row in expense_rows.all()}

        income_rows = await session.execute(
            select(func.date(Transaction.created_at), func.sum(Transaction.amount))
            .where(
                txn_filter,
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


@router.callback_query(F.data == "stats_compare")
async def stats_compare_menu(callback: CallbackQuery):
    await callback.message.edit_text(
        "📊 Сравнение периодов\n\nВыберите, что сравнить:",
        reply_markup=compare_period_kb(),
    )
    await callback.answer()


@router.callback_query(F.data.startswith("compare_"))
async def stats_compare_callback(callback: CallbackQuery):
    period = callback.data.split("_")[1]  # week or month

    now = datetime.now()
    if period == "week":
        cur_start = now - timedelta(days=now.weekday())
        cur_start = cur_start.replace(hour=0, minute=0, second=0, microsecond=0)
        prev_start = cur_start - timedelta(days=7)
        prev_end = cur_start
        cur_label = "Эта неделя"
        prev_label = "Прошлая неделя"
        period_name = "неделям"
    else:
        cur_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        if cur_start.month == 1:
            prev_start = cur_start.replace(year=cur_start.year - 1, month=12)
        else:
            prev_start = cur_start.replace(month=cur_start.month - 1)
        prev_end = cur_start
        cur_label = "Этот месяц"
        prev_label = "Прошлый месяц"
        period_name = "месяцам"

    async with async_session() as session:
        user = await session.get(User, callback.from_user.id)
        currency = user.currency if user else "RUB"
        fm = user.family_mode if user else True
        txn_filter = await family_txn_filter(callback.from_user.id, session, family_mode=fm)

        # Current period expenses by category
        rows = await session.execute(
            select(Transaction.category, func.sum(Transaction.amount))
            .where(
                txn_filter,
                Transaction.type == "expense",
                Transaction.created_at >= cur_start,
            )
            .group_by(Transaction.category)
        )
        cur_totals = {r[0]: r[1] for r in rows.all()}

        # Previous period expenses by category
        rows = await session.execute(
            select(Transaction.category, func.sum(Transaction.amount))
            .where(
                txn_filter,
                Transaction.type == "expense",
                Transaction.created_at >= prev_start,
                Transaction.created_at < prev_end,
            )
            .group_by(Transaction.category)
        )
        prev_totals = {r[0]: r[1] for r in rows.all()}

    await callback.answer()

    if not cur_totals and not prev_totals:
        await callback.message.answer("Нет данных для сравнения.")
        return

    total_cur = sum(cur_totals.values())
    total_prev = sum(prev_totals.values())

    # Build text summary
    if total_prev > 0:
        change_pct = (total_cur - total_prev) / total_prev * 100
        change_icon = "📈" if change_pct > 0 else "📉" if change_pct < 0 else "➡️"
        change_text = f"{change_icon} Изменение: {change_pct:+.1f}%"
    elif total_cur > 0:
        change_text = "📈 В прошлом периоде расходов не было"
    else:
        change_text = "➡️ Нет расходов в обоих периодах"

    caption = (
        f"📊 Сравнение по {period_name}\n\n"
        f"▪️ {prev_label}: {format_amount(total_prev, currency)}\n"
        f"▪️ {cur_label}: {format_amount(total_cur, currency)}\n"
        f"{change_text}"
    )

    # Top changes by category
    all_cats = set(cur_totals) | set(prev_totals)
    deltas = []
    for cat in all_cats:
        cur_v = cur_totals.get(cat, 0)
        prev_v = prev_totals.get(cat, 0)
        diff = cur_v - prev_v
        if diff != 0:
            deltas.append((cat, diff, cur_v, prev_v))

    if deltas:
        deltas.sort(key=lambda x: abs(x[1]), reverse=True)
        lines = ["\n\n🔍 Топ изменений:"]
        for cat, diff, cur_v, prev_v in deltas[:5]:
            icon = "🔺" if diff > 0 else "🔻"
            lines.append(f"{icon} {cat}: {format_amount(abs(diff), currency)} "
                         f"({format_amount(prev_v, currency)} → {format_amount(cur_v, currency)})")
        caption += "\n".join(lines)

    chart = generate_comparison_chart(cur_totals, prev_totals, cur_label, prev_label, currency)
    await callback.message.answer_photo(
        photo=BufferedInputFile(chart.read(), filename="comparison.png"),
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
        fm = user.family_mode if user else True
        txn_filter = await family_txn_filter(callback.from_user.id, session, family_mode=fm)

        expense_rows = await session.execute(
            select(Transaction.category, func.sum(Transaction.amount))
            .where(
                txn_filter,
                Transaction.type == "expense",
                Transaction.created_at >= start,
            )
            .group_by(Transaction.category)
        )
        category_totals = {row[0]: row[1] for row in expense_rows.all()}

        income_rows = await session.execute(
            select(Transaction.category, func.sum(Transaction.amount))
            .where(
                txn_filter,
                Transaction.type == "income",
                Transaction.created_at >= start,
            )
            .group_by(Transaction.category)
        )
        income_totals = {row[0]: row[1] for row in income_rows.all()}
        total_income = sum(income_totals.values())

        all_family_ids = await get_family_ids(callback.from_user.id, session, family_mode=True)
        in_family = len(all_family_ids) > 1

    await callback.answer()

    total_expense = sum(category_totals.values())
    balance = total_income - total_expense

    if not category_totals and not total_income:
        await callback.message.answer(f"За {label} транзакций нет.")
        return

    balance_emoji = "📈" if balance >= 0 else "📉"
    mode_label = _mode_hint(in_family, fm)

    summary = (
        f"📊 Статистика за {label}{mode_label}\n\n"
        f"📉 Расходы: {format_amount(total_expense, currency)}\n"
        f"📈 Доходы: {format_amount(total_income, currency)}\n"
        f"{balance_emoji} Баланс: {format_amount(balance, currency)}"
    )

    if category_totals:
        top_cat = max(category_totals, key=category_totals.get)
        summary += f"\n\n🏆 Топ расход: {top_cat} — {format_amount(category_totals[top_cat], currency)}"

    # Budget bars use monthly totals (budgets are always monthly)
    month_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    if period == "month":
        month_totals = category_totals
    else:
        async with async_session() as session:
            txn_filter2 = await family_txn_filter(callback.from_user.id, session, family_mode=fm)
            rows = await session.execute(
                select(Transaction.category, func.sum(Transaction.amount))
                .where(
                    txn_filter2,
                    Transaction.type == "expense",
                    Transaction.created_at >= month_start,
                )
                .group_by(Transaction.category)
            )
            month_totals = {row[0]: row[1] for row in rows.all()}

    budget_text = await _budget_bars(callback.from_user.id, month_totals, currency, family_mode=fm)
    summary += budget_text

    if category_totals:
        chart_buf = generate_pie_chart(category_totals, label, title_prefix="Расходы", currency=currency)
        await callback.message.answer_photo(
            photo=BufferedInputFile(chart_buf.read(), filename="expenses.png"),
            caption=summary,
        )
    else:
        await callback.message.answer(summary)

    if income_totals:
        income_chart = generate_pie_chart(income_totals, label, title_prefix="Доходы", currency=currency)
        await callback.message.answer_photo(
            photo=BufferedInputFile(income_chart.read(), filename="income.png"),
            caption="📈 Разбивка доходов",
        )


@router.callback_query(F.data == "fm_toggle_stats")
async def fm_toggle_stats(callback: CallbackQuery):
    new_mode = await _toggle_family_mode(callback.from_user.id)
    async with async_session() as session:
        all_family_ids = await get_family_ids(callback.from_user.id, session, family_mode=True)
        in_family = len(all_family_ids) > 1
    label = "👨‍👩‍👧 группа" if new_mode else "👤 личное"
    await callback.answer(f"Режим: {label}")
    await callback.message.edit_text(
        "Выберите период:" + _mode_hint(in_family, new_mode),
        reply_markup=stats_period_kb(in_family, new_mode),
    )
