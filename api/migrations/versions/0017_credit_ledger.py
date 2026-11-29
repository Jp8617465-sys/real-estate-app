"""Credit ledger: who did the work that earns credit, kept apart from who owns the engagement.

Append-only: the app can add entries but never change or remove them. A mistake is corrected by adding a
reversal that points at the original with a reason.

Revision ID: 0017
Revises: 0016
"""
from alembic import op

revision = "0017"
down_revision = "0016"

CURRENT_AGENCY = "nullif(current_setting('app.agency_id', true), '')::uuid"


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE credit_entries (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            agency_id uuid NOT NULL REFERENCES agencies (id),
            engagement_id uuid NOT NULL REFERENCES engagements (id),
            appointment_id uuid REFERENCES appointments (id),
            kind text NOT NULL CHECK (kind IN ('qualified', 'booked', 'held')),
            credited_to text NOT NULL CHECK (credited_to <> ''),
            reverses uuid REFERENCES credit_entries (id),
            reason text,
            created_at timestamptz NOT NULL DEFAULT now(),
            created_by text NOT NULL,
            CHECK (reverses IS NULL OR reason <> '')
        );
        CREATE UNIQUE INDEX one_reversal_per_entry ON credit_entries (reverses) WHERE reverses IS NOT NULL;
        CREATE INDEX credit_by_engagement ON credit_entries (engagement_id);
        CREATE INDEX credit_by_appointment ON credit_entries (appointment_id);
        -- Append-only: no UPDATE and no DELETE for the app role.
        GRANT SELECT, INSERT ON credit_entries TO buyers_desk_app;
        """
    )
    op.execute(
        f"""
        ALTER TABLE credit_entries ENABLE ROW LEVEL SECURITY;
        CREATE POLICY agency_only ON credit_entries
            USING (agency_id = {CURRENT_AGENCY}) WITH CHECK (agency_id = {CURRENT_AGENCY});
        """
    )
