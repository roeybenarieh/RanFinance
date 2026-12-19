"""Create private documents and submission records."""

import sqlalchemy as sa
from alembic import op

revision = "0004_documents"
down_revision = "0003_tasks"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "document_requests",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "customer_id",
            sa.Uuid(),
            sa.ForeignKey("customer_accounts.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("instructions", sa.Text()),
        sa.Column("is_required", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index(
        "ix_document_requests_customer_id", "document_requests", ["customer_id"]
    )
    op.create_table(
        "document_submissions",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "customer_id",
            sa.Uuid(),
            sa.ForeignKey("customer_accounts.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index(
        "ix_document_submissions_customer_id", "document_submissions", ["customer_id"]
    )
    op.create_table(
        "documents",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "request_id",
            sa.Uuid(),
            sa.ForeignKey("document_requests.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "submission_id",
            sa.Uuid(),
            sa.ForeignKey("document_submissions.id", ondelete="RESTRICT"),
        ),
        sa.Column("replaces_id", sa.Uuid(), sa.ForeignKey("documents.id")),
        sa.Column("file_name", sa.String(255), nullable=False),
        sa.Column("content_type", sa.String(100), nullable=False),
        sa.Column("size_bytes", sa.Integer(), nullable=False),
        sa.Column("content", sa.LargeBinary(), nullable=False),
        sa.Column("is_current", sa.Boolean(), nullable=False),
        sa.Column("uploaded_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_documents_request_id", "documents", ["request_id"])


def downgrade() -> None:
    op.drop_index("ix_documents_request_id", table_name="documents")
    op.drop_table("documents")
    op.drop_index(
        "ix_document_submissions_customer_id", table_name="document_submissions"
    )
    op.drop_table("document_submissions")
    op.drop_index("ix_document_requests_customer_id", table_name="document_requests")
    op.drop_table("document_requests")
