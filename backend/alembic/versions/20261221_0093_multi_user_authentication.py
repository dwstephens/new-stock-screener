"""Add user accounts, MFA credentials, and invitations."""

from __future__ import annotations

import sqlalchemy as sa

from alembic import op

revision = "20261221_0093"
down_revision = "20261216_0092"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "user_accounts",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("email", sa.String(length=320), nullable=False),
        sa.Column("password_hash", sa.String(length=256), nullable=False),
        sa.Column("role", sa.String(length=20), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("mfa_secret_encrypted", sa.Text(), nullable=True),
        sa.Column("recovery_code_hashes", sa.JSON(), nullable=False),
        sa.Column("session_version", sa.Integer(), nullable=False),
        sa.Column("failed_login_attempts", sa.Integer(), nullable=False),
        sa.Column("locked_until", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
    )
    op.create_index("ix_user_accounts_email", "user_accounts", ["email"], unique=True)

    op.create_table(
        "auth_invitations",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("token_hash", sa.String(length=64), nullable=False),
        sa.Column("email", sa.String(length=320), nullable=False),
        sa.Column("role", sa.String(length=20), nullable=False),
        sa.Column("created_by_id", sa.Integer(), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("used_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.ForeignKeyConstraint(["created_by_id"], ["user_accounts.id"], ondelete="CASCADE"),
    )
    op.create_index(
        "ix_auth_invitations_token_hash",
        "auth_invitations",
        ["token_hash"],
        unique=True,
    )

    op.create_table(
        "auth_system_state",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("initialized", sa.Boolean(), nullable=False),
    )
    op.bulk_insert(
        sa.table(
            "auth_system_state",
            sa.column("id", sa.Integer()),
            sa.column("initialized", sa.Boolean()),
        ),
        [{"id": 1, "initialized": False}],
    )

    with op.batch_alter_table("chatbot_conversations") as batch_op:
        batch_op.add_column(sa.Column("owner_id", sa.Integer(), nullable=True))
        batch_op.create_foreign_key(
            "fk_chatbot_conversations_owner_id_user_accounts",
            "user_accounts",
            ["owner_id"],
            ["id"],
            ondelete="CASCADE",
        )
        batch_op.create_index("ix_chatbot_conversations_owner_id", ["owner_id"])

    with op.batch_alter_table("user_watchlists") as batch_op:
        batch_op.drop_index("ix_user_watchlists_name")
        batch_op.add_column(sa.Column("owner_id", sa.Integer(), nullable=True))
        batch_op.create_foreign_key(
            "fk_user_watchlists_owner_id_user_accounts",
            "user_accounts",
            ["owner_id"],
            ["id"],
            ondelete="CASCADE",
        )
        batch_op.create_index("ix_user_watchlists_owner_id", ["owner_id"])
        batch_op.create_index(
            "uix_user_watchlist_owner_name",
            ["owner_id", "name"],
            unique=True,
        )


def downgrade() -> None:
    with op.batch_alter_table("chatbot_conversations") as batch_op:
        batch_op.drop_index("ix_chatbot_conversations_owner_id")
        batch_op.drop_constraint(
            "fk_chatbot_conversations_owner_id_user_accounts",
            type_="foreignkey",
        )
        batch_op.drop_column("owner_id")

    with op.batch_alter_table("user_watchlists") as batch_op:
        batch_op.drop_index("uix_user_watchlist_owner_name")
        batch_op.drop_index("ix_user_watchlists_owner_id")
        batch_op.drop_constraint(
            "fk_user_watchlists_owner_id_user_accounts",
            type_="foreignkey",
        )
        batch_op.drop_column("owner_id")
        batch_op.create_index("ix_user_watchlists_name", ["name"], unique=True)

    op.drop_table("auth_system_state")
    op.drop_index("ix_auth_invitations_token_hash", table_name="auth_invitations")
    op.drop_table("auth_invitations")
    op.drop_index("ix_user_accounts_email", table_name="user_accounts")
    op.drop_table("user_accounts")
