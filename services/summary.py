import io
from datetime import datetime, timedelta

from sqlalchemy import select, func

from db.engine import async_session
from db.models import User, Transaction
from services.charts import generate_pie_chart
from utils.helpers import format_amount, family_txn_filter


async def generate_summary(user_id: int, period: str) -> tuple[str, io.BytesIO | None]:
    now = datetime.now()

    if period == "weekly":
        start = (now - timedelta(days=7)).replace(hour=0, minute=0, second=0, microsecond=0)
        period_label = f"{start.strftime('%d.%m')} — {now.strftime('%d.%m')}"
        title = f"📊 Сводка за неделю ({period_label})"
    else:
        start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        period_label = now.strftime("%B")
        title = f"📊 Сводка за {period_label}"

    async with async_session() as session:
        user = await session.get(User, user_id)
        currency = user.currency if user else "RUB"
        fm = user.family_mode if user else True

        txn_filter = await family_txn_filter(user_id, session, family_mode=fm)

        expense_rows = await session.execute(
            select(Transaction.category, func.sum(Transaction.amount))
            .where(
                txn_filter,
                Transaction.type == "expense",
                Transaction.created_at >= start,
            )
            .group_by(Transaction.category)
        )
        expense_totals = {row[0]: row[1] for row in expense_rows.all()}

        income_q = await session.execute(
            select(func.coalesce(func.sum(Transaction.amount), 0)).where(
                txn_filter,
                Transaction.type == "income",
                Transaction.created_at >= start,
            )
        )
        total_income = income_q.scalar()

    total_expense = sum(expense_totals.values())
    balance = total_income - total_expense
    balance_emoji = "📈" if balance >= 0 else "📉"

    text = (
        f"{title}\n\n"
        f"📉 Расходы: {format_amount(total_expense, currency)}\n"
        f"📈 Доходы: {format_amount(total_income, currency)}\n"
        f"{balance_emoji} Баланс: {format_amount(balance, currency)}"
    )

    if expense_totals:
        top_cat = max(expense_totals, key=expense_totals.get)
        text += f"\n\n🏆 Больше всего потратил: {top_cat} — {format_amount(expense_totals[top_cat], currency)}"

    chart = None
    if expense_totals:
        chart = generate_pie_chart(expense_totals, period_label, title_prefix="Расходы")

    return text, chart
