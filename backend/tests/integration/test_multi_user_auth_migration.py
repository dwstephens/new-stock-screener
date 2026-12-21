"""Upgrade/downgrade proof for multi-user authentication schema changes."""

from __future__ import annotations

import importlib.util
from pathlib import Path

import sqlalchemy as sa
from alembic.migration import MigrationContext
from alembic.operations import Operations

MIGRATION_PATH = (
    Path(__file__).resolve().parents[2]
    / "alembic"
    / "versions"
    / "20261221_0093_multi_user_authentication.py"
)


def _run_revision(engine, fn_name: str) -> None:
    spec = importlib.util.spec_from_file_location("multi_user_auth_migration", MIGRATION_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    with engine.begin() as connection:
        module.op = Operations(MigrationContext.configure(connection))
        getattr(module, fn_name)()


def test_auth_migration_adds_scoped_watchlists_and_reverts(tmp_path):
    engine = sa.create_engine(f"sqlite:///{tmp_path / 'auth.sqlite'}")
    metadata = sa.MetaData()
    watchlists = sa.Table(
        "user_watchlists",
        metadata,
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("position", sa.Integer, nullable=False),
        sa.Column("include_in_daily_scan", sa.Boolean, nullable=False, server_default=sa.false()),
    )
    conversations = sa.Table(
        "chatbot_conversations",
        metadata,
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("conversation_id", sa.String(36), nullable=False, unique=True),
    )
    metadata.create_all(engine)
    with engine.begin() as connection:
        connection.execute(sa.text(
            "CREATE UNIQUE INDEX ix_user_watchlists_name ON user_watchlists (name)"
        ))
        connection.execute(
            watchlists.insert().values(name="Legacy watchlist", position=0)
        )
        connection.execute(
            conversations.insert().values(
                conversation_id="legacy-conversation",
            )
        )

    _run_revision(engine, "upgrade")

    with engine.begin() as connection:
        assert connection.execute(
            sa.text("SELECT initialized FROM auth_system_state WHERE id = 1")
        ).scalar_one() == 0
        assert connection.execute(
            sa.text("SELECT name, owner_id FROM user_watchlists")
        ).one() == ("Legacy watchlist", None)
        assert connection.execute(
            sa.text("SELECT owner_id FROM chatbot_conversations")
        ).scalar_one() is None
        account_id = connection.execute(
            sa.text(
                "INSERT INTO user_accounts "
                "(email, password_hash, role, is_active, recovery_code_hashes, "
                "session_version, failed_login_attempts) "
                "VALUES ('admin@example.com', 'hash', 'admin', 0, '[]', 0, 0) "
                "RETURNING id"
            )
        ).scalar_one()
        connection.execute(
            sa.text("UPDATE user_watchlists SET owner_id = :owner_id"),
            {"owner_id": account_id},
        )
        connection.execute(
            sa.text("UPDATE chatbot_conversations SET owner_id = :owner_id"),
            {"owner_id": account_id},
        )
        assert connection.execute(
            sa.text("SELECT owner_id FROM user_watchlists")
        ).scalar_one() == account_id
        assert connection.execute(
            sa.text("SELECT owner_id FROM chatbot_conversations")
        ).scalar_one() == account_id

    _run_revision(engine, "downgrade")
    with engine.connect() as connection:
        assert [column["name"] for column in sa.inspect(connection).get_columns("user_watchlists")] == [
            "id",
            "name",
            "position",
            "include_in_daily_scan",
        ]
        assert [column["name"] for column in sa.inspect(connection).get_columns("chatbot_conversations")] == [
            "id",
            "conversation_id",
        ]
        assert sa.inspect(connection).get_indexes("user_watchlists") == [
            {
                "name": "ix_user_watchlists_name",
                "column_names": ["name"],
                "unique": 1,
                "dialect_options": {},
            }
        ]
        assert not {"user_accounts", "auth_invitations", "auth_system_state"}.intersection(
            sa.inspect(connection).get_table_names()
        )
