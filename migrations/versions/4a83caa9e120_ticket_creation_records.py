"""Persist ticket creation idempotency results atomically."""
from alembic import op
import sqlalchemy as sa

revision = "4a83caa9e120"
down_revision = "2c510518304f"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "ticket_creation_records",
        sa.Column("key", sa.String(200), primary_key=True),
        sa.Column("fingerprint", sa.String(64), nullable=False),
        sa.Column("response_body", sa.JSON(), nullable=False),
        sa.Column("expires_at", sa.DateTime(), nullable=False),
    )


def downgrade():
    op.drop_table("ticket_creation_records")
