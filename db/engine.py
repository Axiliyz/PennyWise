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
