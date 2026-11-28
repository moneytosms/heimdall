"""Initial Heimdall control-plane schema.

Revision ID: 0001_initial
Revises:
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0001_initial"
down_revision = None
branch_labels = None
depends_on = None

json_type = sa.JSON().with_variant(JSONB(), "postgresql")
uuid_type = sa.Uuid(as_uuid=True)


def upgrade() -> None:
    op.create_table(
        "agents",
        sa.Column("id", uuid_type, primary_key=True),
        sa.Column("slug", sa.String(100), nullable=False),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("idempotency_key", sa.String(200), nullable=True),
        sa.Column("request_hash", sa.String(64), nullable=True),
        sa.Column("supported_capabilities", json_type, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("slug", name="uq_agents_slug"),
        sa.UniqueConstraint("idempotency_key", name="uq_agents_idempotency"),
    )
    op.create_table(
        "releases",
        sa.Column("id", uuid_type, primary_key=True),
        sa.Column(
            "agent_id", uuid_type, sa.ForeignKey("agents.id", ondelete="RESTRICT"), nullable=False
        ),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("idempotency_key", sa.String(200), nullable=True),
        sa.Column("manifest", json_type, nullable=False),
        sa.Column("sha256", sa.String(64), nullable=False),
        sa.Column("change_summary", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("agent_id", "version", name="uq_releases_agent_version"),
        sa.UniqueConstraint("agent_id", "idempotency_key", name="uq_releases_agent_idempotency"),
    )
    op.create_index("ix_releases_agent_id", "releases", ["agent_id"])
    op.create_table(
        "environments",
        sa.Column("id", uuid_type, primary_key=True),
        sa.Column(
            "agent_id", uuid_type, sa.ForeignKey("agents.id", ondelete="RESTRICT"), nullable=False
        ),
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("flagsmith_project_id", sa.String(100), nullable=True),
        sa.Column("environment_key_ref", sa.String(200), nullable=True),
        sa.Column("flag_name", sa.String(200), nullable=False),
        sa.Column("idempotency_key", sa.String(200), nullable=True),
        sa.Column("request_hash", sa.String(64), nullable=True),
        sa.Column(
            "stable_release_id",
            uuid_type,
            sa.ForeignKey("releases.id", ondelete="RESTRICT"),
            nullable=True,
        ),
        sa.Column("observed_state", json_type, nullable=True),
        sa.Column("observed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("agent_id", "name", name="uq_environments_agent_name"),
        sa.UniqueConstraint(
            "agent_id", "idempotency_key", name="uq_environments_agent_idempotency"
        ),
    )
    op.create_index("ix_environments_agent_id", "environments", ["agent_id"])
    op.create_table(
        "datasets",
        sa.Column("id", uuid_type, primary_key=True),
        sa.Column("name", sa.String(200), nullable=False, unique=True),
        sa.Column("schema_version", sa.Integer(), nullable=False),
        sa.Column("checksum", sa.String(64), nullable=False),
        sa.Column("task_count", sa.Integer(), nullable=False),
        sa.Column("source", sa.String(200), nullable=False),
        sa.Column("idempotency_key", sa.String(200), nullable=True),
        sa.Column("request_hash", sa.String(64), nullable=True),
        sa.Column("generator_metadata", json_type, nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("idempotency_key", name="uq_datasets_idempotency"),
    )
    op.create_table(
        "dataset_tasks",
        sa.Column("id", uuid_type, primary_key=True),
        sa.Column(
            "dataset_id",
            uuid_type,
            sa.ForeignKey("datasets.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("external_id", sa.String(200), nullable=False),
        sa.Column("input", json_type, nullable=False),
        sa.Column("expected", json_type, nullable=False),
        sa.Column("category", sa.String(100), nullable=True),
        sa.UniqueConstraint("dataset_id", "external_id", name="uq_dataset_task_external"),
    )
    op.create_index("ix_dataset_tasks_dataset_id", "dataset_tasks", ["dataset_id"])
    op.create_table(
        "experiments",
        sa.Column("id", uuid_type, primary_key=True),
        sa.Column(
            "agent_id", uuid_type, sa.ForeignKey("agents.id", ondelete="RESTRICT"), nullable=False
        ),
        sa.Column(
            "environment_id",
            uuid_type,
            sa.ForeignKey("environments.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "control_release_id",
            uuid_type,
            sa.ForeignKey("releases.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "treatment_release_id",
            uuid_type,
            sa.ForeignKey("releases.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "dataset_id",
            uuid_type,
            sa.ForeignKey("datasets.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("hypothesis", sa.Text(), nullable=False),
        sa.Column("status", sa.String(30), nullable=False),
        sa.Column("idempotency_key", sa.String(200), nullable=True),
        sa.Column("request_hash", sa.String(64), nullable=True),
        sa.Column("planned_sample_size", sa.Integer(), nullable=False),
        sa.Column("primary_metric", sa.String(100), nullable=False),
        sa.Column("expected_direction", sa.String(20), nullable=False),
        sa.Column("guardrails", json_type, nullable=False),
        sa.Column("flagsmith_experiment_id", sa.Integer(), nullable=True),
        sa.Column("flagsmith_metric_id", sa.Integer(), nullable=True),
        sa.Column("flagsmith_metric_key", sa.String(200), nullable=True),
        sa.Column("flagsmith_variations", json_type, nullable=True),
        sa.Column("result_snapshot", json_type, nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("agent_id", "idempotency_key", name="uq_experiments_agent_idempotency"),
    )
    op.create_index("ix_experiments_agent_id", "experiments", ["agent_id"])
    op.create_index("ix_experiments_environment_id", "experiments", ["environment_id"])
    op.create_table(
        "jobs",
        sa.Column("id", uuid_type, primary_key=True),
        sa.Column(
            "experiment_id",
            uuid_type,
            sa.ForeignKey("experiments.id", ondelete="RESTRICT"),
            nullable=True,
        ),
        sa.Column("mode", sa.String(20), nullable=False),
        sa.Column("status", sa.String(30), nullable=False),
        sa.Column("idempotency_key", sa.String(200), nullable=True),
        sa.Column("request_hash", sa.String(64), nullable=True),
        sa.Column("parameters", json_type, nullable=False),
        sa.Column("input_snapshot", json_type, nullable=True),
        sa.Column("progress", json_type, nullable=False),
        sa.Column("lease_until", sa.DateTime(timezone=True), nullable=True),
        sa.Column("worker_id", sa.String(200), nullable=True),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("cancel_requested", sa.Boolean(), nullable=False),
        sa.Column("cancel_idempotency_key", sa.String(200), nullable=True),
        sa.Column("cancel_request_hash", sa.String(64), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ended_at", sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint(
            "experiment_id", "idempotency_key", name="uq_jobs_experiment_idempotency"
        ),
    )
    op.create_index("ix_jobs_experiment_id", "jobs", ["experiment_id"])
    op.create_index("ix_jobs_status_lease", "jobs", ["status", "lease_until"])
    op.create_table(
        "runtime_tokens",
        sa.Column("id", uuid_type, primary_key=True),
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("token_hash", sa.String(64), nullable=False),
        sa.Column("idempotency_key", sa.String(200), nullable=True),
        sa.Column("request_hash", sa.String(64), nullable=True),
        sa.Column(
            "agent_id", uuid_type, sa.ForeignKey("agents.id", ondelete="RESTRICT"), nullable=False
        ),
        sa.Column(
            "environment_id",
            uuid_type,
            sa.ForeignKey("environments.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revocation_idempotency_key", sa.String(200), nullable=True),
        sa.UniqueConstraint("token_hash", name="uq_runtime_tokens_token_hash"),
        sa.UniqueConstraint(
            "environment_id", "idempotency_key", name="uq_runtime_token_idempotency"
        ),
    )
    op.create_index("ix_runtime_tokens_agent_id", "runtime_tokens", ["agent_id"])
    op.create_index("ix_runtime_tokens_environment_id", "runtime_tokens", ["environment_id"])
    op.create_table(
        "runs",
        sa.Column("id", uuid_type, primary_key=True),
        sa.Column("client_run_id", sa.String(200), nullable=False),
        sa.Column("request_hash", sa.String(64), nullable=False),
        sa.Column(
            "agent_id", uuid_type, sa.ForeignKey("agents.id", ondelete="RESTRICT"), nullable=False
        ),
        sa.Column(
            "environment_id",
            uuid_type,
            sa.ForeignKey("environments.id", ondelete="RESTRICT"),
            nullable=True,
        ),
        sa.Column(
            "experiment_id",
            uuid_type,
            sa.ForeignKey("experiments.id", ondelete="RESTRICT"),
            nullable=True,
        ),
        sa.Column(
            "job_id", uuid_type, sa.ForeignKey("jobs.id", ondelete="RESTRICT"), nullable=True
        ),
        sa.Column(
            "task_id",
            uuid_type,
            sa.ForeignKey("dataset_tasks.id", ondelete="RESTRICT"),
            nullable=True,
        ),
        sa.Column("identity_hash", sa.String(64), nullable=False),
        sa.Column(
            "release_id",
            uuid_type,
            sa.ForeignKey("releases.id", ondelete="RESTRICT"),
            nullable=True,
        ),
        sa.Column("release_hash", sa.String(64), nullable=True),
        sa.Column("mode", sa.String(20), nullable=False),
        sa.Column("assignment", json_type, nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("success", sa.Boolean(), nullable=True),
        sa.Column("input_tokens", sa.Integer(), nullable=True),
        sa.Column("output_tokens", sa.Integer(), nullable=True),
        sa.Column("provider_calls", sa.Integer(), nullable=True),
        sa.Column("provider_http_requests", sa.Integer(), nullable=True),
        sa.Column("preflight_input_tokens_estimate", sa.Integer(), nullable=True),
        sa.Column("cost", sa.Numeric(12, 6), nullable=True),
        sa.Column("latency_ms", sa.Integer(), nullable=True),
        sa.Column("error_code", sa.String(100), nullable=True),
        sa.Column("evaluation", json_type, nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("agent_id", "client_run_id", name="uq_runs_agent_client_run"),
    )
    op.create_index("ix_runs_agent_id", "runs", ["agent_id"])
    op.create_index("ix_runs_environment_id", "runs", ["environment_id"])
    op.create_index("ix_runs_experiment_id", "runs", ["experiment_id"])
    op.create_index("ix_runs_job_id", "runs", ["job_id"])
    op.create_index("ix_runs_task_id", "runs", ["task_id"])
    op.create_index("ix_runs_release_id", "runs", ["release_id"])
    op.create_index("ix_runs_experiment_release", "runs", ["experiment_id", "release_id"])
    op.create_table(
        "trace_events",
        sa.Column("id", uuid_type, primary_key=True),
        sa.Column(
            "run_id", uuid_type, sa.ForeignKey("runs.id", ondelete="RESTRICT"), nullable=False
        ),
        sa.Column("sequence", sa.Integer(), nullable=False),
        sa.Column("type", sa.String(100), nullable=False),
        sa.Column("payload", json_type, nullable=False),
        sa.Column("timestamp", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("run_id", "sequence", name="uq_trace_run_sequence"),
    )
    op.create_index("ix_trace_events_run_id", "trace_events", ["run_id"])
    op.create_table(
        "policies",
        sa.Column("id", uuid_type, primary_key=True),
        sa.Column(
            "environment_id",
            uuid_type,
            sa.ForeignKey("environments.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("idempotency_key", sa.String(200), nullable=True),
        sa.Column("request_hash", sa.String(64), nullable=True),
        sa.Column("rules", json_type, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("environment_id", "revision", name="uq_policy_environment_revision"),
        sa.UniqueConstraint(
            "environment_id", "idempotency_key", name="uq_policy_environment_idempotency"
        ),
    )
    op.create_index("ix_policies_environment_id", "policies", ["environment_id"])
    op.create_table(
        "operations",
        sa.Column("id", uuid_type, primary_key=True),
        sa.Column(
            "environment_id",
            uuid_type,
            sa.ForeignKey("environments.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("kind", sa.String(50), nullable=False),
        sa.Column("proposal", json_type, nullable=False),
        sa.Column("proposal_hash", sa.String(64), nullable=False),
        sa.Column("expected_revision", sa.Integer(), nullable=False),
        sa.Column("policy_revision", sa.Integer(), nullable=False),
        sa.Column("snapshot", json_type, nullable=True),
        sa.Column("checks", json_type, nullable=False),
        sa.Column("state", sa.String(40), nullable=False),
        sa.Column("approved_by", sa.String(200), nullable=True),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("idempotency_key", sa.String(200), nullable=True),
        sa.Column("approval_idempotency_key", sa.String(200), nullable=True),
        sa.Column("approval_request_hash", sa.String(64), nullable=True),
        sa.Column("rejection_idempotency_key", sa.String(200), nullable=True),
        sa.Column("rejection_request_hash", sa.String(64), nullable=True),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("execution", json_type, nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("executed_at", sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint("environment_id", "idempotency_key", name="uq_operation_idempotency"),
    )
    op.create_index("ix_operations_environment_id", "operations", ["environment_id"])
    op.create_table(
        "audit_events",
        sa.Column("id", uuid_type, primary_key=True),
        sa.Column(
            "operation_id",
            uuid_type,
            sa.ForeignKey("operations.id", ondelete="RESTRICT"),
            nullable=True,
        ),
        sa.Column(
            "agent_id", uuid_type, sa.ForeignKey("agents.id", ondelete="RESTRICT"), nullable=False
        ),
        sa.Column("actor", sa.String(200), nullable=False),
        sa.Column("action", sa.String(100), nullable=False),
        sa.Column("before", json_type, nullable=True),
        sa.Column("after", json_type, nullable=True),
        sa.Column("evidence", json_type, nullable=True),
        sa.Column("timestamp", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_audit_events_operation_id", "audit_events", ["operation_id"])
    op.create_index("ix_audit_events_agent_id", "audit_events", ["agent_id"])
    op.create_index("ix_audit_agent_timestamp", "audit_events", ["agent_id", "timestamp"])


def downgrade() -> None:
    for table_name in (
        "audit_events",
        "operations",
        "policies",
        "trace_events",
        "runs",
        "runtime_tokens",
        "jobs",
        "experiments",
        "dataset_tasks",
        "datasets",
        "environments",
        "releases",
        "agents",
    ):
        op.drop_table(table_name)
