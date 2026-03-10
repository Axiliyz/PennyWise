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
