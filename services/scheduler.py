import asyncio
import calendar
import logging
from datetime import datetime, timedelta

from aiogram import Bot
from aiogram.types import BufferedInputFile
from sqlalchemy import select

from db.engine import async_session
from db.models import RecurringPayment, ReminderSettings, SummarySettings, Transaction
from services.summary import generate_summary

logger = logging.getLogger(__name__)


# ---------- Регулярные платежи ----------

def next_run_monthly(day: int) -> datetime:
    now = datetime.now()
    last_day = calendar.monthrange(now.year, now.month)[1]
    try:
        candidate = now.replace(day=min(day, last_day), hour=0, minute=0, second=0, microsecond=0)
    except ValueError:
        candidate = now.replace(day=last_day, hour=0, minute=0, second=0, microsecond=0)

    if candidate <= now:
        month = now.month + 1 if now.month < 12 else 1
        year = now.year if now.month < 12 else now.year + 1
        last_day = calendar.monthrange(year, month)[1]
        candidate = now.replace(year=year, month=month, day=min(day, last_day),
                                hour=0, minute=0, second=0, microsecond=0)
    return candidate


def next_run_weekly(day_of_week: int) -> datetime:
    now = datetime.now()
    days_ahead = (day_of_week - now.weekday()) % 7 or 7
    return (now + timedelta(days=days_ahead)).replace(hour=0, minute=0, second=0, microsecond=0)


def compute_next_run(period: str, day: int) -> datetime:
    if period == "monthly":
        return next_run_monthly(day)
    return next_run_weekly(day)


async def process_recurring():
    now = datetime.now()
    async with async_session() as session:
        rows = await session.execute(
            select(RecurringPayment).where(
                RecurringPayment.is_active == True,
                RecurringPayment.next_run <= now,
            )
        )
        payments = rows.scalars().all()

        for payment in payments:
            txn = Transaction(
                user_id=payment.user_id,
                amount=payment.amount,
                category=payment.category,
                description=payment.description,
                type=payment.type,
            )
            session.add(txn)
            payment.next_run = compute_next_run(payment.period, payment.day)
            logger.info("Регулярный платёж: user=%s %s %s", payment.user_id, payment.description, payment.amount)

        await session.commit()


# ---------- Автосводки ----------

def _should_send(settings: SummarySettings, now: datetime) -> bool:
    if not settings.enabled:
        return False
    if now.hour < settings.hour:
        return False

    if settings.period == "weekly":
        if now.weekday() != settings.day:
            return False
        if settings.last_sent and (now - settings.last_sent).days < 6:
            return False
    else:  # monthly
        if now.day != settings.day:
            return False
        if settings.last_sent and (now - settings.last_sent).days < 28:
            return False

    return True


async def send_scheduled_summaries(bot: Bot):
    now = datetime.now()
    async with async_session() as session:
        rows = await session.execute(select(SummarySettings))
        all_settings = rows.scalars().all()

        for s in all_settings:
            if not _should_send(s, now):
                continue
            try:
                text, chart = await generate_summary(s.user_id, s.period)
                if chart:
                    await bot.send_photo(
                        s.user_id,
                        photo=BufferedInputFile(chart.read(), filename="summary.png"),
                        caption=text,
                    )
                else:
                    await bot.send_message(s.user_id, text)

                s.last_sent = now
                logger.info("Сводка отправлена: user=%s period=%s", s.user_id, s.period)
            except Exception as e:
                logger.error("Ошибка отправки сводки user=%s: %s", s.user_id, e)

        await session.commit()


# ---------- Напоминания о вводе ----------

async def send_reminders(bot: Bot):
    """Send evening reminders to users who haven't recorded any transactions today."""
    now = datetime.now()
    today_start = now.replace(hour=0, minute=0, second=0, microsecond=0)

    async with async_session() as session:
        rows = await session.execute(select(ReminderSettings))
        all_reminders = rows.scalars().all()

        for r in all_reminders:
            if not r.enabled:
                continue
            if now.hour < r.hour:
                continue
            # Don't send twice in the same day
            if r.last_sent and r.last_sent >= today_start:
                continue

            # Check if user has any transactions today
            txn_count = await session.execute(
                select(Transaction.id).where(
                    Transaction.user_id == r.user_id,
                    Transaction.created_at >= today_start,
                ).limit(1)
            )
            if txn_count.scalar_one_or_none() is not None:
                # Has transactions today — no reminder needed
                r.last_sent = now
                continue

            try:
                await bot.send_message(
                    r.user_id,
                    "🔔 Вы сегодня не записали ни одной траты. Забыли?\n\n"
                    "Напишите любую трату текстом или используйте ⚡ Шаблоны для быстрого ввода.",
                )
                r.last_sent = now
                logger.info("Напоминание отправлено: user=%s", r.user_id)
            except Exception as e:
                logger.error("Ошибка отправки напоминания user=%s: %s", r.user_id, e)

        await session.commit()


# ---------- Главный цикл ----------

async def scheduler_loop(bot: Bot):
    while True:
        try:
            await process_recurring()
            await send_scheduled_summaries(bot)
            await send_reminders(bot)
        except Exception as e:
            logger.error("Ошибка планировщика: %s", e)
        await asyncio.sleep(1800)  # каждые 30 минут
