"""G9：ocr_indicators 医生标注四列（算法派生与医生标记分存）

Revision ID: 0009_g9_indicator_marks
Revises: 0008_g8_intervention
Create Date: 2026-10-22

- doctor_mark：医生覆盖标注三态（normal/borderline/abnormal，nullable）
- doctor_note：人工备注（≤1000 字，nullable）
- doctor_marked_by / doctor_marked_at：标注留痕（人/时间，nullable）
- 三态派生（含临界几何比较）为服务层纯函数，不入库、不改 G3 flag 语义
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0009_g9_indicator_marks"
down_revision: str | None = "0008_g8_intervention"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "ocr_indicators", sa.Column("doctor_mark", sa.String(20), nullable=True)
    )
    op.add_column(
        "ocr_indicators", sa.Column("doctor_note", sa.String(1000), nullable=True)
    )
    op.add_column(
        "ocr_indicators",
        sa.Column("doctor_marked_by", sa.Integer(), sa.ForeignKey("users.id"), nullable=True),
    )
    op.add_column(
        "ocr_indicators",
        sa.Column("doctor_marked_at", sa.DateTime(timezone=True), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("ocr_indicators", "doctor_marked_at")
    op.drop_column("ocr_indicators", "doctor_marked_by")
    op.drop_column("ocr_indicators", "doctor_note")
    op.drop_column("ocr_indicators", "doctor_mark")
