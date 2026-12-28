"""Add the background workflow queue without changing existing runs."""
import sqlalchemy as sa
from alembic import op

revision = "20261228_0003"
down_revision = "20261227_0002"
branch_labels = None
depends_on = None


def upgrade():
    if sa.inspect(op.get_bind()).has_table("workflow_jobs"):
        return  # The initial baseline creates current metadata on fresh installs.
    op.create_table(
        "workflow_jobs",
        sa.Column("run_id", sa.Integer(), sa.ForeignKey("agent_execution_logs.id"), primary_key=True),
        sa.Column("requester_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("request_key", sa.String(100), unique=True, nullable=False),
        sa.Column("request_hash", sa.String(64), nullable=False),
        sa.Column("routing_hash", sa.String(64), nullable=False),
        sa.Column("inputs", sa.JSON(), nullable=True),
        sa.Column("touched_at", sa.DateTime(), nullable=False),
    )
    for column in ("requester_id", "touched_at"):
        op.create_index(f"ix_workflow_jobs_{column}", "workflow_jobs", [column])


def downgrade():
    raise RuntimeError("Restore a verified backup to retain campaign job records.")
