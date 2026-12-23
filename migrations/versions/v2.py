"""Add the v2 tables to fresh or existing v1 installations."""

from alembic import op

from app import models

revision = "v2"
down_revision = None


def upgrade():
    models.Base.metadata.create_all(op.get_bind(), checkfirst=True)


def downgrade():
    raise RuntimeError("Restore your pre-upgrade backup to preserve channel and account history.")
