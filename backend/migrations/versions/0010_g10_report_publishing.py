"""G10：客户发布报告版本表（report_versions）

Revision ID: 0010_g10_report_publishing
Revises: 0009_g9_indicator_marks
Create Date: 2026-10-22

- 一张表承载八章节全量快照（content JSONB）与发布留痕（人/时间/审核意见）
- draft 同版本号可覆盖重建；published 永久只读（不可覆盖由服务层保证：
  无内容更新路径，修改=新 version_no 新行；unique(case_id, version_no)）
- PDF 字节落对象存储，本表仅存 pdf_storage_key（禁止 Base64 入库）
- h5_token_hash：客户 H5 签名链接摘要（7 天可重复访问；重新生成即轮换失效）
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0010_g10_report_publishing"
down_revision: str | None = "0009_g9_indicator_marks"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "report_versions",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "case_id",
            sa.Integer(),
            sa.ForeignKey("analysis_cases.id"),
            nullable=False,
            index=True,
        ),
        sa.Column("version_no", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("content", sa.JSON(), nullable=False),
        sa.Column("doctor_review_note", sa.String(2000), nullable=True),
        sa.Column("generated_by", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("generated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("published_by", sa.Integer(), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("h5_token_hash", sa.String(64), nullable=True),
        sa.Column("h5_token_expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("pdf_storage_key", sa.String(255), nullable=True),
        sa.Column("is_demo", sa.Boolean(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.UniqueConstraint("case_id", "version_no", name="uq_report_versions_case_no"),
    )


def downgrade() -> None:
    op.drop_table("report_versions")
