"""配置（Knowledge-evidence-mode 卡 A 批 1）：AI_EVIDENCE_MODE / AI_KNOWLEDGE_TOP_K。

默认 rule_corpus / 3 = 现状零变化；非法模式值在 Settings 构造期即拒绝
（应用启动失败）；知识模式建议 dev 设 top_k 8。"""
import pytest
from pydantic import ValidationError

from app.core.config import Settings, get_settings


def test_default_evidence_mode_is_rule_corpus_with_top_k_3():
    settings = get_settings()
    assert settings.ai_evidence_mode == "rule_corpus"
    assert settings.ai_knowledge_top_k == 3


def test_invalid_evidence_mode_rejected_at_startup(monkeypatch):
    monkeypatch.setenv("AI_EVIDENCE_MODE", "knowledge_and_rules")
    with pytest.raises(ValidationError):
        Settings()


def test_env_overrides_evidence_mode_and_top_k(monkeypatch):
    monkeypatch.setenv("AI_EVIDENCE_MODE", "knowledge_only")
    monkeypatch.setenv("AI_KNOWLEDGE_TOP_K", "8")
    settings = Settings()
    assert settings.ai_evidence_mode == "knowledge_only"
    assert settings.ai_knowledge_top_k == 8


def test_top_k_must_be_positive(monkeypatch):
    monkeypatch.setenv("AI_KNOWLEDGE_TOP_K", "0")
    with pytest.raises(ValidationError):
        Settings()
