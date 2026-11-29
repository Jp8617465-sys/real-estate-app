"""Per-agency configuration: profile plus stage labels, order and use, roles and appointment outcomes.

One row per agency; an agency with no row uses the Solo agent profile. Changes are logged in change_log.

Revision ID: 0014
Revises: 0013
"""
from alembic import op

revision = "0014"
down_revision = "0013"

CURRENT_AGENCY = "nullif(current_setting('app.agency_id', true), '')::uuid"


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE agency_config (
            agency_id uuid PRIMARY KEY REFERENCES agencies (id),
            profile text NOT NULL CHECK (profile IN ('solo', 'small_team', 'setter_closer')),
            config jsonb NOT NULL,
            updated_at timestamptz NOT NULL DEFAULT now()
        );
        GRANT SELECT, INSERT, UPDATE ON agency_config TO buyers_desk_app;
        """
    )
    op.execute(
        f"""
        ALTER TABLE agency_config ENABLE ROW LEVEL SECURITY;
        CREATE POLICY agency_only ON agency_config
            USING (agency_id = {CURRENT_AGENCY}) WITH CHECK (agency_id = {CURRENT_AGENCY});
        """
    )
