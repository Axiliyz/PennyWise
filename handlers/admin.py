from datetime import datetime, timedelta

from aiogram import Router
from aiogram.filters import Command
from aiogram.types import Message
from sqlalchemy import func, select

from config import ADMIN_ID
from db.engine import async_session
from db.models import Transaction, User

router = Router()


@router.message(Command("mystats"))
async def admin_stats(message: Message):
    if message.from_user.id != ADMIN_ID:
        return

    async with async_session() as session:
        now = datetime.now()
        today = now.replace(hour=0, minute=0, second=0, microsecond=0)
        week_ago = today - timedelta(days=7)
        month_ago = today - timedelta(days=30)

        total = (await session.execute(select(func.count()).select_from(User))).scalar()
        today_new = (
            await session.execute(select(func.count()).select_from(User).where(User.created_at >= today))
        ).scalar()
        week_new = (
            await session.execute(select(func.count()).select_from(User).where(User.created_at >= week_ago))
        ).scalar()
        month_new = (
            await session.execute(select(func.count()).select_from(User).where(User.created_at >= month_ago))
        ).scalar()
        total_txn = (await session.execute(select(func.count()).select_from(Transaction))).scalar()

    await message.answer(
        f"📊 <b>Статистика PennyWise</b>\n\n"
        f"👥 Пользователей всего: <b>{total}</b>\n"
        f"  • Сегодня: +{today_new}\n"
        f"  • За 7 дней: +{week_new}\n"
        f"  • За 30 дней: +{month_new}\n\n"
        f"💸 Транзакций всего: <b>{total_txn}</b>",
        parse_mode="HTML",
    )
