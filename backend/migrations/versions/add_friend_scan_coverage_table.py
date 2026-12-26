"""Add friend_scan_coverage table: per-cache verification of friend finds

Revision ID: add_friend_scan_coverage_table
Revises: add_earthcoach_result_log_draft
Create Date: 2026-12-26 00:00:00.000000

La couverture des analyses « qui a trouvé quoi » était suivie par (ami, zone)
via la signature de boîte de ``friend_zone_scan`` : un scan sur un périmètre
de sortie y était donc indiscernable d'un scan de la zone entière, et la
comparaison avec la boîte courante de la zone marquait « obsolète » aussi bien
un scan complet qu'un scan partiel. Cette table suit la vérification par
(ami, cache) : une absence de trouvaille n'est affirmée que là où un scan
fiable est passé, et les scans de périmètre deviennent exploitables.
"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect


# revision identifiers, used by Alembic.
revision = 'add_friend_scan_coverage_table'
down_revision = 'add_earthcoach_result_log_draft'
branch_labels = None
depends_on = None


def upgrade():
    conn = op.get_bind()
    inspector = inspect(conn)

    if 'friend_scan_coverage' not in inspector.get_table_names():
        op.create_table(
            'friend_scan_coverage',
            sa.Column('id', sa.Integer(), primary_key=True),
            sa.Column('friend_username', sa.String(length=150), nullable=False),
            sa.Column('gc_code', sa.String(length=30), nullable=False),
            sa.Column('scanned_at', sa.DateTime(), nullable=False),
            sa.UniqueConstraint('friend_username', 'gc_code', name='unique_coverage_per_friend_cache'),
        )
        op.create_index('ix_friend_scan_coverage_friend_username', 'friend_scan_coverage',
                        ['friend_username'])
        op.create_index('ix_friend_scan_coverage_gc_code', 'friend_scan_coverage', ['gc_code'])


def downgrade():
    conn = op.get_bind()
    inspector = inspect(conn)

    if 'friend_scan_coverage' in inspector.get_table_names():
        op.drop_index('ix_friend_scan_coverage_gc_code', table_name='friend_scan_coverage')
        op.drop_index('ix_friend_scan_coverage_friend_username', table_name='friend_scan_coverage')
        op.drop_table('friend_scan_coverage')
