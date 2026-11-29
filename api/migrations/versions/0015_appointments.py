"""Appointments with an outcome, and an owner on the engagement.

Booking an appointment never changes the engagement's owner; a handoff happens only when an appointment is
marked held, and is logged. Expand-only: a new table and a nullable column.

Revision ID: 0015
Revises: 0014
"""
from alembic import op

revision = "0015"
down_revision = "0014"

CURRENT_AGENCY = "nullif(current_setting('app.agency_id', true), '')::uuid"


def upgrade() -> None:
    op.execute("ALTER TABLE engagements ADD COLUMN owner text CHECK (owner <> '')")
    op.execute(
        """
        CREATE TABLE appointments (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            agency_id uuid NOT NULL REFERENCES agencies (id),
            engagement_id uuid NOT NULL REFERENCES engagements (id),
            kind text NOT NULL DEFAULT 'discovery_call',
            booked_by text NOT NULL CHECK (booked_by <> ''),
            host text NOT NULL CHECK (host <> ''),
            attendee text,
            scheduled_at timestamptz NOT NULL,
            outcome text CHECK (outcome IN ('held', 'no_show', 'cancelled')),
            outcome_changed_by text,
            outcome_changed_at timestamptz,
            created_at timestamptz NOT NULL DEFAULT now()
        );
        CREATE UNIQUE INDEX one_live_booking ON appointments (engagement_id, host, scheduled_at)
            WHERE outcome IS DISTINCT FROM 'cancelled';
        GRANT SELECT, INSERT, UPDATE ON appointments TO buyers_desk_app;
        """
    )
    op.execute(
        f"""
        ALTER TABLE appointments ENABLE ROW LEVEL SECURITY;
        CREATE POLICY agency_only ON appointments
            USING (agency_id = {CURRENT_AGENCY}) WITH CHECK (agency_id = {CURRENT_AGENCY});
        """
    )
