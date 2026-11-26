"""Alembic migration 0006: complaint management tables."""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0006"
down_revision: str | None = "0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "complaints",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("tracking_id", sa.String(length=32), nullable=False),
        sa.Column("user_id", sa.String(length=36), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("full_name", sa.String(length=160), nullable=False),
        sa.Column("email", sa.String(length=255), nullable=False),
        sa.Column("phone", sa.String(length=32), nullable=True),
        sa.Column("subject", sa.String(length=200), nullable=False),
        sa.Column("category", sa.String(length=80), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("priority", sa.String(length=16), nullable=False, server_default="medium"),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="submitted"),
        sa.Column("admin_notes", sa.Text(), nullable=True),
        sa.Column("assigned_admin_id", sa.String(length=36), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint("tracking_id", name="uq_complaints_tracking_id"),
    )
    op.create_index("ix_complaints_id", "complaints", ["id"])
    op.create_index("ix_complaints_created_at", "complaints", ["created_at"])
    op.create_index("ix_complaints_tracking_id", "complaints", ["tracking_id"], unique=True)
    op.create_index("ix_complaints_status_created", "complaints", ["status", "created_at"])
    op.create_index("ix_complaints_email", "complaints", ["email"])
    op.create_index("ix_complaints_category", "complaints", ["category"])

    op.create_table(
        "complaint_status_history",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("complaint_id", sa.String(length=36), sa.ForeignKey("complaints.id", ondelete="CASCADE"), nullable=False),
        sa.Column("previous_status", sa.String(length=32), nullable=True),
        sa.Column("new_status", sa.String(length=32), nullable=False),
        sa.Column("message", sa.Text(), nullable=True),
        sa.Column("changed_by", sa.String(length=36), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("changed_by_role", sa.String(length=40), nullable=True),
    )
    op.create_index("ix_complaint_status_history_id", "complaint_status_history", ["id"])
    op.create_index("ix_complaint_status_history_created_at", "complaint_status_history", ["created_at"])
    op.create_index("ix_complaint_history_complaint_created", "complaint_status_history", ["complaint_id", "created_at"])


def downgrade() -> None:
    op.drop_index("ix_complaint_history_complaint_created", table_name="complaint_status_history")
    op.drop_index("ix_complaint_status_history_created_at", table_name="complaint_status_history")
    op.drop_index("ix_complaint_status_history_id", table_name="complaint_status_history")
    op.drop_table("complaint_status_history")

    op.drop_index("ix_complaints_category", table_name="complaints")
    op.drop_index("ix_complaints_email", table_name="complaints")
    op.drop_index("ix_complaints_status_created", table_name="complaints")
    op.drop_index("ix_complaints_tracking_id", table_name="complaints")
    op.drop_index("ix_complaints_created_at", table_name="complaints")
    op.drop_index("ix_complaints_id", table_name="complaints")
    op.drop_table("complaints")