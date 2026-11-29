"""Engagement readiness: a per-agency checklist template, per-engagement item status and third-party benefits.

A coordination record, not a compliance system. Benefits are append-only. Nothing is deleted: a custom item
can be switched off but not removed.

Revision ID: 0019
Revises: 0018
"""
from alembic import op

revision = "0019"
down_revision = "0018"

CURRENT_AGENCY = "nullif(current_setting('app.agency_id', true), '')::uuid"
TABLES = ("readiness_template_items", "engagement_readiness", "third_party_benefits")


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE readiness_template_items (
            agency_id uuid NOT NULL REFERENCES agencies (id),
            key text NOT NULL,
            label text NOT NULL CHECK (label <> ''),
            position integer NOT NULL,
            enabled boolean NOT NULL DEFAULT true,
            PRIMARY KEY (agency_id, key)
        );
        CREATE TABLE engagement_readiness (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            agency_id uuid NOT NULL REFERENCES agencies (id),
            engagement_id uuid NOT NULL REFERENCES engagements (id),
            item_key text NOT NULL,
            status text NOT NULL CHECK (status IN ('not_done', 'done', 'not_applicable')),
            evidence_ref text,
            reviewer text,
            note text,
            updated_by text NOT NULL,
            updated_at timestamptz NOT NULL DEFAULT now(),
            UNIQUE (engagement_id, item_key)
        );
        CREATE TABLE third_party_benefits (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            agency_id uuid NOT NULL REFERENCES agencies (id),
            engagement_id uuid NOT NULL REFERENCES engagements (id),
            provider text NOT NULL CHECK (provider <> ''),
            benefit text NOT NULL CHECK (benefit <> ''),
            disclosed boolean NOT NULL,
            acknowledged boolean NOT NULL,
            client_chose_freely boolean NOT NULL,
            recorded_by text NOT NULL,
            recorded_at timestamptz NOT NULL DEFAULT now()
        );
        GRANT SELECT, INSERT, UPDATE ON readiness_template_items, engagement_readiness TO buyers_desk_app;
        -- Append-only: no UPDATE and no DELETE.
        GRANT SELECT, INSERT ON third_party_benefits TO buyers_desk_app;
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
