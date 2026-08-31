from sqlalchemy import text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from config import DATABASE_URL
from db.models import Base

engine = create_async_engine(DATABASE_URL, echo=False)
async_session = async_sessionmaker(engine, expire_on_commit=False)


def _run_migrations(conn):
    """Add missing columns to existing tables."""
    result = conn.execute(text("PRAGMA table_info(transactions)"))
    columns = [row[1] for row in result]
    if "is_family" not in columns:
        conn.execute(
            text("ALTER TABLE transactions ADD COLUMN is_family BOOLEAN DEFAULT 0")
        )

    result = conn.execute(text("PRAGMA table_info(users)"))
    columns = [row[1] for row in result]
    if "family_mode" not in columns:
        conn.execute(
            text("ALTER TABLE users ADD COLUMN family_mode BOOLEAN DEFAULT 1")
        )
    if "is_premium" not in columns:
        conn.execute(text("ALTER TABLE users ADD COLUMN is_premium BOOLEAN DEFAULT 0"))
    if "premium_until" not in columns:
        conn.execute(text("ALTER TABLE users ADD COLUMN premium_until DATETIME"))
    if "ai_requests_used" not in columns:
        conn.execute(text("ALTER TABLE users ADD COLUMN ai_requests_used INTEGER DEFAULT 0"))
    if "voice_requests_used" not in columns:
        conn.execute(text("ALTER TABLE users ADD COLUMN voice_requests_used INTEGER DEFAULT 0"))
    if "usage_month" not in columns:
        conn.execute(text("ALTER TABLE users ADD COLUMN usage_month VARCHAR(7)"))

    result = conn.execute(text("PRAGMA table_info(category_budgets)"))
    columns = [row[1] for row in result]
    if "is_family" not in columns:
        conn.execute(
            text("ALTER TABLE category_budgets ADD COLUMN is_family BOOLEAN DEFAULT 0")
        )


async def init_db():
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
        await conn.run_sync(_run_migrations)
