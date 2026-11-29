"""Brands and teams within one agency.

Each brand has a name and a team (a list of adviser names). An engagement can belong to one brand. Expand-only:
a new table and a nullable column; existing engagements have no brand until one is set.

Revision ID: 0021
Revises: 0020
"""
from alembic import op

revision = "0021"
down_revision = "0020"

CURRENT_AGENCY = "nullif(current_setting('app.agency_id', true), '')::uuid"


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE brands (
            agency_id uuid NOT NULL REFERENCES agencies (id),
            key text NOT NULL CHECK (key ~ '^[a-z0-9_]{1,40}$'),
            name text NOT NULL CHECK (name <> ''),
            members text[] NOT NULL DEFAULT '{}',
            active boolean NOT NULL DEFAULT true,
            created_at timestamptz NOT NULL DEFAULT now(),
            PRIMARY KEY (agency_id, key)
        );
        ALTER TABLE engagements ADD COLUMN brand text;
        GRANT SELECT, INSERT, UPDATE ON brands TO buyers_desk_app;
        """
    )
    op.execute(
        f"""
        ALTER TABLE brands ENABLE ROW LEVEL SECURITY;
        CREATE POLICY agency_only ON brands
            USING (agency_id = {CURRENT_AGENCY}) WITH CHECK (agency_id = {CURRENT_AGENCY});
        """
    )
