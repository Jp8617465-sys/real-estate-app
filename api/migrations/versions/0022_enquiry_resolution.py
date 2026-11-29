"""Resolving an enquiry held for review: completed (a new enquiry is recorded) or dismissed with a reason.

Expand-only: three nullable columns on enquiries. The app role may set only these three columns, so what was
received is never rewritten.

Revision ID: 0022
Revises: 0021
"""
from alembic import op

revision = "0022"
down_revision = "0021"


def upgrade() -> None:
    op.execute(
        """
        ALTER TABLE enquiries
            ADD COLUMN resolved_at timestamptz,
            ADD COLUMN resolved_by text,
            ADD COLUMN resolution text;
        GRANT UPDATE (resolved_at, resolved_by, resolution) ON enquiries TO buyers_desk_app;
        """
    )
