"""Dramatiq worker 进程。启动：uv run dramatiq app.workers"""
import dramatiq
from dramatiq.brokers.redis import RedisBroker

from app.core.config import get_settings

broker = RedisBroker(url=get_settings().redis_url)
dramatiq.set_broker(broker)

# 关键：导入 actor 模块使其注册到 broker（否则 worker 无消费者）
from app.workers import ai_analysis, knowledge, ocr  # noqa: F401, E402
from app.ai.observability import init_observability  # noqa: E402

init_observability()
