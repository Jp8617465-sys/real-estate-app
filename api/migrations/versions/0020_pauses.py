"""Paused engagements: a reason from a fixed list, who paused and when, and when it resumed.

Pausing is how an agency says an engagement is not being worked right now without closing it. Nothing is
deleted: a pause is ended by setting its resumed time.

Revision ID: 0020
Revises: 0019
"""
from alembic import op

revision = "0020"
down_revision = "0019"

CURRENT_AGENCY = "nullif(current_setting('app.agency_id', true), '')::uuid"


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE engagement_pauses (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            agency_id uuid NOT NULL REFERENCES agencies (id),
            engagement_id uuid NOT NULL REFERENCES engagements (id),
            reason text NOT NULL CHECK (reason IN ('finance', 'expectations', 'supply', 'client_unresponsive', 'other')),
            note text,
            paused_by text NOT NULL,
            paused_at timestamptz NOT NULL DEFAULT now(),
            resumed_at timestamptz
        );
        CREATE UNIQUE INDEX one_active_pause ON engagement_pauses (engagement_id) WHERE resumed_at IS NULL;
        GRANT SELECT, INSERT ON engagement_pauses TO buyers_desk_app;
        GRANT UPDATE (resumed_at) ON engagement_pauses TO buyers_desk_app;
        """
    )
    op.execute(
        f"""
        ALTER TABLE engagement_pauses ENABLE ROW LEVEL SECURITY;
        CREATE POLICY agency_only ON engagement_pauses
            USING (agency_id = {CURRENT_AGENCY}) WITH CHECK (agency_id = {CURRENT_AGENCY});
        """
    )
