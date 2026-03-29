import io
from datetime import datetime

from aiogram import Router, F, Bot
from aiogram.fsm.context import FSMContext
from aiogram.types import Message, CallbackQuery, BufferedInputFile
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from sqlalchemy import select

from db.engine import async_session
from db.models import User, Transaction, RecurringPayment, FamilyMember
from keyboards.main import extra_menu_kb, settings_kb
from handlers.help import _send_section
from handlers.import_csv import ImportState
from utils.helpers import format_amount, family_txn_filter

router = Router()


@router.message(F.text == "☰ Меню")
async def show_extra_menu(message: Message):
    await message.answer("📋 Дополнительное меню:", reply_markup=extra_menu_kb())


# ---------- Export ----------

@router.callback_query(F.data == "menu_export")
async def menu_export(callback: CallbackQuery):
    await callback.answer()

    async with async_session() as session:
        user = await session.get(User, callback.from_user.id)
        currency = user.currency if user else "RUB"
        fm = user.family_mode if user else True

        txn_filter = await family_txn_filter(callback.from_user.id, session, family_mode=fm)
        rows = await session.execute(
            select(Transaction).where(txn_filter).order_by(Transaction.created_at.desc())
        )
        transactions = rows.scalars().all()

    if not transactions:
        await callback.message.edit_text("У вас пока нет записей для экспорта.")
        return

    wb = Workbook()
    ws_raw = wb.active
    ws_raw.title = "Raw Data"

    header_font = Font(bold=True, color="FFFFFF", size=11)
    header_fill = PatternFill(start_color="4472C4", end_color="4472C4", fill_type="solid")
    thin_border = Border(
        left=Side(style="thin"), right=Side(style="thin"),
        top=Side(style="thin"), bottom=Side(style="thin"),
    )

    headers = ["Дата", "Тип", "Категория", "Сумма", "Описание"]
    for col, header in enumerate(headers, 1):
        cell = ws_raw.cell(row=1, column=col, value=header)
        cell.font = header_font
        cell.fill = header_fill
        cell.alignment = Alignment(horizontal="center")
        cell.border = thin_border

    for i, txn in enumerate(transactions, 2):
        type_label = "Доход" if txn.type == "income" else "Расход"
        row_data = [
            txn.created_at.strftime("%d.%m.%Y %H:%M"),
            type_label, txn.category, txn.amount, txn.description or "",
        ]
        for col, val in enumerate(row_data, 1):
            cell = ws_raw.cell(row=i, column=col, value=val)
            cell.border = thin_border

    ws_raw.column_dimensions["A"].width = 18
    ws_raw.column_dimensions["B"].width = 10
    ws_raw.column_dimensions["C"].width = 15
    ws_raw.column_dimensions["D"].width = 12
    ws_raw.column_dimensions["E"].width = 35

    ws_dash = wb.create_sheet("Dashboard")
    ws_dash.cell(row=1, column=1, value="Сводка по категориям").font = Font(bold=True, size=14)
    ws_dash.merge_cells("A1:C1")

    dash_headers = ["Категория", "Расходы", "Доходы"]
    for col, header in enumerate(dash_headers, 1):
        cell = ws_dash.cell(row=3, column=col, value=header)
        cell.font = header_font
        cell.fill = header_fill
        cell.alignment = Alignment(horizontal="center")
        cell.border = thin_border

    cat_expense: dict[str, float] = {}
    cat_income: dict[str, float] = {}
    for txn in transactions:
        if txn.type == "expense":
            cat_expense[txn.category] = cat_expense.get(txn.category, 0) + txn.amount
        else:
            cat_income[txn.category] = cat_income.get(txn.category, 0) + txn.amount

    all_cats = sorted(set(list(cat_expense.keys()) + list(cat_income.keys())))
    total_exp = 0
    total_inc = 0

    for i, cat in enumerate(all_cats, 4):
        exp = cat_expense.get(cat, 0)
        inc = cat_income.get(cat, 0)
        total_exp += exp
        total_inc += inc
        for col, val in enumerate([cat, exp, inc], 1):
            cell = ws_dash.cell(row=i, column=col, value=val)
            cell.border = thin_border

    total_row = 4 + len(all_cats)
    for col, val in enumerate(["ИТОГО", total_exp, total_inc], 1):
        cell = ws_dash.cell(row=total_row, column=col, value=val)
        cell.font = Font(bold=True)
        cell.border = thin_border

    ws_dash.column_dimensions["A"].width = 18
    ws_dash.column_dimensions["B"].width = 15
    ws_dash.column_dimensions["C"].width = 15

    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)

    filename = f"PennyWise_{datetime.now().strftime('%Y%m%d')}.xlsx"
    doc = BufferedInputFile(buf.read(), filename=filename)
    await callback.message.answer_document(document=doc, caption="📥 Ваш отчёт готов!")


# ---------- Import ----------

@router.callback_query(F.data == "menu_import")
async def menu_import(callback: CallbackQuery, state: FSMContext):
    await callback.answer()
    await state.set_state(ImportState.waiting_file)
    await callback.message.edit_text(
        "📤 Отправь файл с выпиской из банка (CSV или PDF).\n\n"
        "Поддерживаемые форматы:\n"
        "- CSV — Тинькофф, Сбер, любой с колонками «дата» и «сумма»\n"
        "- PDF — любой банк (Сбер, Тинькофф, Альфа и др.)\n\n"
        "Также можно просто отправить PDF в чат без команды."
    )


# ---------- Recurring ----------

@router.callback_query(F.data == "menu_recurring")
async def menu_recurring(callback: CallbackQuery):
    await callback.answer()

    async with async_session() as session:
        result = await session.execute(
            select(RecurringPayment).where(
                RecurringPayment.user_id == callback.from_user.id
            )
        )
        payments = result.scalars().all()
        user = await session.get(User, callback.from_user.id)
        currency = user.currency if user else "RUB"

    if not payments:
        from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton
        kb = InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="➕ Добавить", callback_data="rec_add")],
        ])
        await callback.message.edit_text("🔄 Регулярных платежей пока нет.", reply_markup=kb)
        return

    lines = ["🔄 <b>Регулярные платежи</b>\n"]
    for p in payments:
        emoji = "📉" if p.type == "expense" else "📈"
        status = "" if p.is_active else " (⏸ пауза)"
        lines.append(f"{emoji} {p.description or p.category} — {format_amount(p.amount, currency)}{status}")

    from handlers.recurring import recurring_list_kb
    await callback.message.edit_text(
        "\n".join(lines),
        reply_markup=recurring_list_kb(payments),
        parse_mode="HTML",
    )


# ---------- Budgets ----------

@router.callback_query(F.data == "menu_budgets")
async def menu_budgets(callback: CallbackQuery):
    await callback.answer()

    from handlers.budget import _get_budget_data
    budgets, expense_cats, currency, in_family, fm = await _get_budget_data(callback.from_user.id)

    from keyboards.main import budget_list_kb
    if not budgets and not expense_cats:
        await callback.message.edit_text("📊 Нет категорий для бюджетов. Сначала добавь категории расходов.")
        return

    await callback.message.edit_text(
        "📊 Бюджеты по категориям:",
        reply_markup=budget_list_kb(budgets, expense_cats, in_family, fm),
    )


# ---------- Settings ----------

@router.callback_query(F.data == "menu_settings")
async def menu_settings(callback: CallbackQuery):
    await callback.answer()

    async with async_session() as session:
        user = await session.get(User, callback.from_user.id)
        currency = user.currency if user else "RUB"
        has_limit = bool(user and user.monthly_limit)
        limit_str = format_amount(user.monthly_limit, currency) if has_limit else "не задан"
        fm = await session.execute(
            select(FamilyMember).where(FamilyMember.user_id == callback.from_user.id)
        )
        in_family = fm.scalar_one_or_none() is not None

    text = (
        "⚙️ <b>Настройки</b>\n\n"
        f"💱 Валюта: {currency}\n"
        f"💰 Лимит: {limit_str}/мес"
    )
    await callback.message.edit_text(text, reply_markup=settings_kb(currency, has_limit, in_family), parse_mode="HTML")


# ---------- Help ----------

@router.callback_query(F.data == "menu_help")
async def menu_help(callback: CallbackQuery):
    await callback.answer()
    text, kb = _send_section("main")
    await callback.message.edit_text(text, reply_markup=kb, parse_mode="HTML")
