"""Freemium limits for PennyWise.

Free tier:
- 30 AI text parse requests per month
- 3 voice transcriptions per month
- 2 recurring payments max
- 3 quick templates max
- History limited to last 3 months
- No Excel export, PDF import, family budget, category budgets, auto-summary

Premium: unlimited everything.

Monthly counters reset automatically on first usage in a new calendar month
(checked via User.usage_month field in YYYY-MM format).
"""
from datetime import datetime

from sqlalchemy.ext.asyncio import AsyncSession

from db.engine import async_session
from db.models import User, RecurringPayment, QuickTemplate
from sqlalchemy import select, func


# ── Limits ────────────────────────────────────────────────────────────────────
FREE_AI_LIMIT = 30
FREE_VOICE_LIMIT = 3
FREE_RECURRING_LIMIT = 2
FREE_TEMPLATES_LIMIT = 3
FREE_HISTORY_MONTHS = 3

# ── Pricing ───────────────────────────────────────────────────────────────────
PREMIUM_MONTHLY_PRICE = 249    # ₽/мес
PREMIUM_YEARLY_PRICE = 1890    # ₽/год (экономия 1098 ₽ vs 249×12)
PREMIUM_YEARLY_EFFECTIVE_MONTHLY = PREMIUM_YEARLY_PRICE // 12  # ≈ 157 ₽/мес


# ── Premium check ─────────────────────────────────────────────────────────────
def is_premium(user: User | None) -> bool:
    if not user or not user.is_premium:
        return False
    if user.premium_until and user.premium_until < datetime.now():
        return False
    return True


def _current_month() -> str:
    return datetime.now().strftime("%Y-%m")


async def _ensure_month(user: User) -> None:
    """Reset monthly counters if user's stored month is stale."""
    now_m = _current_month()
    if user.usage_month != now_m:
        user.usage_month = now_m
        user.ai_requests_used = 0
        user.voice_requests_used = 0


async def _get_or_create_user(session: AsyncSession, user_id: int, username: str | None = None) -> User:
    user = await session.get(User, user_id)
    if not user:
        user = User(id=user_id, username=username)
        session.add(user)
        await session.flush()
    return user


# ── AI text limit ─────────────────────────────────────────────────────────────
async def check_and_use_ai(user_id: int, username: str | None = None) -> tuple[bool, int, int]:
    """Returns (allowed, used_after_increment, limit).

    If allowed=False, used/limit describe current state (counter NOT incremented).
    If allowed=True, counter is incremented and committed.
    Premium users: always allowed, returns (True, 0, 0).
    """
    async with async_session() as session:
        user = await _get_or_create_user(session, user_id, username)
        if is_premium(user):
            return True, 0, 0

        await _ensure_month(user)
        if user.ai_requests_used >= FREE_AI_LIMIT:
            await session.commit()
            return False, user.ai_requests_used, FREE_AI_LIMIT

        user.ai_requests_used += 1
        used = user.ai_requests_used
        await session.commit()
        return True, used, FREE_AI_LIMIT


async def check_and_use_voice(user_id: int, username: str | None = None) -> tuple[bool, int, int]:
    """Same as check_and_use_ai but for voice transcriptions."""
    async with async_session() as session:
        user = await _get_or_create_user(session, user_id, username)
        if is_premium(user):
            return True, 0, 0

        await _ensure_month(user)
        if user.voice_requests_used >= FREE_VOICE_LIMIT:
            await session.commit()
            return False, user.voice_requests_used, FREE_VOICE_LIMIT

        user.voice_requests_used += 1
        used = user.voice_requests_used
        await session.commit()
        return True, used, FREE_VOICE_LIMIT


# ── Feature gates (no counter) ────────────────────────────────────────────────
async def check_premium_feature(user_id: int) -> bool:
    """Return True if user may use a premium-only feature (export, PDF, family, etc.)."""
    async with async_session() as session:
        user = await session.get(User, user_id)
        return is_premium(user)


async def check_recurring_limit(user_id: int) -> tuple[bool, int, int]:
    """Check if user can add another recurring payment.
    Returns (allowed, current_count, limit)."""
    async with async_session() as session:
        user = await session.get(User, user_id)
        if is_premium(user):
            return True, 0, 0
        result = await session.execute(
            select(func.count(RecurringPayment.id)).where(
                RecurringPayment.user_id == user_id
            )
        )
        count = result.scalar() or 0
        return count < FREE_RECURRING_LIMIT, count, FREE_RECURRING_LIMIT


async def check_templates_limit(user_id: int) -> tuple[bool, int, int]:
    """Check if user can add another quick template.
    Returns (allowed, current_count, limit)."""
    async with async_session() as session:
        user = await session.get(User, user_id)
        if is_premium(user):
            return True, 0, 0
        result = await session.execute(
            select(func.count(QuickTemplate.id)).where(
                QuickTemplate.user_id == user_id
            )
        )
        count = result.scalar() or 0
        return count < FREE_TEMPLATES_LIMIT, count, FREE_TEMPLATES_LIMIT


# ── Usage snapshot for /premium command ───────────────────────────────────────
async def get_usage_snapshot(user_id: int) -> dict:
    async with async_session() as session:
        user = await session.get(User, user_id)
        if not user:
            return {
                "is_premium": False,
                "premium_until": None,
                "ai_used": 0,
                "ai_limit": FREE_AI_LIMIT,
                "voice_used": 0,
                "voice_limit": FREE_VOICE_LIMIT,
                "recurring_count": 0,
                "recurring_limit": FREE_RECURRING_LIMIT,
            }

        await _ensure_month(user)
        await session.commit()

        result = await session.execute(
            select(func.count(RecurringPayment.id)).where(
                RecurringPayment.user_id == user_id
            )
        )
        rec_count = result.scalar() or 0

        return {
            "is_premium": is_premium(user),
            "premium_until": user.premium_until,
            "ai_used": user.ai_requests_used,
            "ai_limit": FREE_AI_LIMIT,
            "voice_used": user.voice_requests_used,
            "voice_limit": FREE_VOICE_LIMIT,
            "recurring_count": rec_count,
            "recurring_limit": FREE_RECURRING_LIMIT,
        }


# ── UI helpers ────────────────────────────────────────────────────────────────
UPGRADE_CTA = "💎 Оформить PennyWise Premium: /premium"


def ai_limit_message(used: int, limit: int) -> str:
    return (
        f"🚫 Лимит бесплатных AI-запросов исчерпан ({used}/{limit} за этот месяц).\n\n"
        f"💡 В PennyWise Premium:\n"
        f"• безлимитные AI-запросы\n"
        f"• голосовой ввод без ограничений\n"
        f"• экспорт в Excel и импорт PDF\n"
        f"• семейный бюджет и бюджеты по категориям\n\n"
        f"{UPGRADE_CTA}"
    )


def voice_limit_message(used: int, limit: int) -> str:
    return (
        f"🚫 Лимит голосовых транзакций исчерпан ({used}/{limit} за этот месяц).\n\n"
        f"В бесплатной версии доступно {limit} голосовых сообщения в месяц.\n"
        f"Попробуй ввести транзакцию текстом.\n\n"
        f"{UPGRADE_CTA}"
    )


def recurring_limit_message(count: int, limit: int) -> str:
    return (
        f"🚫 Достигнут лимит регулярных платежей ({count}/{limit}).\n\n"
        f"В бесплатной версии доступно не более {limit} регулярных платежей.\n"
        f"Удали один из существующих, чтобы добавить новый.\n\n"
        f"{UPGRADE_CTA}"
    )


def templates_limit_message(count: int, limit: int) -> str:
    return (
        f"🚫 Достигнут лимит шаблонов ({count}/{limit}).\n\n"
        f"В бесплатной версии доступно не более {limit} шаблонов.\n"
        f"Удали один из существующих, чтобы добавить новый.\n\n"
        f"{UPGRADE_CTA}"
    )


def premium_only_message(feature: str) -> str:
    return (
        f"💎 Функция «{feature}» доступна только в PennyWise Premium.\n\n"
        f"{UPGRADE_CTA}"
    )
