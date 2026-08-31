from aiogram import Router, F
from aiogram.filters import Command
from aiogram.types import Message, CallbackQuery

from services.limits import (
    get_usage_snapshot,
    PREMIUM_MONTHLY_PRICE,
    PREMIUM_YEARLY_PRICE,
    PREMIUM_YEARLY_EFFECTIVE_MONTHLY,
    FREE_TEMPLATES_LIMIT,
    FREE_HISTORY_MONTHS,
)

router = Router()


def _format_status(snap: dict) -> str:
    if snap["is_premium"]:
        until = snap["premium_until"]
        until_str = until.strftime("%d.%m.%Y") if until else "бессрочно"
        return (
            "💎 <b>PennyWise Premium</b>\n\n"
            f"✅ Статус: активен (до {until_str})\n\n"
            "Доступно всё без ограничений:\n"
            "• безлимитные AI-запросы и голосовой ввод\n"
            "• экспорт в Excel и импорт PDF\n"
            "• семейный бюджет\n"
            "• бюджеты по категориям\n"
            "• автосводка\n"
            "• неограниченные регулярные платежи и шаблоны\n"
            "• полная история транзакций\n\n"
            "Спасибо, что поддерживаешь проект! 🙏"
        )

    ai_used = snap["ai_used"]
    ai_limit = snap["ai_limit"]
    voice_used = snap["voice_used"]
    voice_limit = snap["voice_limit"]
    rec_count = snap["recurring_count"]
    rec_limit = snap["recurring_limit"]

    yearly_savings = PREMIUM_MONTHLY_PRICE * 12 - PREMIUM_YEARLY_PRICE
    yearly_discount_pct = round(yearly_savings / (PREMIUM_MONTHLY_PRICE * 12) * 100)

    return (
        "🆓 <b>Бесплатный тариф</b>\n\n"
        "📊 Использование в этом месяце:\n"
        f"• AI-запросы: {ai_used}/{ai_limit}\n"
        f"• Голосовые: {voice_used}/{voice_limit}\n"
        f"• Регулярные платежи: {rec_count}/{rec_limit}\n"
        f"• Шаблоны: до {FREE_TEMPLATES_LIMIT}\n"
        f"• История: последние {FREE_HISTORY_MONTHS} месяца\n\n"
        "💎 <b>В PennyWise Premium:</b>\n"
        "• безлимитные AI-запросы и голосовой ввод\n"
        "• экспорт в Excel и импорт PDF-выписок\n"
        "• семейный бюджет (общий на всю семью)\n"
        "• бюджеты по категориям\n"
        "• автосводка (еженедельно/ежемесячно)\n"
        "• неограниченные регулярные платежи и шаблоны\n"
        "• полная история транзакций\n\n"
        "💰 <b>Цены:</b>\n"
        f"• {PREMIUM_MONTHLY_PRICE} ₽/мес\n"
        f"• <b>{PREMIUM_YEARLY_PRICE} ₽/год</b> "
        f"(≈ {PREMIUM_YEARLY_EFFECTIVE_MONTHLY} ₽/мес, "
        f"экономия {yearly_savings} ₽ / −{yearly_discount_pct}%)\n\n"
        "💎 Оформить подписку: /buy"
    )


@router.message(Command("premium"))
async def cmd_premium(message: Message):
    snap = await get_usage_snapshot(message.from_user.id)
    await message.answer(_format_status(snap), parse_mode="HTML")


@router.callback_query(F.data == "menu_premium")
async def cb_premium(callback: CallbackQuery):
    snap = await get_usage_snapshot(callback.from_user.id)
    await callback.message.answer(_format_status(snap), parse_mode="HTML")
    await callback.answer()


@router.message(Command("buy"))
async def cmd_buy(message: Message):
    await message.answer(
        "💎 <b>Оформление PennyWise Premium</b>\n\n"
        f"• {PREMIUM_MONTHLY_PRICE} ₽/мес\n"
        f"• {PREMIUM_YEARLY_PRICE} ₽/год\n\n"
        "Приём оплаты через Telegram Payments скоро будет подключён.\n"
        "А пока напиши @programmer0555 — активируем вручную.",
        parse_mode="HTML",
    )
