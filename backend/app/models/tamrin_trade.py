"""Manually recorded Tamrin Australian share trades."""

from sqlalchemy import Boolean, CheckConstraint, Column, Date, DateTime, Float, Integer, String, Text
from sqlalchemy.sql import func

from ..database import Base


class TamrinTrade(Base):
    __tablename__ = "tamrin_trades"

    id = Column(Integer, primary_key=True)
    symbol = Column(String(20), nullable=False, index=True)
    status = Column(String(10), nullable=False, default="open", index=True)
    entry_date = Column(Date, nullable=False)
    entry_price = Column(Float, nullable=False)
    quantity = Column(Integer, nullable=False)
    entry_atr14 = Column(Float, nullable=False)
    initial_stop = Column(Float, nullable=False)
    account_equity = Column(Float, nullable=False)
    manual_review_confirmed = Column(Boolean, nullable=False, default=True)
    notes = Column(Text, nullable=True)
    exit_date = Column(Date, nullable=True)
    exit_price = Column(Float, nullable=True)
    exit_reason = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )

    __table_args__ = (
        CheckConstraint("status IN ('open', 'closed')", name="ck_tamrin_trades_status"),
        CheckConstraint("entry_price > 0", name="ck_tamrin_trades_entry_price"),
        CheckConstraint("quantity > 0", name="ck_tamrin_trades_quantity"),
        CheckConstraint("entry_atr14 > 0", name="ck_tamrin_trades_entry_atr14"),
        CheckConstraint("initial_stop > 0", name="ck_tamrin_trades_initial_stop"),
        CheckConstraint("account_equity > 0", name="ck_tamrin_trades_account_equity"),
        CheckConstraint(
            "(status = 'open' AND exit_date IS NULL AND exit_price IS NULL) OR "
            "(status = 'closed' AND exit_date IS NOT NULL AND exit_price > 0)",
            name="ck_tamrin_trades_close_fields",
        ),
    )
