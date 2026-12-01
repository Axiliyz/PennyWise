from datetime import datetime

from aiogram import Router
from aiogram.filters import CommandObject, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.types import Message
from sqlalchemy import func, select

from db.engine import async_session
from db.models import Transaction, User
from keyboards.main import main_menu_kb
from utils.helpers import ensure_default_categories, family_txn_filter, format_amount, seed_default_categories

router = Router()


@router.message(CommandStart())
async def cmd_start(message: Message, state: FSMContext, command: CommandObject):
    await state.clear()

    # Handle deep link: /start join_XXXX
    if command.args and command.args.startswith("join_"):
        code = command.args[5:]
        if code:
            # Ensure user exists before joining family
            async with async_session() as session:
                user = await session.get(User, message.from_user.id)
                if not user:
                    user = User(id=message.from_user.id, username=message.from_user.username)
                    session.add(user)
                    await session.flush()
                    await seed_default_categories(user.id, session)
                    await session.commit()
            from handlers.family import handle_join_deeplink

            await handle_join_deeplink(message, code)
            return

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
            txn_filter = await family_txn_filter(user.id, session)

            exp_q = await session.execute(
                select(func.coalesce(func.sum(Transaction.amount), 0)).where(
                    txn_filter,
                    Transaction.type == "expense",
                    Transaction.created_at >= today_start,
                )
            )
            today_expense = exp_q.scalar()

            inc_q = await session.execute(
                select(func.coalesce(func.sum(Transaction.amount), 0)).where(
                    txn_filter,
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
