from aiogram import Router, F, Bot
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import Message, CallbackQuery
from sqlalchemy import select, func

from db.engine import async_session
from db.models import User, Transaction, QuickTemplate
from keyboards.main import templates_kb, tpl_confirm_save_kb, tpl_delete_confirm_kb, undo_kb
from services.ai_parser import parse_transaction
from services.limits import check_templates_limit, templates_limit_message
from utils.helpers import format_amount, get_user_categories, family_txn_filter

router = Router()


class TemplateStates(StatesGroup):
    adding = State()  # waiting for text input to parse as template


# ---------- Helpers ----------

async def _get_templates(user_id: int) -> list[dict]:
    async with async_session() as session:
        result = await session.execute(
            select(QuickTemplate).where(QuickTemplate.user_id == user_id)
        )
        templates = result.scalars().all()
    return [
        {"id": t.id, "amount": t.amount, "category": t.category,
         "description": t.description, "type": t.type}
        for t in templates
    ]


async def _show_templates(message, user_id: int, *, edit: bool = False):
    """Show template list. If edit=True, edit existing message."""
    templates = await _get_templates(user_id)
    async with async_session() as session:
        user = await session.get(User, user_id)
        currency = user.currency if user else "RUB"

    if not templates:
        text = (
            "⚡ Быстрый ввод\n\n"
            "У вас пока нет шаблонов.\n"
            "Добавьте шаблон для частых трат — потом одно нажатие вместо текста!"
        )
    else:
        text = "⚡ Быстрый ввод\n\nНажмите на шаблон, чтобы записать трату:"

    kb = templates_kb(templates, currency)
    if edit:
        await message.edit_text(text, reply_markup=kb)
    else:
        await message.answer(text, reply_markup=kb)


# ---------- Entry ----------

@router.message(F.text == "⚡ Шаблоны")
async def show_templates_menu(message: Message, state: FSMContext):
    await state.clear()
    await _show_templates(message, message.from_user.id)


# ---------- Use template (instant save) ----------

@router.callback_query(F.data.startswith("tpl_use_"))
async def use_template(callback: CallbackQuery):
    tpl_id = int(callback.data.split("_")[2])

    async with async_session() as session:
        tpl = await session.get(QuickTemplate, tpl_id)
        if not tpl or tpl.user_id != callback.from_user.id:
            await callback.answer("Шаблон не найден.", show_alert=True)
            return

        user = await session.get(User, callback.from_user.id)
        currency = user.currency if user else "RUB"

        txn = Transaction(
            user_id=callback.from_user.id,
            amount=tpl.amount,
            category=tpl.category,
            description=tpl.description,
            type=tpl.type,
        )
        session.add(txn)
        await session.flush()
        txn_id = txn.id

        # today's expense total (across family)
        today_start = __import__("datetime").datetime.now().replace(
            hour=0, minute=0, second=0, microsecond=0
        )
        txn_filter = await family_txn_filter(callback.from_user.id, session)
        q = await session.execute(
            select(func.coalesce(func.sum(Transaction.amount), 0)).where(
                txn_filter,
                Transaction.type == "expense",
                Transaction.created_at >= today_start,
            )
        )
        today_total = q.scalar()
        await session.commit()

    emoji = "📉" if tpl.type == "expense" else "📈"
    type_label = "Расход" if tpl.type == "expense" else "Доход"
    desc = tpl.description or ""

    text = (
        f"⚡ Записано!\n"
        f"{emoji} {type_label}: {tpl.category} — {format_amount(tpl.amount, currency)}"
    )
    if desc:
        text += f"\n📝 {desc}"
    if tpl.type == "expense":
        text += f"\n\n💰 Расходы за сегодня: {format_amount(today_total, currency)}"

    await callback.message.answer(text, reply_markup=undo_kb(txn_id))
    await callback.answer("Записано!")


# ---------- Add template ----------

@router.callback_query(F.data == "tpl_add")
async def tpl_add_start(callback: CallbackQuery, state: FSMContext):
    allowed, count, limit = await check_templates_limit(callback.from_user.id)
    if not allowed:
        await callback.message.answer(templates_limit_message(count, limit))
        await callback.answer()
        return
    await state.set_state(TemplateStates.adding)
    await callback.message.edit_text(
        "✏️ Напишите трату для шаблона так же, как обычную транзакцию.\n"
        "Например: «Обед 500р» или «Метро 60»"
    )
    await callback.answer()


@router.message(TemplateStates.adding, F.text)
async def tpl_add_parse(message: Message, state: FSMContext):
    user_cats = await get_user_categories(message.from_user.id)
    parsed = await parse_transaction(message.text, user_cats)

    if not parsed:
        await message.answer(
            "Не удалось распознать. Попробуй иначе:\n«Обед 500р» или «Такси 300»"
        )
        return

    async with async_session() as session:
        user = await session.get(User, message.from_user.id)
        currency = user.currency if user else "RUB"

    emoji = "📉" if parsed["type"] == "expense" else "📈"
    type_label = "Расход" if parsed["type"] == "expense" else "Доход"
    desc = parsed.get("description", "")

    text = (
        f"Сохранить как шаблон?\n\n"
        f"{emoji} {type_label}: {parsed['category']}\n"
        f"💰 Сумма: {format_amount(parsed['amount'], currency)}"
    )
    if desc:
        text += f"\n📝 {desc}"

    await state.update_data(parsed=parsed)
    await message.answer(text, reply_markup=tpl_confirm_save_kb())


@router.callback_query(TemplateStates.adding, F.data == "tpl_save_yes")
async def tpl_save_confirm(callback: CallbackQuery, state: FSMContext):
    data = await state.get_data()
    parsed = data["parsed"]

    async with async_session() as session:
        tpl = QuickTemplate(
            user_id=callback.from_user.id,
            amount=parsed["amount"],
            category=parsed["category"],
            description=parsed.get("description", ""),
            type=parsed["type"],
        )
        session.add(tpl)
        await session.commit()

    await state.clear()
    await callback.answer("Шаблон сохранён!")
    await _show_templates(callback.message, callback.from_user.id, edit=True)


@router.callback_query(TemplateStates.adding, F.data == "tpl_save_no")
async def tpl_save_cancel(callback: CallbackQuery, state: FSMContext):
    await state.clear()
    await callback.answer("Отменено")
    await _show_templates(callback.message, callback.from_user.id, edit=True)


# ---------- Delete template ----------

@router.callback_query(F.data.startswith("tpl_del_yes_"))
async def tpl_delete_confirmed(callback: CallbackQuery):
    tpl_id = int(callback.data.split("_")[3])

    async with async_session() as session:
        tpl = await session.get(QuickTemplate, tpl_id)
        if tpl and tpl.user_id == callback.from_user.id:
            await session.delete(tpl)
            await session.commit()

    await callback.answer("Шаблон удалён")
    await _show_templates(callback.message, callback.from_user.id, edit=True)


@router.callback_query(F.data.startswith("tpl_del_"))
async def tpl_delete_ask(callback: CallbackQuery):
    tpl_id = int(callback.data.split("_")[2])

    async with async_session() as session:
        tpl = await session.get(QuickTemplate, tpl_id)
        if not tpl or tpl.user_id != callback.from_user.id:
            await callback.answer("Шаблон не найден.", show_alert=True)
            return

        user = await session.get(User, callback.from_user.id)
        currency = user.currency if user else "RUB"

    desc = tpl.description or tpl.category
    text = f"Удалить шаблон?\n\n{desc} · {format_amount(tpl.amount, currency)}"
    await callback.message.edit_text(text, reply_markup=tpl_delete_confirm_kb(tpl_id))
    await callback.answer()


@router.callback_query(F.data == "tpl_back")
async def tpl_back(callback: CallbackQuery):
    await _show_templates(callback.message, callback.from_user.id, edit=True)
    await callback.answer()
