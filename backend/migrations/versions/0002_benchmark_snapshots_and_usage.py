"""Add benchmark job snapshots and provider usage fields."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0002_bench_snap_usage"
down_revision = "0001_initial"
branch_labels = None
depends_on = None

json_type = sa.JSON().with_variant(JSONB(), "postgresql")


def upgrade() -> None:
    op.add_column(
        "experiments",
        sa.Column(
            "expected_direction",
            sa.String(20),
            nullable=False,
            server_default=sa.text("'increase'"),
        ),
    )
    op.add_column("jobs", sa.Column("input_snapshot", json_type, nullable=True))
    op.add_column("runs", sa.Column("provider_calls", sa.Integer(), nullable=True))
    op.add_column("runs", sa.Column("provider_http_requests", sa.Integer(), nullable=True))
    op.add_column(
        "runs",
        sa.Column("preflight_input_tokens_estimate", sa.Integer(), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("runs", "preflight_input_tokens_estimate")
    op.drop_column("runs", "provider_http_requests")
    op.drop_column("runs", "provider_calls")
    op.drop_column("jobs", "input_snapshot")
    op.drop_column("experiments", "expected_direction")
