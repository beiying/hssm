"""退役 G6 解释提示词（用户 2026-12-16 拍板）

Revision ID: 0019_retire_explanation_prompts
Create Date: 2026-12-16

删除 prompt_templates 中 ai_explanation_system / ai_explanation_user 的全部版本。
这两条只服务已退役的 explanation 任务；三引擎分析不读取。
历史 ai_analysis_tasks.prompt_versions 快照无外键，保留不改。
downgrade 按 0011 口径回插 v1 active、is_demo=true（中间版本不可恢复）。
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0019_retire_explanation_prompts"
down_revision: str | None = "0018_async_knowledge_embed"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

def upgrade() -> None:
    op.execute(
        sa.text(
            "DELETE FROM prompt_templates WHERE key IN "
            "('ai_explanation_system', 'ai_explanation_user')"
        )
    )


def downgrade() -> None:
    from app.ai.deepseek_provider import _SYSTEM_PROMPT
    from app.models.prompt_template import KEY_SYSTEM, KEY_USER, PLACEHOLDER

    bind = op.get_bind()
    bind.execute(
        sa.text(
            "INSERT INTO prompt_templates"
            " (key, content, version, status, is_demo, created_at)"
            " SELECT :k, :c, 1, 'active', true, now()"
            " WHERE NOT EXISTS ("
            "   SELECT 1 FROM prompt_templates WHERE key = :k AND version = 1"
            " )"
        ),
        [{"k": KEY_SYSTEM, "c": _SYSTEM_PROMPT}, {"k": KEY_USER, "c": PLACEHOLDER}],
    )
