from config import CURRENCY_SYMBOLS

# Default categories seeded for every new user.
# Each tuple: (name, type)  type = "expense" | "income"
DEFAULT_CATEGORIES_SEED: list[tuple[str, str]] = [
    ("Еда", "expense"),
    ("Транспорт", "expense"),
    ("Жилье", "expense"),
    ("Развлечения", "expense"),
    ("Шоппинг", "expense"),
    ("Здоровье", "expense"),
    ("Услуги", "expense"),
    ("Перевод от меня", "expense"),
    ("Прочее", "expense"),
    ("Зарплата", "income"),
    ("Перевод мне", "income"),
]


def format_amount(amount: float, currency: str = "RUB") -> str:
    symbol = CURRENCY_SYMBOLS.get(currency, currency)
    if amount == int(amount):
        return f"{int(amount)} {symbol}"
    return f"{amount:.2f} {symbol}"


async def seed_default_categories(user_id: int, session) -> None:
    """Insert default categories for a user. Call inside an open session."""
    from db.models import UserCategory

    for name, cat_type in DEFAULT_CATEGORIES_SEED:
        session.add(UserCategory(user_id=user_id, name=name, type=cat_type))


async def ensure_default_categories(user_id: int, session) -> None:
    """Add any missing default categories for an existing user."""
    from sqlalchemy import select
    from db.models import UserCategory

    result = await session.execute(
        select(UserCategory.name).where(UserCategory.user_id == user_id)
    )
    existing = {row[0] for row in result.all()}

    added = False
    for name, cat_type in DEFAULT_CATEGORIES_SEED:
        if name not in existing:
            session.add(UserCategory(user_id=user_id, name=name, type=cat_type))
            added = True

    if added:
        await session.flush()


async def get_user_categories(user_id: int) -> list[dict]:
    from sqlalchemy import select
    from db.engine import async_session
    from db.models import UserCategory

    async with async_session() as session:
        result = await session.execute(
            select(UserCategory).where(UserCategory.user_id == user_id)
        )
        cats = result.scalars().all()
    return [{"name": c.name, "type": c.type} for c in cats]


async def get_family_ids(user_id: int, session=None, *, family_mode: bool = True) -> list[int]:
    """Return user IDs in the same family group, or [user_id] if solo.

    If family_mode=False, always returns [user_id] (personal view).
    """
    if not family_mode:
        return [user_id]

    from sqlalchemy import select
    from db.models import FamilyMember

    async def _impl(s):
        result = await s.execute(
            select(FamilyMember.group_id).where(FamilyMember.user_id == user_id)
        )
        group_id = result.scalar_one_or_none()
        if not group_id:
            return [user_id]
        result = await s.execute(
            select(FamilyMember.user_id).where(FamilyMember.group_id == group_id)
        )
        return [row[0] for row in result.all()]

    if session:
        return await _impl(session)
    from db.engine import async_session
    async with async_session() as s:
        return await _impl(s)


async def family_txn_filter(user_id: int, session=None, *, family_mode: bool = True):
    """Return SQLAlchemy WHERE clause for family-aware transaction queries.

    Solo user: all own transactions.
    Family user, personal mode: own transactions with is_family=False.
    Family user, group mode: all family members' transactions with is_family=True.
    """
    from sqlalchemy import and_
    from db.models import Transaction

    # Always check real family membership
    all_family_ids = await get_family_ids(user_id, session, family_mode=True)
    in_family = len(all_family_ids) > 1

    if not in_family:
        return Transaction.user_id == user_id

    if not family_mode:
        # Personal account: only own non-family transactions
        return and_(Transaction.user_id == user_id, Transaction.is_family == False)

    # Group account: family transactions from all members
    return and_(Transaction.user_id.in_(all_family_ids), Transaction.is_family == True)
