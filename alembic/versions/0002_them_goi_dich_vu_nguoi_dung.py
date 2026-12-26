"""them goi_dich_vu cho nguoi_dung

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-09 10:05:00
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0002"
down_revision: Union[str, None] = "0001"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "nguoi_dung",
        sa.Column(
            "goi_dich_vu",
            sa.String(length=30),
            server_default="MIENPHI",
            nullable=False,
        ),
    )
    op.create_check_constraint(
        "goi_dich_vu",
        "nguoi_dung",
        "goi_dich_vu IN ('MIENPHI', 'TRAPHI')",
    )
    op.execute("UPDATE nguoi_dung SET goi_dich_vu = 'TRAPHI' WHERE vai_tro = 'QUANTRIVIEN'")


def downgrade() -> None:
    op.drop_constraint("goi_dich_vu", "nguoi_dung", type_="check")
    op.drop_column("nguoi_dung", "goi_dich_vu")
