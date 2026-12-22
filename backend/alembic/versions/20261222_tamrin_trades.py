"""Persist manually opened and closed Tamrin share trades."""

from __future__ import annotations

import sqlalchemy as sa

from alembic import op

revision = "20261222_tamrin_trades"
down_revision = "20261216_0092"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "tamrin_trades",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("symbol", sa.String(length=20), nullable=False),
        sa.Column("status", sa.String(length=10), nullable=False, server_default="open"),
        sa.Column("entry_date", sa.Date(), nullable=False),
        sa.Column("entry_price", sa.Float(), nullable=False),
        sa.Column("quantity", sa.Integer(), nullable=False),
        sa.Column("entry_atr14", sa.Float(), nullable=False),
        sa.Column("initial_stop", sa.Float(), nullable=False),
        sa.Column("account_equity", sa.Float(), nullable=False),
        sa.Column("manual_review_confirmed", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("exit_date", sa.Date(), nullable=True),
        sa.Column("exit_price", sa.Float(), nullable=True),
        sa.Column("exit_reason", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.CheckConstraint("status IN ('open', 'closed')", name="ck_tamrin_trades_status"),
        sa.CheckConstraint("entry_price > 0", name="ck_tamrin_trades_entry_price"),
        sa.CheckConstraint("quantity > 0", name="ck_tamrin_trades_quantity"),
        sa.CheckConstraint("entry_atr14 > 0", name="ck_tamrin_trades_entry_atr14"),
        sa.CheckConstraint("initial_stop > 0", name="ck_tamrin_trades_initial_stop"),
        sa.CheckConstraint("account_equity > 0", name="ck_tamrin_trades_account_equity"),
        sa.CheckConstraint(
            "(status = 'open' AND exit_date IS NULL AND exit_price IS NULL) OR "
            "(status = 'closed' AND exit_date IS NOT NULL AND exit_price > 0)",
            name="ck_tamrin_trades_close_fields",
        ),
    )
    op.create_index("ix_tamrin_trades_symbol", "tamrin_trades", ["symbol"])
    op.create_index("ix_tamrin_trades_status", "tamrin_trades", ["status"])


def downgrade() -> None:
    op.drop_index("ix_tamrin_trades_status", table_name="tamrin_trades")
    op.drop_index("ix_tamrin_trades_symbol", table_name="tamrin_trades")
    op.drop_table("tamrin_trades")
