"""Enquiries received from an upstream system, with source and brand preserved.

Each row records what was received and what happened to it: an opportunity opened, the enquiry logged on the
client's open engagement, or held for review because it was incomplete. Nothing is deleted.

Revision ID: 0016
Revises: 0015
"""
from alembic import op

revision = "0016"
down_revision = "0015"

CURRENT_AGENCY = "nullif(current_setting('app.agency_id', true), '')::uuid"


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE enquiries (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            agency_id uuid NOT NULL REFERENCES agencies (id),
            received_at timestamptz NOT NULL DEFAULT now(),
            source text NOT NULL CHECK (source <> ''),
            brand text,
            external_id text,
            name text,
            email text,
            mobile text,
            message text,
            budget_aud bigint CHECK (budget_aud > 0),
            outcome text NOT NULL CHECK (outcome IN ('opportunity_opened', 'logged_on_open_engagement', 'needs_review')),
            reason text NOT NULL,
            person_id uuid REFERENCES persons (id),
            engagement_id uuid REFERENCES engagements (id)
        );
        CREATE UNIQUE INDEX one_delivery ON enquiries (agency_id, source, external_id) WHERE external_id IS NOT NULL;
        CREATE INDEX enquiries_engagement ON enquiries (engagement_id);
        GRANT SELECT, INSERT ON enquiries TO buyers_desk_app;
        """
    )
    op.execute(
        f"""
        ALTER TABLE enquiries ENABLE ROW LEVEL SECURITY;
        CREATE POLICY agency_only ON enquiries
            USING (agency_id = {CURRENT_AGENCY}) WITH CHECK (agency_id = {CURRENT_AGENCY});
        """
    )
