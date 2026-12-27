"""Add password token versions, workflow ownership and QA evidence safely.

Revision ID: 20261227_0002
Revises: 20261122_0001
"""
import sqlalchemy as sa
from alembic import op

revision = "20261227_0002"
down_revision = "20261122_0001"
branch_labels = None
depends_on = None


def upgrade():
    conn = op.get_bind()

    def columns(table):
        return {col["name"] for col in sa.inspect(conn).get_columns(table)}

    # The baseline uses current metadata, so fresh installs may already have
    # these columns. Adopt them without recreating or overwriting rows.
    if "token_version" not in columns("users"):
        op.add_column("users", sa.Column("token_version", sa.Integer(), nullable=False, server_default="0"))

    log_columns = columns("agent_execution_logs")
    if "client_id" not in log_columns or "run_mode" not in log_columns:
        with op.batch_alter_table("agent_execution_logs") as batch:
            if "client_id" not in log_columns:
                batch.add_column(sa.Column("client_id", sa.Integer(), nullable=True))
                batch.create_foreign_key("fk_agent_execution_logs_client_id", "clients", ["client_id"], ["id"])
                batch.create_index("ix_agent_execution_logs_client_id", ["client_id"])
            if "run_mode" not in log_columns:
                batch.add_column(sa.Column("run_mode", sa.String(), nullable=True))

    if "qa_passed" not in columns("approval_requests"):
        op.add_column("approval_requests", sa.Column("qa_passed", sa.Boolean(), nullable=False, server_default=sa.false()))

    # Existing logs have no authoritative owner, mode or provider usage.
    # Leave their values intact but never infer an owner or expose them to tenants.
    # Existing approvals without recorded QA default to false.


def downgrade():
    raise RuntimeError("Restore a verified pre-migration backup instead of dropping security/ownership fields.")
