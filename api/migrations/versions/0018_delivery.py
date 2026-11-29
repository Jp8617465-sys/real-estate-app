"""Delivery: specialist-check items, written bidding instructions, and brief approvals.

Specialist checks are tracked as items (never advice). Instructions and approvals are append-only: the app
can add them but never change or remove them.

Revision ID: 0018
Revises: 0017
"""
from alembic import op

revision = "0018"
down_revision = "0017"

CURRENT_AGENCY = "nullif(current_setting('app.agency_id', true), '')::uuid"
TABLES = ("specialist_checks", "bidding_instructions", "brief_approvals")


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE specialist_checks (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            agency_id uuid NOT NULL REFERENCES agencies (id),
            engagement_id uuid NOT NULL REFERENCES engagements (id),
            kind text NOT NULL CHECK (kind IN ('building', 'pest', 'finance', 'legal')),
            status text NOT NULL CHECK (status IN ('outstanding', 'done', 'not_needed')),
            note text,
            updated_by text NOT NULL,
            updated_at timestamptz NOT NULL DEFAULT now(),
            UNIQUE (engagement_id, kind)
        );
        CREATE TABLE bidding_instructions (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            agency_id uuid NOT NULL REFERENCES agencies (id),
            engagement_id uuid NOT NULL REFERENCES engagements (id),
            property_id uuid REFERENCES properties (id),
            instruction text NOT NULL CHECK (instruction <> ''),
            given_by text NOT NULL CHECK (given_by <> ''),
            via text NOT NULL CHECK (via IN ('client', 'agent_on_instruction')),
            given_at timestamptz NOT NULL DEFAULT now()
        );
        CREATE TABLE brief_approvals (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            agency_id uuid NOT NULL REFERENCES agencies (id),
            engagement_id uuid NOT NULL REFERENCES engagements (id),
            approved_by text NOT NULL CHECK (approved_by <> ''),
            via text NOT NULL CHECK (via IN ('client', 'agent_on_instruction')),
            note text,
            approved_at timestamptz NOT NULL DEFAULT now()
        );
        GRANT SELECT, INSERT, UPDATE ON specialist_checks TO buyers_desk_app;
        -- Append-only: no UPDATE and no DELETE.
        GRANT SELECT, INSERT ON bidding_instructions, brief_approvals TO buyers_desk_app;
        """
    )
    for table in TABLES:
        op.execute(
            f"""
            ALTER TABLE {table} ENABLE ROW LEVEL SECURITY;
            CREATE POLICY agency_only ON {table}
                USING (agency_id = {CURRENT_AGENCY}) WITH CHECK (agency_id = {CURRENT_AGENCY});
            """
        )
