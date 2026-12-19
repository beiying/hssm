"""体检报告常用指标名补进演示字典别名

Revision ID: 0020_report_indicator_aliases
Revises: 0019_retire_explanation_prompts
Create Date: 2026-12-19

只追加别名，不改标准名、单位与换算。全新库由 0003 读取当前夹具，本迁移幂等。
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0020_report_indicator_aliases"
down_revision: str | None = "0019_retire_explanation_prompts"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_ADDED = {
    "ALT": ["血清丙氨酸氨基转移酶"],
    "AST": ["天冬氨酸氨基转移酶", "血清天冬氨酸氨基转移酶"],
    "GGT": ["γ-谷氨酰基转移酶", "血清γ-谷氨酰基转移酶"],
    "CREA": ["血清肌酐"],
    "BUN": ["血清尿素"],
    "UA": ["尿酸", "血清尿酸"],
}


def upgrade() -> None:
    bind = op.get_bind()
    for code, aliases in _ADDED.items():
        row = bind.execute(
            sa.text("SELECT aliases FROM indicator_dictionary WHERE code = :code"),
            {"code": code},
        ).first()
        if row is None:
            continue
        current = list(row[0] or [])
        merged = current + [a for a in aliases if a not in current]
        bind.execute(
            sa.text("UPDATE indicator_dictionary SET aliases = :aliases WHERE code = :code").bindparams(
                sa.bindparam("aliases", type_=sa.JSON)
            ),
            {"aliases": merged, "code": code},
        )


def downgrade() -> None:
    bind = op.get_bind()
    for code, aliases in _ADDED.items():
        row = bind.execute(
            sa.text("SELECT aliases FROM indicator_dictionary WHERE code = :code"),
            {"code": code},
        ).first()
        if row is None:
            continue
        current = [a for a in (row[0] or []) if a not in aliases]
        bind.execute(
            sa.text("UPDATE indicator_dictionary SET aliases = :aliases WHERE code = :code").bindparams(
                sa.bindparam("aliases", type_=sa.JSON)
            ),
            {"aliases": current, "code": code},
        )
