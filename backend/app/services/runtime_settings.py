"""运行时分析依据配置：库覆盖优先，否则回落 Settings / .env。

每次调用现读数据库，API 与 worker 无需重启即可在下一次分析 / 检索生效。
非法库值拒绝使用，避免静默切到另一条依据通路。
"""
from dataclasses import dataclass
from typing import Literal

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models.runtime_setting import RuntimeSetting
from app.models.user import User

EvidenceMode = Literal["rule_corpus", "knowledge_only"]
SettingSource = Literal["env", "admin"]

KEY_EVIDENCE_MODE = "ai_evidence_mode"
KEY_KNOWLEDGE_TOP_K = "ai_knowledge_top_k"
KEY_KNOWLEDGE_MIN_SCORE = "knowledge_min_score"
RUNTIME_KEYS = (KEY_EVIDENCE_MODE, KEY_KNOWLEDGE_TOP_K, KEY_KNOWLEDGE_MIN_SCORE)

EVIDENCE_MODES = ("rule_corpus", "knowledge_only")
TOP_K_MIN = 1
TOP_K_MAX = 20
MIN_SCORE_MIN = 0.0
MIN_SCORE_MAX = 1.0


@dataclass(frozen=True)
class RuntimeAiSettings:
    evidence_mode: EvidenceMode
    knowledge_top_k: int
    knowledge_min_score: float
    evidence_mode_source: SettingSource
    knowledge_top_k_source: SettingSource
    knowledge_min_score_source: SettingSource

    def as_dict(self) -> dict[str, str | int | float]:
        return {
            "evidence_mode": self.evidence_mode,
            "knowledge_top_k": self.knowledge_top_k,
            "knowledge_min_score": self.knowledge_min_score,
        }


def _parse_evidence_mode(raw: str) -> EvidenceMode:
    if raw not in EVIDENCE_MODES:
        raise ValueError(f"runtime_settings.{KEY_EVIDENCE_MODE} 非法值：{raw}")
    return raw  # type: ignore[return-value]


def _parse_top_k(raw: str) -> int:
    try:
        value = int(raw)
    except ValueError as exc:
        raise ValueError(f"runtime_settings.{KEY_KNOWLEDGE_TOP_K} 非法值：{raw}") from exc
    if value < TOP_K_MIN or value > TOP_K_MAX:
        raise ValueError(f"runtime_settings.{KEY_KNOWLEDGE_TOP_K} 超出范围：{raw}")
    return value


def _parse_min_score(raw: str) -> float:
    try:
        value = float(raw)
    except ValueError as exc:
        raise ValueError(
            f"runtime_settings.{KEY_KNOWLEDGE_MIN_SCORE} 非法值：{raw}"
        ) from exc
    if value < MIN_SCORE_MIN or value > MIN_SCORE_MAX:
        raise ValueError(f"runtime_settings.{KEY_KNOWLEDGE_MIN_SCORE} 超出范围：{raw}")
    return value


def resolve_runtime_ai_settings(db: Session) -> RuntimeAiSettings:
    settings = get_settings()
    rows = {
        row.key: row.value
        for row in db.scalars(
            select(RuntimeSetting).where(RuntimeSetting.key.in_(RUNTIME_KEYS))
        )
    }

    if KEY_EVIDENCE_MODE in rows:
        evidence_mode = _parse_evidence_mode(rows[KEY_EVIDENCE_MODE])
        evidence_mode_source: SettingSource = "admin"
    else:
        evidence_mode = settings.ai_evidence_mode
        evidence_mode_source = "env"

    if KEY_KNOWLEDGE_TOP_K in rows:
        knowledge_top_k = _parse_top_k(rows[KEY_KNOWLEDGE_TOP_K])
        knowledge_top_k_source: SettingSource = "admin"
    else:
        knowledge_top_k = settings.ai_knowledge_top_k
        knowledge_top_k_source = "env"

    if KEY_KNOWLEDGE_MIN_SCORE in rows:
        knowledge_min_score = _parse_min_score(rows[KEY_KNOWLEDGE_MIN_SCORE])
        knowledge_min_score_source: SettingSource = "admin"
    else:
        knowledge_min_score = settings.knowledge_min_score
        knowledge_min_score_source = "env"

    return RuntimeAiSettings(
        evidence_mode=evidence_mode,
        knowledge_top_k=knowledge_top_k,
        knowledge_min_score=knowledge_min_score,
        evidence_mode_source=evidence_mode_source,
        knowledge_top_k_source=knowledge_top_k_source,
        knowledge_min_score_source=knowledge_min_score_source,
    )


def _upsert(db: Session, key: str, value: str, user_id: int) -> None:
    row = db.get(RuntimeSetting, key)
    if row is None:
        db.add(RuntimeSetting(key=key, value=value, updated_by=user_id))
        return
    row.value = value
    row.updated_by = user_id


def save_runtime_ai_settings(
    db: Session,
    user: User,
    *,
    evidence_mode: EvidenceMode,
    knowledge_top_k: int,
    knowledge_min_score: float,
) -> RuntimeAiSettings:
    _parse_evidence_mode(evidence_mode)
    _parse_top_k(str(knowledge_top_k))
    _parse_min_score(str(knowledge_min_score))
    _upsert(db, KEY_EVIDENCE_MODE, evidence_mode, user.id)
    _upsert(db, KEY_KNOWLEDGE_TOP_K, str(knowledge_top_k), user.id)
    _upsert(db, KEY_KNOWLEDGE_MIN_SCORE, str(knowledge_min_score), user.id)
    db.commit()
    return resolve_runtime_ai_settings(db)


def reset_runtime_ai_settings(db: Session) -> RuntimeAiSettings:
    db.execute(delete(RuntimeSetting).where(RuntimeSetting.key.in_(RUNTIME_KEYS)))
    db.commit()
    return resolve_runtime_ai_settings(db)
