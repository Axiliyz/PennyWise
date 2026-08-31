from datetime import datetime

from aiogram import Router, F
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, Message
from sqlalchemy import select, func

from db.engine import async_session
from db.models import User, Transaction, CategoryBudget, UserCategory
from keyboards.main import budget_list_kb, budget_cat_picker_kb, budget_detail_kb
from services.limits import check_premium_feature, premium_only_message
from utils.helpers import format_amount, get_family_ids, family_txn_filter

router = Router()


class BudgetState(StatesGroup):
    waiting_for_amount = State()
    editing_amount = State()


def _budget_params(user_id: int, all_family_ids: list[int], in_family: bool, fm: bool):
    """Return (search_user_ids, is_family_flag) for CategoryBudget queries."""
    if in_family and fm:
        return all_family_ids, True
    return [user_id], False


async def _get_budget_data(user_id: int):
    """Return (budgets_with_spent, expense_cats_without_budget, currency, in_family, family_mode)."""
    month_start = datetime.now().replace(day=1, hour=0, minute=0, second=0, microsecond=0)

    async with async_session() as session:
        user = await session.get(User, user_id)
        currency = user.currency if user else "RUB"
        fm = user.family_mode if user else True

        all_family_ids = await get_family_ids(user_id, session, family_mode=True)
        in_family = len(all_family_ids) > 1

        txn_filter = await family_txn_filter(user_id, session, family_mode=fm)
        search_ids, is_fam = _budget_params(user_id, all_family_ids, in_family, fm)

        # Category budgets filtered by mode
        result = await session.execute(
            select(CategoryBudget).where(
                CategoryBudget.user_id.in_(search_ids),
                CategoryBudget.is_family == is_fam,
            )
        )
        budgets = result.scalars().all()

        # All expense categories (always per-user)
        result = await session.execute(
            select(UserCategory.name).where(
                UserCategory.user_id == user_id,
                UserCategory.type == "expense",
            )
        )
        all_expense_cats = [r[0] for r in result.all()]

        # Spent per category this month
        result = await session.execute(
            select(Transaction.category, func.coalesce(func.sum(Transaction.amount), 0))
            .where(
                txn_filter,
                Transaction.type == "expense",
                Transaction.created_at >= month_start,
            )
            .group_by(Transaction.category)
        )
        spent_map = {row[0]: row[1] for row in result.all()}

    budget_cats = {b.category for b in budgets}
    cats_without_budget = [c for c in all_expense_cats if c not in budget_cats]

    budget_data = []
    for b in budgets:
        budget_data.append({
            "category": b.category,
            "limit": b.monthly_limit,
            "spent": spent_map.get(b.category, 0),
        })
    budget_data.sort(key=lambda x: x["category"])

    return budget_data, cats_without_budget, currency, in_family, fm


def _mode_text(in_family: bool, fm: bool) -> str:
    if not in_family:
        return ""
    return "\n👁 Режим: " + ("👨‍👩‍👧 группа" if fm else "👤 личное")


def _list_text(budgets, in_family, fm):
    text = f"📊 Бюджеты по категориям{_mode_text(in_family, fm)}\n\nЛимиты расходов на текущий месяц:"
    if not budgets:
        text += "\n\nПока нет бюджетов. Нажмите «Добавить» чтобы задать лимит."
    return text


# ---------- List ----------

@router.callback_query(F.data == "open_budgets")
async def open_budgets(callback: CallbackQuery, state: FSMContext):
    if not await check_premium_feature(callback.from_user.id):
        await callback.message.answer(premium_only_message("Бюджеты по категориям"))
        await callback.answer()
        return
    await state.clear()
    budgets, free_cats, currency, in_family, fm = await _get_budget_data(callback.from_user.id)

    if not budgets and not free_cats:
        await callback.message.edit_text(
            "У вас нет категорий расходов. Сначала добавьте категории в настройках."
        )
        await callback.answer()
        return

    await callback.message.edit_text(
        _list_text(budgets, in_family, fm),
        reply_markup=budget_list_kb(budgets, free_cats, in_family, fm),
    )
    await callback.answer()


@router.callback_query(F.data == "bdg_back")
async def bdg_back(callback: CallbackQuery, state: FSMContext):
    await state.clear()
    budgets, free_cats, currency, in_family, fm = await _get_budget_data(callback.from_user.id)
    await callback.message.edit_text(
        _list_text(budgets, in_family, fm),
        reply_markup=budget_list_kb(budgets, free_cats, in_family, fm),
    )
    await callback.answer()


# ---------- Add ----------

@router.callback_query(F.data == "bdg_add")
async def bdg_add_pick_cat(callback: CallbackQuery, state: FSMContext):
    _, free_cats, _, _, _ = await _get_budget_data(callback.from_user.id)
    if not free_cats:
        await callback.answer("Все категории уже имеют бюджет.", show_alert=True)
        return
    await callback.message.edit_text(
        "Выберите категорию для установки бюджета:",
        reply_markup=budget_cat_picker_kb(free_cats),
    )
    await callback.answer()


@router.callback_query(F.data.startswith("bdg_setcat_"))
async def bdg_setcat(callback: CallbackQuery, state: FSMContext):
    category = callback.data[len("bdg_setcat_"):]
    await state.set_state(BudgetState.waiting_for_amount)
    await state.update_data(budget_category=category)
    await callback.message.edit_text(
        f"💰 Введите месячный лимит для категории «{category}»:"
    )
    await callback.answer()


@router.message(BudgetState.waiting_for_amount, F.text)
async def bdg_set_amount(message: Message, state: FSMContext):
    try:
        limit = float(message.text.replace(" ", "").replace(",", "."))
        if limit <= 0:
            raise ValueError
    except ValueError:
        await message.answer("Введите положительное число.")
        return

    data = await state.get_data()
    category = data["budget_category"]

    async with async_session() as session:
        user = await session.get(User, message.from_user.id)
        currency = user.currency if user else "RUB"
        fm = user.family_mode if user else True

        all_family_ids = await get_family_ids(message.from_user.id, session, family_mode=True)
        in_family = len(all_family_ids) > 1
        search_ids, is_fam = _budget_params(message.from_user.id, all_family_ids, in_family, fm)

        # Check if already exists (race condition guard)
        result = await session.execute(
            select(CategoryBudget).where(
                CategoryBudget.user_id.in_(search_ids),
                CategoryBudget.category == category,
                CategoryBudget.is_family == is_fam,
            )
        )
        existing = result.scalar_one_or_none()
        if existing:
            existing.monthly_limit = limit
        else:
            session.add(CategoryBudget(
                user_id=message.from_user.id,
                category=category,
                monthly_limit=limit,
                is_family=is_fam,
            ))
        await session.commit()

    await state.clear()
    await message.answer(
        f"✅ Бюджет установлен: {category} — {format_amount(limit, currency)}/мес"
    )


# ---------- Detail view ----------

@router.callback_query(F.data.startswith("bdg_view_"))
async def bdg_view(callback: CallbackQuery):
    category = callback.data[len("bdg_view_"):]
    month_start = datetime.now().replace(day=1, hour=0, minute=0, second=0, microsecond=0)

    async with async_session() as session:
        user = await session.get(User, callback.from_user.id)
        currency = user.currency if user else "RUB"
        fm = user.family_mode if user else True

        all_family_ids = await get_family_ids(callback.from_user.id, session, family_mode=True)
        in_family = len(all_family_ids) > 1
        search_ids, is_fam = _budget_params(callback.from_user.id, all_family_ids, in_family, fm)

        txn_filter = await family_txn_filter(callback.from_user.id, session, family_mode=fm)

        result = await session.execute(
            select(CategoryBudget).where(
                CategoryBudget.user_id.in_(search_ids),
                CategoryBudget.category == category,
                CategoryBudget.is_family == is_fam,
            )
        )
        budget = result.scalar_one_or_none()
        if not budget:
            await callback.answer("Бюджет не найден.", show_alert=True)
            return

        result = await session.execute(
            select(func.coalesce(func.sum(Transaction.amount), 0)).where(
                txn_filter,
                Transaction.type == "expense",
                Transaction.category == category,
                Transaction.created_at >= month_start,
            )
        )
        spent = result.scalar()

    remaining = budget.monthly_limit - spent
    pct = spent / budget.monthly_limit * 100 if budget.monthly_limit else 0

    # Progress bar
    filled = int(pct / 10)
    bar = "█" * min(filled, 10) + "░" * max(10 - filled, 0)

    if pct >= 100:
        status = "🔴 Бюджет превышен!"
    elif pct >= 80:
        status = "🟡 Бюджет почти исчерпан"
    else:
        status = "🟢 В пределах бюджета"

    text = (
        f"📊 Бюджет: {category}\n\n"
        f"Лимит: {format_amount(budget.monthly_limit, currency)}\n"
        f"Потрачено: {format_amount(spent, currency)}\n"
        f"Осталось: {format_amount(max(remaining, 0), currency)}\n\n"
        f"{bar} {pct:.0f}%\n"
        f"{status}"
    )

    await callback.message.edit_text(text, reply_markup=budget_detail_kb(category))
    await callback.answer()


# ---------- Edit ----------

@router.callback_query(F.data.startswith("bdg_edit_"))
async def bdg_edit_start(callback: CallbackQuery, state: FSMContext):
    category = callback.data[len("bdg_edit_"):]
    await state.set_state(BudgetState.editing_amount)
    await state.update_data(budget_category=category)
    await callback.message.edit_text(
        f"💰 Введите новый лимит для «{category}»:"
    )
    await callback.answer()


@router.message(BudgetState.editing_amount, F.text)
async def bdg_edit_amount(message: Message, state: FSMContext):
    try:
        limit = float(message.text.replace(" ", "").replace(",", "."))
        if limit <= 0:
            raise ValueError
    except ValueError:
        await message.answer("Введите положительное число.")
        return

    data = await state.get_data()
    category = data["budget_category"]

    async with async_session() as session:
        user = await session.get(User, message.from_user.id)
        currency = user.currency if user else "RUB"
        fm = user.family_mode if user else True

        all_family_ids = await get_family_ids(message.from_user.id, session, family_mode=True)
        in_family = len(all_family_ids) > 1
        search_ids, is_fam = _budget_params(message.from_user.id, all_family_ids, in_family, fm)

        result = await session.execute(
            select(CategoryBudget).where(
                CategoryBudget.user_id.in_(search_ids),
                CategoryBudget.category == category,
                CategoryBudget.is_family == is_fam,
            )
        )
        budget = result.scalar_one_or_none()
        if budget:
            budget.monthly_limit = limit
            await session.commit()

    await state.clear()
    await message.answer(
        f"✅ Лимит обновлён: {category} — {format_amount(limit, currency)}/мес"
    )


# ---------- Delete ----------

@router.callback_query(F.data.startswith("bdg_del_"))
async def bdg_delete(callback: CallbackQuery):
    category = callback.data[len("bdg_del_"):]

    async with async_session() as session:
        user = await session.get(User, callback.from_user.id)
        fm = user.family_mode if user else True

        all_family_ids = await get_family_ids(callback.from_user.id, session, family_mode=True)
        in_family = len(all_family_ids) > 1
        search_ids, is_fam = _budget_params(callback.from_user.id, all_family_ids, in_family, fm)

        result = await session.execute(
            select(CategoryBudget).where(
                CategoryBudget.user_id.in_(search_ids),
                CategoryBudget.category == category,
                CategoryBudget.is_family == is_fam,
            )
        )
        budget = result.scalar_one_or_none()
        if budget:
            await session.delete(budget)
            await session.commit()

    budgets, free_cats, currency, in_family, fm = await _get_budget_data(callback.from_user.id)
    text = f"🗑 Бюджет «{category}» удалён.\n\n📊 Бюджеты по категориям:"
    if not budgets:
        text += "\n\nПока нет бюджетов."
    await callback.message.edit_text(text, reply_markup=budget_list_kb(budgets, free_cats, in_family, fm))
    await callback.answer("Удалено")


# ---------- Family mode toggle ----------

@router.callback_query(F.data == "fm_toggle_bdg")
async def fm_toggle_bdg(callback: CallbackQuery, state: FSMContext):
    async with async_session() as session:
        user = await session.get(User, callback.from_user.id)
        if not user:
            await callback.answer()
            return
        user.family_mode = not user.family_mode
        await session.commit()
        new_mode = user.family_mode

    await state.clear()
    budgets, free_cats, currency, in_family, fm = await _get_budget_data(callback.from_user.id)

    label = "👨‍👩‍👧 группа" if new_mode else "👤 личное"
    await callback.answer(f"Режим: {label}")
    await callback.message.edit_text(
        _list_text(budgets, in_family, fm),
        reply_markup=budget_list_kb(budgets, free_cats, in_family, fm),
    )
