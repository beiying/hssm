"""LLM 可观测性旁路（Langfuse v3+/OTLP + Pydantic AI OpenTelemetry）。

设计原则：
1. 默认关闭（LANGFUSE_ENABLED=false）：测试与离线环境零初始化、零外发；
2. 只读旁路：不替代数据库 ai_agent_steps / token_usage / audit_logs 主账本；
3. 故障隔离：初始化、打点、评分、flush 任意环节抛错仅打 warning 日志，绝不中断
   AI 分析主流程，也绝不吞掉业务异常；
4. 去标识：只传 case_id / task_id / user_id（数值 ID）与模型/Prompt 版本等元数据，
   不传客户姓名、手机号或任何 API 密钥；
5. Fork 安全：按当前进程 PID 幂等缓存客户端，兼容 uvicorn / Dramatiq worker 进程。
"""
from collections.abc import Iterator
from contextlib import ExitStack, contextmanager
import logging
import os
import threading
from typing import Any

from langfuse import Langfuse, propagate_attributes
from pydantic_ai import Agent
from pydantic_ai.models.instrumented import InstrumentationSettings

from app.core.config import get_settings

logger = logging.getLogger(__name__)

_lock = threading.Lock()
_client: Any = None
_client_pid: int | None = None
_client_config_key: tuple[str, str, str, str, bool] | None = None


def _create_langfuse_client(**kwargs: Any) -> Langfuse:
    """工厂封装（便于测试替换而不触网）。"""
    return Langfuse(**kwargs)


def _propagate_attributes(**kwargs: Any):
    """属性透传封装（便于测试断言）。"""
    return propagate_attributes(**kwargs)


def _config_tuple() -> tuple[bool, tuple[str, str, str, str, bool]]:
    settings = get_settings()
    enabled = bool(
        settings.langfuse_enabled
        and settings.langfuse_public_key.strip()
        and settings.langfuse_secret_key.strip()
        and settings.langfuse_base_url.strip()
    )
    key = (
        settings.langfuse_public_key.strip(),
        settings.langfuse_secret_key.strip(),
        settings.langfuse_base_url.strip().rstrip("/"),
        settings.env,
        bool(settings.langfuse_capture_content),
    )
    return enabled, key


def init_observability() -> Any | None:
    """按当前进程 PID 幂等初始化 Langfuse 客户端与 Pydantic AI OTel 插桩。

    关闭、缺密钥或初始化异常时返回 None（不抛错）。
    """
    global _client, _client_pid, _client_config_key
    enabled, key = _config_tuple()
    pid = os.getpid()

    with _lock:
        if not enabled:
            _client = None
            _client_pid = None
            _client_config_key = None
            try:
                Agent.instrument_all(False)
            except Exception as exc:  # noqa: BLE001
                logger.warning("关闭 Pydantic AI 插桩失败（已忽略）：%s", exc)
            return None

        if _client is not None and _client_pid == pid and _client_config_key == key:
            return _client

        public_key, secret_key, base_url, env_name, capture_content = key
        try:
            client = _create_langfuse_client(
                public_key=public_key,
                secret_key=secret_key,
                base_url=base_url,
                environment=env_name,
                # FastAPI 0.143 自带 OTel 埋点（scope=fastapi）：全局 TracerProvider
                # 注册后，每个 HTTP 请求（含前端 3 秒一次的任务轮询）都会被导成
                # 一条独立 trace 刷屏——屏蔽该 scope，只保留 LLM 观测树
                blocked_instrumentation_scopes=["fastapi"],
            )
            Agent.instrument_all(
                InstrumentationSettings(include_content=capture_content)
            )
            _client = client
            _client_pid = pid
            _client_config_key = key
            return _client
        except Exception as exc:  # noqa: BLE001
            logger.warning("Langfuse 初始化失败，已降级为关闭（不影响业务）：%s", exc)
            _client = None
            _client_pid = None
            _client_config_key = None
            return None


def flush_observability() -> None:
    """安全刷新缓冲中的 trace（worker 任务结束与测试收尾调用）。"""
    client = _client
    if client is None:
        return
    try:
        client.flush()
    except Exception as exc:  # noqa: BLE001
        logger.warning("Langfuse flush 失败（已忽略）：%s", exc)


def shutdown_observability() -> None:
    """进程退出时优雅关闭 Langfuse 客户端。"""
    global _client, _client_pid, _client_config_key
    with _lock:
        client = _client
        _client = None
        _client_pid = None
        _client_config_key = None
    if client is None:
        return
    try:
        client.shutdown()
    except Exception as exc:  # noqa: BLE001
        logger.warning("Langfuse shutdown 失败（已忽略）：%s", exc)


def reset_observability_for_tests() -> None:
    """测试专用：清空进程内缓存并关闭 Pydantic AI 全局插桩。"""
    global _client, _client_pid, _client_config_key
    with _lock:
        _client = None
        _client_pid = None
        _client_config_key = None
    Agent.instrument_all(False)


def _safe_update(span: Any, **kwargs: Any) -> None:
    if span is None:
        return
    try:
        span.update(**kwargs)
    except Exception as exc:  # noqa: BLE001
        logger.warning("Langfuse span.update 失败（已忽略）：%s", exc)


@contextmanager
def trace_full_analysis(
    *,
    task_id: int,
    case_id: int,
    triggered_by: int,
    evidence_mode: str,
    model_version: str | None,
    prompt_versions: dict[str, Any] | None,
    rule_set_version: str | None,
    is_demo: bool,
) -> Iterator[Any]:
    """三引擎 full_analysis 任务级根 Trace。

    异常语义：Langfuse 自身故障不中断业务；业务代码抛出的异常会记为 ERROR 并原样上抛。
    """
    client = init_observability()
    if client is None:
        yield None
        return

    settings = get_settings()
    metadata = {
        "task_id": str(task_id),
        "case_id": str(case_id),
        "evidence_mode": evidence_mode,
        "model_version": str(model_version or ""),
        "rule_set_version": str(rule_set_version or ""),
        "is_demo": str(is_demo),
    }
    root_meta: dict[str, Any] = {
        "task_id": task_id,
        "case_id": case_id,
        "evidence_mode": evidence_mode,
        "model_version": model_version,
        "prompt_versions": prompt_versions or {},
        "rule_set_version": rule_set_version,
        "is_demo": is_demo,
    }
    tags = [settings.env, evidence_mode, "full_analysis"]

    stack = ExitStack()
    span: Any = None
    entered = False
    try:
        span = stack.enter_context(
            client.start_as_current_observation(
                name="full_analysis",
                as_type="agent",
                metadata=root_meta,
            )
        )
        stack.enter_context(
            _propagate_attributes(
                trace_name="full_analysis",
                session_id=f"case-{case_id}",
                user_id=f"user-{triggered_by}",
                metadata=metadata,
                tags=tags,
            )
        )
        entered = True
    except Exception as exc:  # noqa: BLE001
        logger.warning("Langfuse 启动 full_analysis trace 失败（已忽略）：%s", exc)
        try:
            stack.close()
        except Exception:  # noqa: BLE001
            pass
        span = None
        entered = False

    if not entered:
        yield None
        return

    try:
        yield span
    except BaseException as exc:
        _safe_update(
            span,
            level="ERROR",
            status_message=str(exc)[:500],
            output={"status": "failed", "error": str(exc)[:500]},
        )
        record_task_outcome(status="failed", error=str(exc)[:500])
        raise
    finally:
        try:
            stack.close()
        except Exception as exc:  # noqa: BLE001
            logger.warning("Langfuse 关闭 full_analysis trace 失败（已忽略）：%s", exc)
        flush_observability()


@contextmanager
def trace_stage(stage: str, attempt: int) -> Iterator[Any]:
    """单阶段、单投尝试的子 Span（state/decision/knowledge × attempt 1/2）。"""
    client = _client
    if client is None:
        yield None
        return

    cm: Any = None
    span: Any = None
    try:
        cm = client.start_as_current_observation(
            name=f"stage.{stage}.attempt_{attempt}",
            as_type="span",
            metadata={"stage": stage, "attempt": attempt},
        )
        span = cm.__enter__()
    except Exception as exc:  # noqa: BLE001
        logger.warning("Langfuse 启动 stage span 失败（已忽略）：%s", exc)
        cm = None
        span = None

    if cm is None:
        yield None
        return

    try:
        yield span
    except BaseException as exc:
        _safe_update(span, level="ERROR", status_message=str(exc)[:500])
        raise
    finally:
        try:
            cm.__exit__(None, None, None)
        except Exception as exc:  # noqa: BLE001
            logger.warning("Langfuse 关闭 stage span 失败（已忽略）：%s", exc)


def record_stage_usage(span: Any, usage: dict[str, Any] | None) -> None:
    if span is None or not usage:
        return
    _safe_update(span, metadata={"usage": usage})


def record_wall_rejection(stage: str, attempt: int, issues: list[str]) -> None:
    """在当前 Trace/Span 下记录校验墙驳回事件。"""
    client = _client
    if client is None:
        return
    try:
        client.create_event(
            name="wall_rejected",
            level="WARNING",
            status_message=f"{stage} attempt {attempt} rejected ({len(issues)} issues)",
            metadata={
                "stage": stage,
                "attempt": attempt,
                "issue_count": len(issues),
                "issues": issues,
            },
        )
    except Exception as exc:  # noqa: BLE001
        logger.warning("Langfuse 记录 wall_rejected 事件失败（已忽略）：%s", exc)


def record_knowledge_fallback(attempt: int, fallback_pairs: list[list[str]]) -> None:
    """在当前 Trace/Span 下记录专业解读段证据不足回落事件。"""
    client = _client
    if client is None:
        return
    try:
        client.create_event(
            name="knowledge_fallback",
            level="DEFAULT",
            metadata={
                "attempt": attempt,
                "fallback_count": len(fallback_pairs),
                "fallback_pairs": fallback_pairs,
            },
        )
    except Exception as exc:  # noqa: BLE001
        logger.warning("Langfuse 记录 knowledge_fallback 事件失败（已忽略）：%s", exc)


def record_task_outcome(
    *,
    status: str,
    score: float | int | None = None,
    score_grade: str | None = None,
    token_total: int | None = None,
    error: str | None = None,
    span: Any = None,
) -> None:
    """记录任务终态评分与输出摘要。"""
    client = _client
    if client is None:
        return
    if span is not None and status == "succeeded":
        _safe_update(
            span,
            output={
                "status": status,
                "score": score,
                "score_grade": score_grade,
                "token_total": token_total,
            },
        )
    try:
        client.score_current_trace(
            name="task_succeeded",
            value=1 if status == "succeeded" else 0,
            data_type="NUMERIC",
            comment=(error[:200] if error else None),
        )
        if score is not None:
            client.score_current_trace(
                name="health_score",
                value=float(score),
                data_type="NUMERIC",
                comment=score_grade,
            )
    except Exception as exc:  # noqa: BLE001
        logger.warning("Langfuse 记录终态 score 失败（已忽略）：%s", exc)


@contextmanager
def trace_legacy_generation(
    *,
    model: str,
    messages: list[dict[str, Any]],
    temperature: float = 0.0,
) -> Iterator[Any]:
    """旧版 DeepSeekProvider._chat（直接 httpx）的轻量 generation 观测包装。"""
    client = init_observability()
    if client is None:
        yield None
        return

    settings = get_settings()
    cm: Any = None
    gen: Any = None
    try:
        cm = client.start_as_current_observation(
            name="legacy_explanation.chat",
            as_type="generation",
            model=model,
            input=messages if settings.langfuse_capture_content else None,
            model_parameters={"temperature": temperature},
        )
        gen = cm.__enter__()
    except Exception as exc:  # noqa: BLE001
        logger.warning("Langfuse 启动 legacy generation 失败（已忽略）：%s", exc)
        cm = None
        gen = None

    if cm is None:
        yield None
        return

    try:
        yield gen
    except BaseException as exc:
        _safe_update(gen, level="ERROR", status_message=str(exc)[:500])
        raise
    finally:
        try:
            cm.__exit__(None, None, None)
        except Exception as exc:  # noqa: BLE001
            logger.warning("Langfuse 关闭 legacy generation 失败（已忽略）：%s", exc)
        flush_observability()


def finish_legacy_generation(
    gen: Any, *, content: str, usage: dict[str, Any] | None
) -> None:
    if gen is None:
        return
    settings = get_settings()
    usage_details: dict[str, int] | None = None
    if isinstance(usage, dict):
        usage_details = {
            k: int(v)
            for k, v in (
                ("input", usage.get("prompt_tokens")),
                ("output", usage.get("completion_tokens")),
                ("total", usage.get("total_tokens")),
            )
            if v is not None
        } or None
    _safe_update(
        gen,
        output=content if settings.langfuse_capture_content else None,
        usage_details=usage_details,
    )
