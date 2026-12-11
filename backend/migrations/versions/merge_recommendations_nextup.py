"""Merge homepage recommendation and Next Up migration branches.

Revision ID: homefeatures_merge
Revises: nextuphome, notifications17
"""

revision = "homefeatures_merge"
down_revision = ("nextuphome", "notifications17")
branch_labels = None
depends_on = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
