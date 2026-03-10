from aiogram.types import (
    ReplyKeyboardMarkup,
    KeyboardButton,
    InlineKeyboardMarkup,
    InlineKeyboardButton,
)


def main_menu_kb() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text="📊 Статистика"), KeyboardButton(text="📥 Скачать Excel")],
            [KeyboardButton(text="📋 История"), KeyboardButton(text="🔄 Регулярные")],
            [KeyboardButton(text="📤 Импорт выписки"), KeyboardButton(text="⚙️ Настройки")],
            [KeyboardButton(text="❓ Справка")],
        ],
        resize_keyboard=True,
    )


def stats_period_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="День", callback_data="stats_day"),
                InlineKeyboardButton(text="Неделя", callback_data="stats_week"),
                InlineKeyboardButton(text="Месяц", callback_data="stats_month"),
            ],
            [
                InlineKeyboardButton(text="📈 Тренд 30 дней", callback_data="stats_trend"),
            ],
        ]
    )


def settings_kb(current_currency: str, has_limit: bool) -> InlineKeyboardMarkup:
    limit_text = "✏️ Изменить лимит" if has_limit else "📌 Установить лимит"
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text=f"Валюта: {current_currency}", callback_data="set_currency")],
            [InlineKeyboardButton(text=limit_text, callback_data="set_limit")],
            [InlineKeyboardButton(text="🏷 Мои категории", callback_data="open_categories")],
            [InlineKeyboardButton(text="📊 Бюджеты по категориям", callback_data="open_budgets")],
            [InlineKeyboardButton(text="📬 Автосводка", callback_data="summary_settings")],
            [InlineKeyboardButton(text="🗑 Удалить последнюю запись", callback_data="delete_last")],
        ]
    )


DAYS_RU = ["Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Вс"]
HOURS = [7, 8, 9, 10, 12, 18, 20, 21]


def summary_settings_kb(enabled: bool, period: str, day: int, hour: int) -> InlineKeyboardMarkup:
    toggle = "✅ Включена" if enabled else "⏸ Выключена"
    period_label = "Еженедельно" if period == "weekly" else "Ежемесячно"
    if period == "weekly":
        day_label = DAYS_RU[day]
    elif day == 0:
        day_label = "не задан"
    else:
        day_label = f"{day}-го числа"
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=toggle, callback_data="sum_toggle")],
        [InlineKeyboardButton(text=f"🔁 Период: {period_label}", callback_data="sum_period")],
        [InlineKeyboardButton(text=f"📅 День: {day_label}", callback_data="sum_day")],
        [InlineKeyboardButton(text=f"⏰ Время: {hour}:00", callback_data="sum_hour")],
    ])


def summary_period_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text="📆 Еженедельно", callback_data="sum_set_period_weekly"),
        InlineKeyboardButton(text="📅 Ежемесячно", callback_data="sum_set_period_monthly"),
    ]])


def summary_day_kb(period: str) -> InlineKeyboardMarkup:
    if period == "weekly":
        return InlineKeyboardMarkup(inline_keyboard=[[
            InlineKeyboardButton(text=DAYS_RU[i], callback_data=f"sum_set_day_{i}") for i in range(7)
        ]])
    rows = []
    for start in range(1, 29, 7):
        rows.append([
            InlineKeyboardButton(text=str(d), callback_data=f"sum_set_day_{d}")
            for d in range(start, min(start + 7, 29))
        ])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def summary_hour_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=f"{h}:00", callback_data=f"sum_set_hour_{h}") for h in HOURS[:4]],
        [InlineKeyboardButton(text=f"{h}:00", callback_data=f"sum_set_hour_{h}") for h in HOURS[4:]],
    ])


_CURRENCIES = [
    ("RUB", "🇷🇺 ₽"), ("USD", "🇺🇸 $"), ("EUR", "🇪🇺 €"),
    ("GBP", "🇬🇧 £"), ("CNY", "🇨🇳 ¥"), ("TRY", "🇹🇷 ₺"),
    ("UAH", "🇺🇦 ₴"), ("KZT", "🇰🇿 ₸"), ("BYN", "🇧🇾 Br"),
    ("GEL", "🇬🇪 ₾"), ("AED", "🇦🇪 د.إ"), ("UZS", "🇺🇿 сўм"),
]


def _currency_rows(prefix: str) -> list[list[InlineKeyboardButton]]:
    """Build rows of 3 currency buttons with given callback prefix."""
    rows: list[list[InlineKeyboardButton]] = []
    row: list[InlineKeyboardButton] = []
    for code, symbol in _CURRENCIES:
        row.append(InlineKeyboardButton(text=f"{code} {symbol}", callback_data=f"{prefix}{code}"))
        if len(row) == 3:
            rows.append(row)
            row = []
    if row:
        rows.append(row)
    return rows


def currency_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=_currency_rows("currency_"))


def confirm_date_kb() -> InlineKeyboardMarkup:
    """Quick date picker used during transaction confirmation."""
    return InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text="Сегодня", callback_data="txn_setdate_0"),
            InlineKeyboardButton(text="Вчера", callback_data="txn_setdate_1"),
        ],
        [
            InlineKeyboardButton(text="2 дня назад", callback_data="txn_setdate_2"),
            InlineKeyboardButton(text="3 дня назад", callback_data="txn_setdate_3"),
        ],
        [InlineKeyboardButton(text="✏️ Ввести дату", callback_data="txn_setdate_manual")],
        [InlineKeyboardButton(text="◀️ Назад", callback_data="txn_back_to_confirm")],
    ])


def confirm_currency_kb() -> InlineKeyboardMarkup:
    """Currency picker used during transaction confirmation."""
    rows = _currency_rows("txn_setcur_")
    rows.append([InlineKeyboardButton(text="◀️ Назад", callback_data="txn_back_to_confirm")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


# ---------- Transaction confirmation ----------

def confirm_transaction_kb(txn_type: str) -> InlineKeyboardMarkup:
    toggle_label = "🔄 → Расход" if txn_type == "income" else "🔄 → Доход"
    return InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text="✅ Сохранить", callback_data="txn_save"),
            InlineKeyboardButton(text="❌ Отмена", callback_data="txn_cancel"),
        ],
        [
            InlineKeyboardButton(text="🏷 Категория", callback_data="txn_change_cat"),
            InlineKeyboardButton(text=toggle_label, callback_data="txn_toggle_type"),
        ],
        [
            InlineKeyboardButton(text="💰 Сумма", callback_data="txn_edit_amount"),
            InlineKeyboardButton(text="💱 Валюта", callback_data="txn_change_currency"),
        ],
        [
            InlineKeyboardButton(text="📅 Дата", callback_data="txn_edit_date"),
            InlineKeyboardButton(text="📝 Описание", callback_data="txn_edit_desc"),
        ],
    ])


def category_picker_kb(all_cats: list) -> InlineKeyboardMarkup:
    rows = []
    row = []
    for cat in all_cats:
        row.append(InlineKeyboardButton(text=cat, callback_data=f"txn_setcat_{cat}"))
        if len(row) == 3:
            rows.append(row)
            row = []
    if row:
        rows.append(row)
    rows.append([InlineKeyboardButton(text="◀️ Назад", callback_data="txn_back_to_confirm")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def undo_kb(txn_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text="↩️ Отменить запись", callback_data=f"txn_undo_{txn_id}"),
    ]])


# ---------- Delete confirmations ----------

def delete_last_preview_kb(txn_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text="🗑 Да, удалить", callback_data=f"del_last_yes_{txn_id}"),
        InlineKeyboardButton(text="Нет", callback_data="settings_back"),
    ]])


def rec_delete_confirm_kb(payment_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text="🗑 Да, удалить", callback_data=f"rec_del_yes_{payment_id}"),
        InlineKeyboardButton(text="Нет", callback_data="rec_del_cancel"),
    ]])


def rec_info_kb(payment_id: int, is_active: bool) -> InlineKeyboardMarkup:
    toggle_text = "⏸ Приостановить" if is_active else "▶️ Возобновить"
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=toggle_text, callback_data=f"rec_toggle_{payment_id}")],
        [InlineKeyboardButton(text="🗑 Удалить", callback_data=f"rec_del_{payment_id}")],
        [InlineKeyboardButton(text="◀️ К списку", callback_data="rec_list_back")],
    ])


def edit_txn_field_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text="💰 Сумма", callback_data="edit_f_amount"),
            InlineKeyboardButton(text="🏷 Категория", callback_data="edit_f_cat"),
        ],
        [InlineKeyboardButton(text="📝 Описание", callback_data="edit_f_desc")],
        [InlineKeyboardButton(text="◀️ Назад", callback_data="edit_f_back")],
    ])


# ---------- Import ----------

def import_confirm_kb(count: int, bank: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text=f"✅ Импортировать {count} записей", callback_data="import_confirm"),
            InlineKeyboardButton(text="❌ Отмена", callback_data="import_cancel"),
        ],
    ])


# ---------- Category budgets ----------

def budget_list_kb(budgets: list[dict], expense_cats: list[str]) -> InlineKeyboardMarkup:
    """Show existing category budgets with option to add new ones.
    budgets: [{"category": str, "limit": float, "spent": float}]
    expense_cats: categories that don't have a budget yet
    """
    rows = []
    for b in budgets:
        pct = b["spent"] / b["limit"] * 100 if b["limit"] else 0
        if pct >= 100:
            icon = "🔴"
        elif pct >= 80:
            icon = "🟡"
        else:
            icon = "🟢"
        rows.append([InlineKeyboardButton(
            text=f"{icon} {b['category']}: {int(b['spent'])}/{int(b['limit'])}",
            callback_data=f"bdg_view_{b['category'][:20]}",
        )])
    if expense_cats:
        rows.append([InlineKeyboardButton(text="➕ Добавить бюджет", callback_data="bdg_add")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def budget_cat_picker_kb(cats: list[str]) -> InlineKeyboardMarkup:
    """Pick a category to set budget for."""
    rows = []
    row = []
    for cat in cats:
        row.append(InlineKeyboardButton(text=cat, callback_data=f"bdg_setcat_{cat[:20]}"))
        if len(row) == 3:
            rows.append(row)
            row = []
    if row:
        rows.append(row)
    rows.append([InlineKeyboardButton(text="◀️ Назад", callback_data="bdg_back")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def budget_detail_kb(category: str) -> InlineKeyboardMarkup:
    """Detail view for a single category budget."""
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="✏️ Изменить лимит", callback_data=f"bdg_edit_{category[:20]}")],
        [InlineKeyboardButton(text="🗑 Удалить бюджет", callback_data=f"bdg_del_{category[:20]}")],
        [InlineKeyboardButton(text="◀️ К списку", callback_data="bdg_back")],
    ])


def edit_cat_kb(cats: list) -> InlineKeyboardMarkup:
    rows = []
    row = []
    for i, cat in enumerate(cats):
        row.append(InlineKeyboardButton(text=cat, callback_data=f"edit_setcat_{i}"))
        if len(row) == 3:
            rows.append(row)
            row = []
    if row:
        rows.append(row)
    rows.append([InlineKeyboardButton(text="◀️ Назад", callback_data="edit_back_to_field")])
    return InlineKeyboardMarkup(inline_keyboard=rows)
