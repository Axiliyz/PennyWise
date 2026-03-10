from datetime import datetime

from aiogram import Router
from aiogram.filters import CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.types import Message
from sqlalchemy import select, func

from db.engine import async_session
from db.models import User, Transaction
from keyboards.main import main_menu_kb
from utils.helpers import format_amount, seed_default_categories, ensure_default_categories

router = Router()


@router.message(CommandStart())
async def cmd_start(message: Message, state: FSMContext):
    await state.clear()
    async with async_session() as session:
        user = await session.get(User, message.from_user.id)
        is_new = user is None

        if is_new:
            user = User(
                id=message.from_user.id,
                username=message.from_user.username,
            )
            session.add(user)
            await session.flush()
            await seed_default_categories(user.id, session)
            await session.commit()
            currency = "RUB"
            today_expense = today_income = 0.0
        else:
            await ensure_default_categories(user.id, session)
            currency = user.currency or "RUB"
            today_start = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)

            exp_q = await session.execute(
                select(func.coalesce(func.sum(Transaction.amount), 0)).where(
                    Transaction.user_id == user.id,
                    Transaction.type == "expense",
                    Transaction.created_at >= today_start,
                )
            )
            today_expense = exp_q.scalar()

            inc_q = await session.execute(
                select(func.coalesce(func.sum(Transaction.amount), 0)).where(
                    Transaction.user_id == user.id,
                    Transaction.type == "income",
                    Transaction.created_at >= today_start,
                )
            )
            today_income = inc_q.scalar()

            await session.commit()

    if is_new:
        text = (
            "Привет! Я PennyWise — твой финансовый помощник.\n\n"
            "Просто напиши о трате или доходе, например:\n"
            "• «Купил кофе 300р»\n"
            "• «Такси до работы 600»\n"
            "• «Зарплата 80000»\n\n"
            "Я сам определю категорию и запишу!"
        )
    else:
        first = message.from_user.first_name or "снова"
        balance_emoji = "📈" if today_income >= today_expense else "📉"
        text = (
            f"С возвращением, {first}!\n\n"
            f"📊 Сегодня:\n"
            f"📉 Расходы: {format_amount(today_expense, currency)}\n"
            f"📈 Доходы: {format_amount(today_income, currency)}\n"
            f"{balance_emoji} Баланс: {format_amount(today_income - today_expense, currency)}\n\n"
            f"Пиши новые траты как обычно!"
        )

    await message.answer(text, reply_markup=main_menu_kb())
