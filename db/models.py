from datetime import datetime

from sqlalchemy import BigInteger, Boolean, DateTime, Float, String, ForeignKey, func
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    pass


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)  # Telegram ID
    username: Mapped[str | None] = mapped_column(String(64), nullable=True)
    currency: Mapped[str] = mapped_column(String(3), default="RUB")
    monthly_limit: Mapped[float | None] = mapped_column(Float, nullable=True)
    family_mode: Mapped[bool] = mapped_column(Boolean, default=True, server_default="1")
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())

    is_premium: Mapped[bool] = mapped_column(Boolean, default=False, server_default="0")
    premium_until: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    ai_requests_used: Mapped[int] = mapped_column(default=0, server_default="0")
    voice_requests_used: Mapped[int] = mapped_column(default=0, server_default="0")
    usage_month: Mapped[str | None] = mapped_column(String(7), nullable=True)  # "YYYY-MM"

    transactions: Mapped[list["Transaction"]] = relationship(back_populates="user")
    recurring_payments: Mapped[list["RecurringPayment"]] = relationship(back_populates="user")


class Transaction(Base):
    __tablename__ = "transactions"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id"))
    amount: Mapped[float] = mapped_column(Float)
    category: Mapped[str] = mapped_column(String(32))
    description: Mapped[str | None] = mapped_column(String(256), nullable=True)
    type: Mapped[str] = mapped_column(String(7))  # income / expense
    is_family: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())

    user: Mapped["User"] = relationship(back_populates="transactions")


class RecurringPayment(Base):
    __tablename__ = "recurring_payments"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id"))
    amount: Mapped[float] = mapped_column(Float)
    category: Mapped[str] = mapped_column(String(32))
    description: Mapped[str | None] = mapped_column(String(256), nullable=True)
    type: Mapped[str] = mapped_column(String(7))       # income / expense
    period: Mapped[str] = mapped_column(String(10))    # monthly / weekly
    day: Mapped[int] = mapped_column()                 # день месяца (1-31) или день недели (0=пн)
    next_run: Mapped[datetime] = mapped_column(DateTime)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)

    user: Mapped["User"] = relationship(back_populates="recurring_payments")


class UserCategory(Base):
    __tablename__ = "user_categories"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id"))
    name: Mapped[str] = mapped_column(String(32))
    type: Mapped[str] = mapped_column(String(7))  # income / expense


class FamilyGroup(Base):
    __tablename__ = "family_groups"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(64), default="Семья")
    invite_code: Mapped[str] = mapped_column(String(16), unique=True)
    owner_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class FamilyMember(Base):
    __tablename__ = "family_members"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    group_id: Mapped[int] = mapped_column(ForeignKey("family_groups.id"))
    user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id"), unique=True)
    joined_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class CategoryBudget(Base):
    __tablename__ = "category_budgets"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id"))
    category: Mapped[str] = mapped_column(String(32))
    monthly_limit: Mapped[float] = mapped_column(Float)
    is_family: Mapped[bool] = mapped_column(Boolean, default=False, server_default="0")


class SummarySettings(Base):
    __tablename__ = "summary_settings"

    user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id"), primary_key=True)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    period: Mapped[str] = mapped_column(String(10), default="weekly")   # weekly / monthly
    day: Mapped[int] = mapped_column(default=0)                         # 0=пн для weekly, 1-31 для monthly
    hour: Mapped[int] = mapped_column(default=9)                        # час отправки
    last_sent: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class QuickTemplate(Base):
    __tablename__ = "quick_templates"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id"))
    amount: Mapped[float] = mapped_column(Float)
    category: Mapped[str] = mapped_column(String(32))
    description: Mapped[str | None] = mapped_column(String(256), nullable=True)
    type: Mapped[str] = mapped_column(String(7))  # income / expense


class ReminderSettings(Base):
    __tablename__ = "reminder_settings"

    user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id"), primary_key=True)
    enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    hour: Mapped[int] = mapped_column(default=21)                       # час напоминания (по умолчанию 21:00)
    last_sent: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
