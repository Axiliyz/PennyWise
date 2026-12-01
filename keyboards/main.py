from aiogram.types import (
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    KeyboardButton,
    ReplyKeyboardMarkup,
)


def main_menu_kb() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text="📊 Статистика"), KeyboardButton(text="📋 История")],
            [KeyboardButton(text="⚡ Шаблоны"), KeyboardButton(text="☰ Меню")],
        ],
        resize_keyboard=True,
    )


def extra_menu_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="📥 Скачать Excel", callback_data="menu_export"),
                InlineKeyboardButton(text="📤 Импорт выписки", callback_data="menu_import"),
            ],
            [
                InlineKeyboardButton(text="🔄 Регулярные", callback_data="menu_recurring"),
                InlineKeyboardButton(text="💰 Бюджеты", callback_data="menu_budgets"),
            ],
            [
                InlineKeyboardButton(text="⚙️ Настройки", callback_data="menu_settings"),
                InlineKeyboardButton(text="❓ Справка", callback_data="menu_help"),
            ],
            [
                InlineKeyboardButton(text="💎 Premium", callback_data="menu_premium"),
                InlineKeyboardButton(text="🆘 Поддержка", url="https://t.me/programmer0555"),
            ],
        ]
    )


def stats_period_kb(in_family: bool = False, family_mode: bool = True) -> InlineKeyboardMarkup:
    rows = [
        [
            InlineKeyboardButton(text="День", callback_data="stats_day"),
            InlineKeyboardButton(text="Неделя", callback_data="stats_week"),
            InlineKeyboardButton(text="Месяц", callback_data="stats_month"),
        ],
        [
            InlineKeyboardButton(text="📈 Тренд 30 дней", callback_data="stats_trend"),
        ],
        [
            InlineKeyboardButton(text="📊 Сравнение периодов", callback_data="stats_compare"),
        ],
    ]
    if in_family:
        label = "👤 Личный режим" if not family_mode else "👨‍👩‍👧 Режим группы"
        rows.append([InlineKeyboardButton(text=label, callback_data="fm_toggle_stats")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def compare_period_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="📅 Неделя vs прошлая", callback_data="compare_week")],
            [InlineKeyboardButton(text="📅 Месяц vs прошлый", callback_data="compare_month")],
        ]
    )


def settings_kb(current_currency: str, has_limit: bool, in_family: bool = False) -> InlineKeyboardMarkup:
    limit_text = "✏️ Изменить лимит" if has_limit else "📌 Установить лимит"
    family_text = "👨‍👩‍👧 Совместный бюджет" if not in_family else "👨‍👩‍👧 Моя группа"
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text=f"💱 Валюта: {current_currency}", callback_data="set_currency"),
                InlineKeyboardButton(text=f"💰 {limit_text.split(' ', 1)[1]}", callback_data="set_limit"),
            ],
            [
                InlineKeyboardButton(text="🏷 Категории", callback_data="open_categories"),
                InlineKeyboardButton(text="📊 Бюджеты", callback_data="open_budgets"),
            ],
            [InlineKeyboardButton(text=family_text, callback_data="open_family")],
            [
                InlineKeyboardButton(text="📬 Автосводка", callback_data="summary_settings"),
                InlineKeyboardButton(text="🔔 Напоминания", callback_data="reminder_settings"),
            ],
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
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text=toggle, callback_data="sum_toggle")],
            [InlineKeyboardButton(text=f"🔁 Период: {period_label}", callback_data="sum_period")],
            [InlineKeyboardButton(text=f"📅 День: {day_label}", callback_data="sum_day")],
            [InlineKeyboardButton(text=f"⏰ Время: {hour}:00", callback_data="sum_hour")],
        ]
    )


def summary_period_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="📆 Еженедельно", callback_data="sum_set_period_weekly"),
                InlineKeyboardButton(text="📅 Ежемесячно", callback_data="sum_set_period_monthly"),
            ]
        ]
    )


def summary_day_kb(period: str) -> InlineKeyboardMarkup:
    if period == "weekly":
        return InlineKeyboardMarkup(
            inline_keyboard=[
                [InlineKeyboardButton(text=DAYS_RU[i], callback_data=f"sum_set_day_{i}") for i in range(7)]
            ]
        )
    rows = []
    for start in range(1, 29, 7):
        rows.append(
            [
                InlineKeyboardButton(text=str(d), callback_data=f"sum_set_day_{d}")
                for d in range(start, min(start + 7, 29))
            ]
        )
    return InlineKeyboardMarkup(inline_keyboard=rows)


def summary_hour_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text=f"{h}:00", callback_data=f"sum_set_hour_{h}") for h in HOURS[:4]],
            [InlineKeyboardButton(text=f"{h}:00", callback_data=f"sum_set_hour_{h}") for h in HOURS[4:]],
        ]
    )


_CURRENCIES = [
    ("RUB", "🇷🇺 ₽"),
    ("USD", "🇺🇸 $"),
    ("EUR", "🇪🇺 €"),
    ("GBP", "🇬🇧 £"),
    ("CNY", "🇨🇳 ¥"),
    ("TRY", "🇹🇷 ₺"),
    ("UAH", "🇺🇦 ₴"),
    ("KZT", "🇰🇿 ₸"),
    ("BYN", "🇧🇾 Br"),
    ("GEL", "🇬🇪 ₾"),
    ("AED", "🇦🇪 د.إ"),
    ("UZS", "🇺🇿 сўм"),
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
    return InlineKeyboardMarkup(
        inline_keyboard=[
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
        ]
    )


def confirm_currency_kb() -> InlineKeyboardMarkup:
    """Currency picker used during transaction confirmation."""
    rows = _currency_rows("txn_setcur_")
    rows.append([InlineKeyboardButton(text="◀️ Назад", callback_data="txn_back_to_confirm")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def confirm_transaction_kb(
    txn_type: str,
    in_family: bool = False,
    is_family_txn: bool = False,
    expanded: bool = False,
    batch_mode: bool = False,
) -> InlineKeyboardMarkup:
    if batch_mode:
        rows = [[InlineKeyboardButton(text="◀️ Готово — к списку", callback_data="txn_batch_done")]]
    else:
        rows = [
            [
                InlineKeyboardButton(text="✅ Сохранить", callback_data="txn_save"),
                InlineKeyboardButton(text="❌ Отмена", callback_data="txn_cancel"),
            ],
        ]
    if not expanded:
        rows.append([InlineKeyboardButton(text="✏️ Изменить", callback_data="txn_expand_edit")])
    else:
        toggle_label = "🔄 → Расход" if txn_type == "income" else "🔄 → Доход"
        rows.append(
            [
                InlineKeyboardButton(text="🏷 Категория", callback_data="txn_change_cat"),
                InlineKeyboardButton(text=toggle_label, callback_data="txn_toggle_type"),
            ]
        )
        rows.append(
            [
                InlineKeyboardButton(text="💰 Сумма", callback_data="txn_edit_amount"),
                InlineKeyboardButton(text="📝 Описание", callback_data="txn_edit_desc"),
            ]
        )
        rows.append(
            [
                InlineKeyboardButton(text="📅 Дата", callback_data="txn_edit_date"),
                InlineKeyboardButton(text="💱 Валюта", callback_data="txn_change_currency"),
            ]
        )
        if in_family:
            label = "👨‍👩‍👧 В группу ✓" if is_family_txn else "👤 Личный ✓"
            rows.append([InlineKeyboardButton(text=label, callback_data="txn_toggle_family")])
        rows.append([InlineKeyboardButton(text="▲ Свернуть", callback_data="txn_collapse_edit")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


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
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="↩️ Отменить запись", callback_data=f"txn_undo_{txn_id}"),
            ]
        ]
    )


def delete_last_preview_kb(txn_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="🗑 Да, удалить", callback_data=f"del_last_yes_{txn_id}"),
                InlineKeyboardButton(text="Нет", callback_data="settings_back"),
            ]
        ]
    )


def rec_delete_confirm_kb(payment_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="🗑 Да, удалить", callback_data=f"rec_del_yes_{payment_id}"),
                InlineKeyboardButton(text="Нет", callback_data="rec_del_cancel"),
            ]
        ]
    )


def rec_info_kb(payment_id: int, is_active: bool) -> InlineKeyboardMarkup:
    toggle_text = "⏸ Приостановить" if is_active else "▶️ Возобновить"
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text=toggle_text, callback_data=f"rec_toggle_{payment_id}")],
            [InlineKeyboardButton(text="🗑 Удалить", callback_data=f"rec_del_{payment_id}")],
            [InlineKeyboardButton(text="◀️ К списку", callback_data="rec_list_back")],
        ]
    )


def edit_txn_field_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="💰 Сумма", callback_data="edit_f_amount"),
                InlineKeyboardButton(text="🏷 Категория", callback_data="edit_f_cat"),
            ],
            [InlineKeyboardButton(text="📝 Описание", callback_data="edit_f_desc")],
            [InlineKeyboardButton(text="◀️ Назад", callback_data="edit_f_back")],
        ]
    )


def import_confirm_kb(
    count: int,
    bank: str,
    in_family: bool = False,
    is_family_txn: bool = False,
) -> InlineKeyboardMarkup:
    rows = [
        [
            InlineKeyboardButton(text=f"✅ Импортировать {count} записей", callback_data="import_confirm"),
            InlineKeyboardButton(text="❌ Отмена", callback_data="import_cancel"),
        ],
    ]
    if in_family:
        label = "👨‍👩‍👧 В группу ✓" if is_family_txn else "👤 Личный ✓"
        rows.append([InlineKeyboardButton(text=label, callback_data="import_toggle_family")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def budget_list_kb(
    budgets: list[dict],
    expense_cats: list[str],
    in_family: bool = False,
    family_mode: bool = True,
) -> InlineKeyboardMarkup:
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
        rows.append(
            [
                InlineKeyboardButton(
                    text=f"{icon} {b['category']}: {int(b['spent'])}/{int(b['limit'])}",
                    callback_data=f"bdg_view_{b['category'][:20]}",
                )
            ]
        )
    if expense_cats:
        rows.append([InlineKeyboardButton(text="➕ Добавить бюджет", callback_data="bdg_add")])
    if in_family:
        label = "👤 Личный режим" if not family_mode else "👨‍👩‍👧 Режим группы"
        rows.append([InlineKeyboardButton(text=label, callback_data="fm_toggle_bdg")])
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
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="✏️ Изменить лимит", callback_data=f"bdg_edit_{category[:20]}")],
            [InlineKeyboardButton(text="🗑 Удалить бюджет", callback_data=f"bdg_del_{category[:20]}")],
            [InlineKeyboardButton(text="◀️ К списку", callback_data="bdg_back")],
        ]
    )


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


def templates_kb(templates: list[dict], currency: str) -> InlineKeyboardMarkup:
    """Show user's quick templates.
    templates: [{"id": int, "amount": float, "category": str, "description": str|None, "type": str}]
    """
    from utils.helpers import format_amount

    rows = []
    for t in templates:
        emoji = "📉" if t["type"] == "expense" else "📈"
        label = t.get("description") or t["category"]
        text = f"{emoji} {label} · {format_amount(t['amount'], currency)}"
        rows.append(
            [
                InlineKeyboardButton(text=text, callback_data=f"tpl_use_{t['id']}"),
                InlineKeyboardButton(text="❌", callback_data=f"tpl_del_{t['id']}"),
            ]
        )
    rows.append([InlineKeyboardButton(text="➕ Добавить шаблон", callback_data="tpl_add")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def tpl_confirm_save_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="✅ Сохранить шаблон", callback_data="tpl_save_yes"),
                InlineKeyboardButton(text="❌ Отмена", callback_data="tpl_save_no"),
            ]
        ]
    )


def tpl_delete_confirm_kb(tpl_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="🗑 Да, удалить", callback_data=f"tpl_del_yes_{tpl_id}"),
                InlineKeyboardButton(text="Нет", callback_data="tpl_back"),
            ]
        ]
    )


REMINDER_HOURS = [18, 19, 20, 21, 22]


def reminder_settings_kb(enabled: bool, hour: int) -> InlineKeyboardMarkup:
    toggle = "✅ Включены" if enabled else "⏸ Выключены"
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text=toggle, callback_data="rem_toggle")],
            [InlineKeyboardButton(text=f"⏰ Время: {hour}:00", callback_data="rem_hour")],
            [InlineKeyboardButton(text="◀️ Назад", callback_data="settings_back")],
        ]
    )


def reminder_hour_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text=f"{h}:00", callback_data=f"rem_set_hour_{h}") for h in REMINDER_HOURS]
        ]
    )


def family_main_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="➕ Создать группу", callback_data="family_create")],
            [InlineKeyboardButton(text="🔗 Присоединиться по коду", callback_data="family_join")],
            [InlineKeyboardButton(text="◀️ Назад", callback_data="settings_back")],
        ]
    )


def family_members_kb(members: list[dict], is_owner: bool, current_user_id: int) -> InlineKeyboardMarkup:
    rows = []
    if is_owner:
        for m in members:
            if m["user_id"] != current_user_id:
                rows.append(
                    [
                        InlineKeyboardButton(
                            text=f"❌ Исключить @{m['name']}",
                            callback_data=f"family_kick_{m['user_id']}",
                        )
                    ]
                )
        rows.append([InlineKeyboardButton(text="🔄 Обновить код", callback_data="family_new_code")])
    rows.append([InlineKeyboardButton(text="🚪 Покинуть группу", callback_data="family_leave")])
    rows.append([InlineKeyboardButton(text="◀️ Назад", callback_data="settings_back")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


_NUM_EMOJIS = ["1️⃣", "2️⃣", "3️⃣", "4️⃣", "5️⃣", "6️⃣", "7️⃣", "8️⃣", "9️⃣", "🔟"]


def history_number_buttons(transactions: list, page: int, flt: str) -> list[list[InlineKeyboardButton]]:
    """Build rows of numbered buttons for history items."""
    rows: list[list[InlineKeyboardButton]] = []
    row: list[InlineKeyboardButton] = []
    for i, txn in enumerate(transactions):
        emoji = _NUM_EMOJIS[i] if i < len(_NUM_EMOJIS) else str(i + 1)
        row.append(InlineKeyboardButton(text=emoji, callback_data=f"hd_{txn.id}_{page}_{flt}"))
        if len(row) == 5:
            rows.append(row)
            row = []
    if row:
        rows.append(row)
    return rows


def history_detail_kb(txn_id: int, page: int, flt: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="✏️ Редактировать", callback_data=f"edit_txn_{txn_id}_{page}_{flt}"),
                InlineKeyboardButton(text="🗑 Удалить", callback_data=f"del_confirm_{txn_id}_{page}_{flt}"),
            ],
            [InlineKeyboardButton(text="◀️ К списку", callback_data=f"hp_{page}_{flt}")],
        ]
    )


def del_confirm_kb(txn_id: int, page: int, flt: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="🗑 Да, удалить", callback_data=f"del_txn_{txn_id}_{page}_{flt}"),
                InlineKeyboardButton(text="Нет", callback_data=f"hp_{page}_{flt}"),
            ],
        ]
    )
