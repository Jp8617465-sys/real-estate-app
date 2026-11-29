"""Engagement milestones: retainer received, agreement signed, exchange, settlement, closure.

Each milestone has its own date, optional value and source. A newer record supersedes the current one
and the earlier stays as history; nothing is deleted.

Revision ID: 0013
Revises: 0012
"""
from alembic import op

revision = "0013"
down_revision = "0012"

CURRENT_AGENCY = "nullif(current_setting('app.agency_id', true), '')::uuid"


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE engagement_milestones (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            agency_id uuid NOT NULL REFERENCES agencies (id),
            engagement_id uuid NOT NULL REFERENCES engagements (id),
            kind text NOT NULL CHECK (kind IN
                ('retainer_received', 'agreement_signed', 'exchange', 'settlement', 'closure')),
            occurred_on date NOT NULL,
            value_aud bigint CHECK (value_aud >= 0),
            source text NOT NULL DEFAULT 'entered by hand' CHECK (source <> ''),
            recorded_at timestamptz NOT NULL DEFAULT now(),
            superseded_at timestamptz
        );
        CREATE UNIQUE INDEX one_current_milestone ON engagement_milestones (engagement_id, kind)
            WHERE superseded_at IS NULL;
        GRANT SELECT, INSERT ON engagement_milestones TO buyers_desk_app;
        GRANT UPDATE (superseded_at) ON engagement_milestones TO buyers_desk_app;
        """
    )
    op.execute(
        f"""
        ALTER TABLE engagement_milestones ENABLE ROW LEVEL SECURITY;
        CREATE POLICY agency_only ON engagement_milestones
            USING (agency_id = {CURRENT_AGENCY}) WITH CHECK (agency_id = {CURRENT_AGENCY});
        """
    )
