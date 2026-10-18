"""应用配置：环境变量优先，其次 backend/.env。"""
from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict

_DEV_SECRET = "dev-insecure-secret-key"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8", extra="ignore"
    )

    env: str = "dev"  # dev / test / prod
    database_url: str = "postgresql+psycopg://localhost/hssm_dev"
    secret_key: str = _DEV_SECRET
    access_token_expire_minutes: int = 720  # 12 小时工作时段
    db_schema: str | None = None  # 测试隔离用：设置后引擎 search_path 指向该 schema
    cors_origins: str = "http://localhost:5173"

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    def validate_runtime(self) -> None:
        """生产环境禁止使用开发默认密钥。"""
        if self.env == "prod" and self.secret_key == _DEV_SECRET:
            raise RuntimeError("生产环境必须通过 SECRET_KEY 提供独立密钥")


@lru_cache
def get_settings() -> Settings:
    return Settings()
