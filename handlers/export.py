import io
from datetime import datetime

from aiogram import Router, F
from aiogram.filters import Command
from aiogram.types import Message, BufferedInputFile
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from sqlalchemy import select

from db.engine import async_session
from db.models import Transaction, User
from services.limits import check_premium_feature, premium_only_message
from utils.helpers import format_amount, family_txn_filter

router = Router()


@router.message(Command("export"))
@router.message(F.text == "📥 Скачать Excel")
async def export_excel(message: Message):
    if not await check_premium_feature(message.from_user.id):
        await message.answer(premium_only_message("Экспорт в Excel"))
        return
    async with async_session() as session:
        user = await session.get(User, message.from_user.id)
        currency = user.currency if user else "RUB"
        fm = user.family_mode if user else True

        txn_filter = await family_txn_filter(message.from_user.id, session, family_mode=fm)

        rows = await session.execute(
            select(Transaction)
            .where(txn_filter)
            .order_by(Transaction.created_at.desc())
        )
        transactions = rows.scalars().all()

    if not transactions:
        await message.answer("У вас пока нет записей для экспорта.")
        return

    wb = Workbook()

    # --- Лист 1: Raw Data ---
    ws_raw = wb.active
    ws_raw.title = "Raw Data"

    header_font = Font(bold=True, color="FFFFFF", size=11)
    header_fill = PatternFill(start_color="4472C4", end_color="4472C4", fill_type="solid")
    thin_border = Border(
        left=Side(style="thin"),
        right=Side(style="thin"),
        top=Side(style="thin"),
        bottom=Side(style="thin"),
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
            type_label,
            txn.category,
            txn.amount,
            txn.description or "",
        ]
        for col, val in enumerate(row_data, 1):
            cell = ws_raw.cell(row=i, column=col, value=val)
            cell.border = thin_border

    ws_raw.column_dimensions["A"].width = 18
    ws_raw.column_dimensions["B"].width = 10
    ws_raw.column_dimensions["C"].width = 15
    ws_raw.column_dimensions["D"].width = 12
    ws_raw.column_dimensions["E"].width = 35

    # --- Лист 2: Dashboard ---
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

    # Агрегация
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
    await message.answer_document(document=doc, caption="📥 Ваш отчёт готов!")
