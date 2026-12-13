"""Schema 层（Knowledge-evidence-mode 卡 A 批 1）：三结果 citations、引用 kind、
任务 evidence_mode、文档 doc_kind——全部带默认值，现状构造处零改动、输出零变化。"""
from datetime import UTC, datetime

import pytest
from pydantic import ValidationError

from app.db.base import Base
from app.models.knowledge_document import DOC_KINDS
from app.schemas.admin import KnowledgeImportIn
from app.schemas.ai import AiCitationOut, AiTaskBrief
from app.schemas.citation import CitationSnapshotOut
from app.schemas.intervention import InterventionCategoryOut
from app.schemas.knowledge import KnowledgeDocumentOut, KnowledgeSearchItem
from app.schemas.risk import RiskCitationOut
from app.schemas.state import StateCitationOut, SystemStateOut

_NOW = datetime(2026, 12, 2, tzinfo=UTC)


def _state_out() -> SystemStateOut:
    return SystemStateOut(
        system="metabolic",
        system_name="代谢",
        algorithm_state="stable",
        unassessed_reason=None,
        hit_rule_codes=[],
        inputs=[],
        matched=[],
        suppressed=[],
        doctor_final_state=None,
        doctor_final_reason=None,
        doctor_final_by=None,
        doctor_final_at=None,
    )


def _category_out() -> InterventionCategoryOut:
    return InterventionCategoryOut(
        category="lifestyle",
        category_name="生活方式",
        status="recommended",
        empty_reason=None,
        empty_reason_text=None,
        items=[],
        filtered=[],
        conflict_suppressed=[],
        hit_rule_codes=[],
        doctor_final_status=None,
        doctor_final_reason=None,
        doctor_final_by=None,
        doctor_final_at=None,
        is_demo=True,
    )


def _citation_kwargs() -> dict:
    return dict(
        id=1,
        source_id=1,
        document_id=1,
        chunk_id=1,
        title="文档",
        version="1",
        page=1,
        section="2.1",
        quote="原文",
        is_demo=True,
    )


# ---------------------------------------------------------------- doc_kind 值域


def test_doc_kinds_cover_literature_and_three_rule_subclasses():
    assert DOC_KINDS == ("literature", "rule_state", "rule_risk", "rule_intervention")


# ---------------------------------------------------------------- 三结果 citations


def test_state_out_citations_default_empty():
    assert _state_out().citations == []


def test_state_out_citations_rejects_conclusion_fields():
    """引用快照必须是结构化素材对象（白名单字段），裸塞医学结论字典须被拒绝。"""
    kwargs = _state_out().model_dump()
    kwargs["citations"] = [{"state": "risk"}]
    with pytest.raises(ValidationError):
        SystemStateOut(**kwargs)


def test_intervention_category_out_citations_default_empty():
    assert _category_out().citations == []


# ---------------------------------------------------------------- 引用 kind


def test_risk_citation_out_kind_defaults_literature():
    out = RiskCitationOut(risk_result_id=1, **_citation_kwargs())
    assert out.kind == "literature"


def test_ai_citation_out_kind_defaults_literature():
    out = AiCitationOut(explanation_id=1, **_citation_kwargs())
    assert out.kind == "literature"


def test_citation_kind_rejects_unknown_value():
    with pytest.raises(ValidationError):
        RiskCitationOut(risk_result_id=1, kind="guideline", **_citation_kwargs())


# ---------------------------------------------------------------- 任务 evidence_mode


def test_task_brief_evidence_mode_defaults_rule_corpus():
    brief = AiTaskBrief(
        id=1,
        case_id=1,
        status="succeeded",
        model_version="deepseek-chat",
        triggered_by=1,
        started_at=_NOW,
        finished_at=_NOW,
        error=None,
        rule_set_version="demo-rules-1",
        knowledge_version="demo-knowledge-1",
        is_demo=True,
        created_at=_NOW,
    )
    assert brief.evidence_mode == "rule_corpus"


# ---------------------------------------------------------------- 文档 doc_kind


def test_import_in_doc_kind_defaults_literature():
    payload = KnowledgeImportIn(
        title="文档", text="正文"
    )
    assert payload.doc_kind == "literature"


def test_import_in_accepts_rule_subclass():
    payload = KnowledgeImportIn(
        title="阈值表", text="正文",
        doc_kind="rule_state",
    )
    assert payload.doc_kind == "rule_state"


def test_import_in_source_name_optional_closed_set():
    """来源名称非必填 + 闭集（期刊 / 论文 / 中华医学会 / 卫健委）。"""
    assert KnowledgeImportIn(title="文档", text="正文").source_name is None
    assert (
        KnowledgeImportIn(title="文档", text="正文", source_name="卫健委").source_name
        == "卫健委"
    )
    with pytest.raises(ValidationError):
        KnowledgeImportIn(title="文档", text="正文", source_name="随便填写")


def test_import_in_rejects_unknown_doc_kind():
    with pytest.raises(ValidationError):
        KnowledgeImportIn(
            title="文档", text="正文",
            doc_kind="guideline",
        )


def test_search_item_and_document_out_carry_doc_kind():
    item = KnowledgeSearchItem(
        chunk_id=1, document_id=1, title="文档", version="1",
        system="metabolic", section="2.1", page=1, content="片段",
        is_demo=True, score=0.7,
    )
    assert item.doc_kind == "literature"
    doc = KnowledgeDocumentOut(
        id=1, title="文档", source_name="来源", version="1",
        system="metabolic", status="active", is_demo=True,
        embedding_provider="local_hash", chunk_count=1, created_at=_NOW,
    )
    assert doc.doc_kind == "literature"


# ---------------------------------------------------------------- 三种表行引用统一继承（重构特征化）


def _snapshot_row(**fk):
    from types import SimpleNamespace

    return SimpleNamespace(
        id=1, source_id=1, document_id=1, chunk_id=1, title="文档",
        version="1", page=1, section="2.1", quote="原文",
        is_demo=True, **fk,
    )


@pytest.mark.parametrize(
    ("cls", "fk_field"),
    [
        (StateCitationOut, "state_result_id"),
        (RiskCitationOut, "risk_result_id"),
        (AiCitationOut, "explanation_id"),
    ],
)
def test_row_citation_outs_are_snapshot_plus_id_and_fk(cls, fk_field):
    """状态 / 风险 / 解释三种表行引用 = CitationSnapshotOut 素材字段 + id + 外键，无多无少。"""
    assert set(cls.model_fields) == set(CitationSnapshotOut.model_fields) | {"id", fk_field}
    assert cls.model_config.get("from_attributes") is True


@pytest.mark.parametrize(
    ("cls", "fk_field"),
    [
        (StateCitationOut, "state_result_id"),
        (RiskCitationOut, "risk_result_id"),
        (AiCitationOut, "explanation_id"),
    ],
)
def test_row_citation_outs_validate_orm_like_rows(cls, fk_field):
    """from_attributes 随继承生效：ORM 行对象直接校验，kind 缺省为 literature。"""
    out = cls.model_validate(_snapshot_row(**{fk_field: 7}))
    assert out.id == 1 and getattr(out, fk_field) == 7
    assert out.kind == "literature"
    assert out.quote == "原文"


# ---------------------------------------------------------------- 模型注册


def test_state_citation_model_registered_with_fk():
    table = Base.metadata.tables["state_citations"]
    fk_targets = {
        fk.column.table.name
        for fk in table.foreign_keys
        if fk.parent.name == "state_result_id"
    }
    assert fk_targets == {"system_state_results"}
    assert "kind" in table.columns and "citations" not in table.columns
