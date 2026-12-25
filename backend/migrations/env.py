"""Alembic 迁移环境：连接串与引擎选项统一复用 app 的配置。"""
from logging.config import fileConfig

from alembic import context
from sqlalchemy import engine_from_config, pool

from app.core.config import get_settings
from app.db.base import Base
from app.models import (  # noqa: F401  确保模型注册到 metadata
    analysis_case,
    audit_log,
    customer,
    indicator_dictionary,
    knowledge_chunk,
    knowledge_document,
    ocr_indicator,
    ocr_task,
    report_file,
    runtime_setting,
    state_citation,
    state_rule,
    state_rule_execution,
    system_state_result,
    user,
)

config = config = context.config
if config.config_file_name is not None:
    fileConfig(config.config_file_name)

settings = get_settings()
config.set_main_option("sqlalchemy.url", settings.database_url)

target_metadata = Base.metadata


def _engine_options() -> dict:
    """测试等场景通过 DB_SCHEMA 指定隔离 schema（public 兜底解析 pgvector 类型）。"""
    if settings.db_schema:
        return {
            "connect_args": {"options": f"-csearch_path={settings.db_schema},public"},
            "pool_pre_ping": True,
        }
    return {"pool_pre_ping": True}


def run_migrations_offline() -> None:
    context.configure(
        url=settings.database_url,
        target_metadata=target_metadata,
        literal_binds=True,
        compare_type=True,
        dialect_opts={"paramstyle": "named"},
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    connectable = engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
        **_engine_options(),
    )
    with connectable.connect() as connection:
        context.configure(
            connection=connection, target_metadata=target_metadata, compare_type=True
        )
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
