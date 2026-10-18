"""数据库引擎与会话（SQLAlchemy 2.x 同步风格，psycopg3）。"""
from collections.abc import Generator

from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.core.config import get_settings


class Base(DeclarativeBase):
    pass


def _engine_kwargs() -> dict:
    settings = get_settings()
    kwargs: dict = {"pool_pre_ping": True}
    if settings.db_schema:
        kwargs["connect_args"] = {"options": f"-csearch_path={settings.db_schema}"}
    return kwargs


engine = create_engine(get_settings().database_url, **_engine_kwargs())

SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def get_db() -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
