from aiogram import F, Router
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import (
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
)
from sqlalchemy import select

from db.engine import async_session
from db.models import UserCategory
from utils.helpers import seed_default_categories

router = Router()


class CategoryForm(StatesGroup):
    waiting_type = State()
    waiting_name = State()


def categories_kb(income_cats: list, expense_cats: list) -> InlineKeyboardMarkup:
    rows = []

    rows.append([InlineKeyboardButton(text="── 📈 Доходы ──", callback_data="cat_ignore")])
    for c in income_cats:
        rows.append(
            [
                InlineKeyboardButton(text=c.name, callback_data="cat_ignore"),
                InlineKeyboardButton(text="🗑", callback_data=f"cat_del_{c.id}"),
            ]
        )

    rows.append([InlineKeyboardButton(text="── 📉 Расходы ──", callback_data="cat_ignore")])
    for c in expense_cats:
        rows.append(
            [
                InlineKeyboardButton(text=c.name, callback_data="cat_ignore"),
                InlineKeyboardButton(text="🗑", callback_data=f"cat_del_{c.id}"),
            ]
        )

    rows.append([InlineKeyboardButton(text="➕ Добавить категорию", callback_data="cat_add")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def type_select_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="📈 Доход", callback_data="cat_type_income"),
                InlineKeyboardButton(text="📉 Расход", callback_data="cat_type_expense"),
            ]
        ]
    )


async def _load_and_show(target, user_id: int):
    """Send or edit category list. target — Message or CallbackQuery.message."""
    async with async_session() as session:
        result = await session.execute(
            select(UserCategory).where(UserCategory.user_id == user_id).order_by(UserCategory.type, UserCategory.name)
        )
        cats = result.scalars().all()

        # First-ever open for users who existed before this feature
        if not cats:
            await seed_default_categories(user_id, session)
            await session.commit()
            result = await session.execute(
                select(UserCategory)
                .where(UserCategory.user_id == user_id)
                .order_by(UserCategory.type, UserCategory.name)
            )
            cats = result.scalars().all()

    income_cats = [c for c in cats if c.type == "income"]
    expense_cats = [c for c in cats if c.type == "expense"]

    text = "🏷 Мои категории\n\nВсе категории — и стандартные, и твои — здесь. Можешь удалять и добавлять любые."
    kb = categories_kb(income_cats, expense_cats)

    if isinstance(target, Message):
        await target.answer(text, reply_markup=kb)
    else:
        await target.edit_text(text, reply_markup=kb)


@router.callback_query(F.data == "open_categories")
async def open_categories(callback: CallbackQuery, state: FSMContext):
    await state.clear()
    await _load_and_show(callback.message, callback.from_user.id)
    await callback.answer()


@router.callback_query(F.data == "cat_ignore")
async def cat_ignore(callback: CallbackQuery):
    await callback.answer()


@router.callback_query(F.data == "cat_add")
async def cat_add_start(callback: CallbackQuery, state: FSMContext):
    await callback.message.edit_text(
        "Выбери тип новой категории:",
        reply_markup=type_select_kb(),
    )
    await state.set_state(CategoryForm.waiting_type)
    await callback.answer()


@router.callback_query(CategoryForm.waiting_type, F.data.startswith("cat_type_"))
async def cat_got_type(callback: CallbackQuery, state: FSMContext):
    cat_type = callback.data.split("_")[2]  # income / expense
    await state.update_data(cat_type=cat_type)
    label = "дохода" if cat_type == "income" else "расхода"
    await callback.message.edit_text(f"Введи название категории {label}:")
    await state.set_state(CategoryForm.waiting_name)
    await callback.answer()


@router.message(CategoryForm.waiting_name)
async def cat_got_name(message: Message, state: FSMContext):
    name = message.text.strip()[:32]
    data = await state.get_data()
    cat_type = data["cat_type"]

    async with async_session() as session:
        existing = await session.execute(
            select(UserCategory).where(
                UserCategory.user_id == message.from_user.id,
                UserCategory.name == name,
            )
        )
        if existing.scalar():
            await message.answer(f"Категория «{name}» уже существует. Введи другое название:")
            return

        session.add(
            UserCategory(
                user_id=message.from_user.id,
                name=name,
                type=cat_type,
            )
        )
        await session.commit()

    await state.clear()
    await message.answer(f"✅ Категория «{name}» добавлена!")
    await _load_and_show(message, message.from_user.id)


@router.callback_query(F.data.startswith("cat_del_"))
async def cat_delete(callback: CallbackQuery):
    cat_id = int(callback.data.split("_")[2])

    async with async_session() as session:
        cat = await session.get(UserCategory, cat_id)
        if not cat or cat.user_id != callback.from_user.id:
            await callback.answer("Категория не найдена.", show_alert=True)
            return
        await session.delete(cat)
        await session.commit()

    await callback.answer("Удалено.")
    await _load_and_show(callback.message, callback.from_user.id)
