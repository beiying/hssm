"""full_analysis 编排器（AI-triple-engine）：一次任务、三段顺序调用。

流程：输入快照 → 语料装载（规则全量 + 知识预检索）→ 阶段 1 State →
阶段 2 Decision → 阶段 3 Knowledge（每段：runner 执行 → 契约墙校验 →
违规带纠正重试一次 → 仍败 failed）→ 确定性评分 → 全部校验通过后统一落库。

医学红线（D13 登记路径下全维持）：
- 输出校验墙四层：结构（枚举/条数/闭集/必填互斥）/ 拒答（无依据必拒）/
  禁词（代码层）/ 重试失败如实 failed——编排无关、Provider 无关；
- agent 工具全只读，落库统一在全部校验后由本模块执行；
- is_demo OR 三链：Provider 演示 OR 引用知识演示 OR 引用规则演示；
- 追溯四要素：input_snapshot + ai_agent_steps 逐轮轨迹 + 三段原始输出 +
  模型/Prompt 版本——可回放、不可复算（如实登记）。
"""
import json
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from pydantic import ValidationError
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.ai import observability as obs
from app.ai import runner as runner_mod
from app.ai.contracts import (
    ContractError,
    DecisionOutput,
    EvidenceVisibility,
    KnowledgeOutput,
    StateOutput,
    check_forbidden_texts,
    split_knowledge_wall,
    validate_decision,
    validate_state,
)
from app.ai.corpus import (
    RuleCorpus,
    build_knowledge_refs,
    build_ref_snapshots,
    load_category_systems,
    load_risk_whitelist,
    load_rule_corpus,
    load_rule_documents,
)
from app.ai.runner import (
    STAGE_DECISION,
    STAGE_KNOWLEDGE,
    STAGE_STATE,
    RunnerGuardError,
    StageContext,
    StageResult,
)
from app.ai.provider import citation_snapshot
from app.ai.scoring import ScoreResult, compute_score
from app.core.config import get_settings
from app.services.runtime_settings import resolve_runtime_ai_settings
from app.knowledge.search_service import search_chunks
from app.models.ai_agent_step import AiAgentStep
from app.models.ai_analysis_task import (
    ANALYSIS_FULL,
    EVIDENCE_KNOWLEDGE_ONLY,
    STAGE_DONE,
    STATUS_SUCCEEDED,
    AiAnalysisTask,
)
from app.models.ai_analysis_version import (
    DOCTOR_STATUS_PENDING,
    LAYER_GENERATED,
    AiAnalysisVersion,
)
from app.models.ai_explanation import AiExplanation
from app.models.analysis_case import AnalysisCase
from app.models.customer import Customer
from app.models.intervention_result import InterventionResult
from app.models.knowledge_citation import KnowledgeCitation
from app.models.knowledge_document import (
    DOC_KIND_RULE_INTERVENTION,
    DOC_KIND_RULE_RISK,
    DOC_KIND_RULE_STATE,
)
from app.models.review_recommendation import ReviewRecommendation
from app.models.risk_citation import RiskCitation
from app.models.risk_definition import RiskDefinition
from app.models.risk_result import RiskResult
from app.models.state_citation import StateCitation
from app.models.system_state_result import SOURCE_AI, SystemStateResult
from app.rules.engine import SYSTEM_LABELS, SYSTEMS
from app.rules.intervention_engine import CATEGORY_LABELS
from app.rules.risk_engine import STATUS_ASSESSED
from app.schemas.knowledge import KnowledgeSearchItem

DIMENSIONS = ("clinical", "functional", "longevity")
# 干预文献检索 top-k（Knowledge-evidence-mode：拍板 B——State 段之后无系统过滤检索；
# 接线与追加编号归批 4）
INTERVENTION_LIT_TOP_K = 6


class OrchestratorError(RuntimeError):
    """编排失败（契约重试耗尽/护栏拦截/数据不足）：任务 failed 的原因载体。"""


# ---------------------------------------------------------------- 输入组装


def _build_input_snapshot(db: Session, case: AnalysisCase) -> dict[str, Any]:
    """已确认指标（标准名/数值/单位/参考范围）+ 文字描述 + 性别/年龄。

    去标识：不含姓名/手机号（D11 外发范围）；无可计算任务视为数据不足。
    """
    from app.models.ocr_indicator import OcrIndicator
    from app.models.ocr_task import OcrTask
    from app.services.state_service import _calculable_tasks

    tasks = _calculable_tasks(db, case.id)
    if not tasks:
        raise OrchestratorError(
            "该AI分析下无可计算数据：请先上传报告并完成 OCR 校验（确认后存在有效"
            "映射的任务才可分析）"
        )
    rows = db.execute(
        select(OcrIndicator, OcrTask)
        .join(OcrTask, OcrIndicator.ocr_task_id == OcrTask.id)
        .where(
            OcrTask.id.in_([t.id for t in tasks]),
            OcrIndicator.normalized_indicator_id.is_not(None),
            OcrIndicator.normalized_value.is_not(None),
        )
        .order_by(OcrIndicator.id)
    ).all()
    from app.services.indicator_service import _effective_unit_and_reference

    indicators = [
        {
            "code": row.dictionary.code,
            "standard_name": row.dictionary.standard_name,
            "value": row.normalized_value,
            "unit": row.normalized_unit or row.dictionary.standard_unit,
            # 单位写在参考范围之后时，快照只保留范围本身；raw 留痕不改
            "reference_range": _effective_unit_and_reference(
                row.raw_unit, row.raw_reference_range
            )[1],
            "source": {"task_id": task.id, "row_id": row.id},
        }
        for row, task in rows
    ]
    text_blocks = [
        {"task_id": t.id, **block}
        for t in tasks
        for block in (t.result or {}).get("text_blocks", [])
    ]
    customer: Customer = case.customer
    return {
        "indicators": indicators,
        "text_blocks": text_blocks,
        "basic_info": {
            "gender": customer.gender,
            "age": _age_years(customer, case),
        },
    }


def _age_years(customer: Customer, case: AnalysisCase) -> int | None:
    birth = customer.birth_date
    if birth is None:
        return None
    d = case.case_date
    return d.year - birth.year - ((d.month, d.day) < (birth.month, birth.day))


def _system_indicator_codes(corpus: RuleCorpus) -> dict[str, set[str]]:
    """系统 → 相关指标码（State 规则引用关系推导；演示脚本与检索共用）。"""
    codes: dict[str, set[str]] = {}
    for block in corpus.state_blocks:
        indicator = str((block.get("condition") or {}).get("indicator", ""))
        if indicator:
            codes.setdefault(block["system"], set()).add(indicator)
    return codes


def _category_indicator_codes(corpus: RuleCorpus) -> dict[str, set[str]]:
    """风险类别 → 相关指标码（Risk 规则引用关系推导）。"""
    codes: dict[str, set[str]] = {}
    for block in corpus.risk_blocks:
        indicator = str((block.get("condition") or {}).get("indicator", ""))
        if indicator:
            codes.setdefault(block["definition_code"], set()).add(indicator)
    return codes


@dataclass
class EvidenceLoad:
    """依据装载结果（Knowledge-evidence-mode）：模式 + 规则语料 + 规则型文档分组。"""

    mode: str
    knowledge_only: bool
    corpus: RuleCorpus
    rule_documents: dict[str, list[dict[str, Any]]]


def _load_evidence(db: Session) -> EvidenceLoad:
    """依据装载分支：按 AI_EVIDENCE_MODE 二选一。

    knowledge_only：不调 load_rule_corpus（「关闸不拆」——空 RuleCorpus、闭集空、
    rule_set_version=none），改调 load_rule_documents（规则型三子类全量分组）；
    rule_corpus（默认）：现状逐字不变。
    """
    mode = resolve_runtime_ai_settings(db).evidence_mode
    if mode == EVIDENCE_KNOWLEDGE_ONLY:
        return EvidenceLoad(mode, True, RuleCorpus(), load_rule_documents(db))
    return EvidenceLoad(mode, False, load_rule_corpus(db), {})


def _build_retrieval(
    db: Session,
    snapshot: dict[str, Any],
    system_codes: dict[str, set[str]],
    *,
    knowledge_only: bool,
) -> dict[str, list[dict[str, Any]]]:
    """按系统预检索（确定性）；top_k 取配置 AI_KNOWLEDGE_TOP_K（默认 3 = 原常量）。

    rule 模式：query = 系统名 + 本系统指标标准名（规则推导映射），截 200——逐字不变。
    知识模式：规则关闸后映射为空，query = 系统名 + 本案例全部已确认指标「标准名:值 单位」
    （快照顺序），**不截断**（用户 2026-12-02 拍板；上限只由 embedding 接口单条输入
    决定，超限如实失败）；向量检索排除规则型文档（已全量装载编号，避免重复）。
    """
    retrieval: dict[str, list[dict[str, Any]]] = {}
    runtime = resolve_runtime_ai_settings(db)
    top_k = runtime.knowledge_top_k
    min_score = runtime.knowledge_min_score
    with obs.trace_span(
        "retrieval.systems",
        {
            "knowledge_only": knowledge_only,
            "top_k": top_k,
            "min_score": min_score,
        },
    ):
        for system in SYSTEMS:
            label = SYSTEM_LABELS.get(system, system)
            if knowledge_only:
                query = " ".join(
                    [
                        label,
                        *(
                            f"{i['standard_name']}:{i['value']} {i['unit']}"
                            for i in snapshot["indicators"]
                        ),
                    ]
                )
                include_rule_kinds = False
            else:
                names = [
                    i["standard_name"]
                    for i in snapshot["indicators"]
                    if i["code"] in system_codes.get(system, set())
                ]
                query = " ".join([label, *names])[:200]
                include_rule_kinds = True
            with obs.trace_retriever(
                f"retrieval.system.{system}",
                query,
                {
                    "system": system,
                    "top_k": top_k,
                    "min_score": min_score,
                    "include_rule_kinds": include_rule_kinds,
                    "knowledge_only": knowledge_only,
                },
            ) as span:
                if knowledge_only:
                    hits = search_chunks(
                        db, query, top_k, system, include_rule_kinds=False
                    )
                else:
                    hits = search_chunks(db, query, top_k, system)
                obs.record_retriever_hits(span, hits)
            retrieval[system] = [item.model_dump() for item in hits]
    return retrieval


def build_intervention_query(state_systems: list[str]) -> str:
    """干预文献 query（拍板 B）：五类中文名 + State 段非 stable 系统名（不含风险码）。"""
    return " ".join(
        [*CATEGORY_LABELS.values(), *(SYSTEM_LABELS.get(s, s) for s in state_systems)]
    )


def search_intervention_literature(
    db: Session, state_systems: list[str]
) -> list[KnowledgeSearchItem]:
    """干预文献检索：State 段之后、无系统过滤、top_k 6、排除规则型；Decision 与
    Knowledge 段可见、State 段不可见。结果按 chunk_id 与已编号块去重后追加编号
    （接线归批 4）。"""
    query = build_intervention_query(state_systems)
    if db is not None:
        min_score = resolve_runtime_ai_settings(db).knowledge_min_score
    else:
        min_score = get_settings().knowledge_min_score
    with obs.trace_retriever(
        "retrieval.intervention",
        query,
        {
            "system": None,
            "top_k": INTERVENTION_LIT_TOP_K,
            "min_score": min_score,
            "include_rule_kinds": False,
            "kind": "intervention",
        },
    ) as span:
        hits = search_chunks(
            db,
            query,
            INTERVENTION_LIT_TOP_K,
            None,
            include_rule_kinds=False,
        )
        obs.record_retriever_hits(span, hits)
        return hits


def _kind_refs(refs: dict[int, dict], *kinds: str) -> set[int]:
    return {r for r, snap in refs.items() if snap.get("kind") in kinds}


def _stage_visibility(
    stage: str,
    refs: dict[int, dict],
    ref_system: dict[int, str | None],
    intervention_ref_nums: set[int],
    category_systems: dict[str, str],
) -> EvidenceVisibility:
    """本段可见编号集（知识模式；卡 A 默认取值第 4 项）。

    State：状态规则块 + 各系统文献（不含风险 / 干预规则块与干预文献）——跨系统
    （system=None）状态块对每个系统可见；Decision：风险 + 干预规则块 + 全部文献 +
    干预文献（不含状态规则块），by_system 按风险类别给出（风险块 ∪ 所属系统文献）；
    Knowledge：全部。子类不做引用类型硬校验，墙只认编号。
    """
    literature = _kind_refs(refs, "literature")
    per_system_lit = literature - intervention_ref_nums
    if stage == STAGE_STATE:
        state_blocks = _kind_refs(refs, DOC_KIND_RULE_STATE)
        by_system = {
            system: frozenset(
                {r for r in state_blocks if ref_system.get(r) in (system, None)}
                | {r for r in per_system_lit if ref_system.get(r) == system}
            )
            for system in SYSTEMS
        }
        return EvidenceVisibility(frozenset(state_blocks | per_system_lit), by_system)
    if stage == STAGE_DECISION:
        decision_blocks = _kind_refs(refs, DOC_KIND_RULE_RISK, DOC_KIND_RULE_INTERVENTION)
        risk_blocks = _kind_refs(refs, DOC_KIND_RULE_RISK)
        by_system = {
            code: frozenset(
                risk_blocks
                | {r for r in per_system_lit if ref_system.get(r) == system}
            )
            for code, system in category_systems.items()
        }
        return EvidenceVisibility(frozenset(decision_blocks | literature), by_system)
    return EvidenceVisibility(frozenset(refs), {})


def _evidence_materials(refs: dict[int, dict], numbers) -> list[dict[str, Any]]:
    """编号集 → 依据材料列表（升序；content 截 400 与 knowledge_view 同口径）。"""
    return [
        {
            "ref": r,
            "kind": refs[r]["kind"],
            "title": refs[r]["title"],
            "section": refs[r]["section"],
            "content": str(refs[r]["quote"])[:400],
            "is_demo": refs[r]["is_demo"],
        }
        for r in sorted(numbers)
    ]


def _append_intervention_refs(
    db: Session,
    refs: dict[int, dict],
    ref_system: dict[int, str | None],
    non_stable_systems: list[str],
) -> list[dict[str, Any]]:
    """干预文献检索（拍板 B：State 段之后）并追加编号：按 chunk_id 与已编号块去重，
    接续现有编号；返回新增材料列表（Decision / Knowledge 段可见）。"""
    seen = {snap["chunk_id"] for snap in refs.values()}
    added: list[dict[str, Any]] = []
    for item in search_intervention_literature(db, non_stable_systems):
        if item.chunk_id in seen:
            continue
        seen.add(item.chunk_id)
        ref = (max(refs) if refs else 0) + 1
        refs[ref] = citation_snapshot(item.model_dump())
        ref_system[ref] = item.system
        added.append({"ref": ref, **_evidence_materials(refs, [ref])[0]})
    return added


def _is_demo_or_chain(
    task_is_demo: bool,
    refs: dict[int, dict],
    citations_used: set[int],
    referenced_codes: set[str],
    demo_rule_codes: set[str],
) -> bool:
    """is_demo OR 链：Provider 演示 ∨ 任一段引用的知识片段演示 ∨ 引用规则码命中演示子集。

    Knowledge-evidence-mode（默认取值第 3 项）：citations_used 取 State / Risk / 干预 /
    解释四段 citation_ids 并集——知识模式下前三段同样引用知识片段，只看解释段会漏判；
    rule 模式下前三段 citation_ids 恒空，集合与原先逐字相同。
    """
    return bool(
        task_is_demo
        or any(refs[r].get("is_demo") for r in citations_used)
        or bool(referenced_codes & demo_rule_codes)
    )


# ---------------------------------------------------------------- 主流程


def _capture_content() -> bool:
    return bool(get_settings().langfuse_capture_content)


def _trace_input_snapshot(snapshot: dict[str, Any]) -> None:
    indicators = snapshot.get("indicators") or []
    text_blocks = snapshot.get("text_blocks") or []
    with obs.trace_span(
        "input.snapshot",
        {
            "indicator_count": len(indicators),
            "text_block_count": len(text_blocks),
        },
    ) as span:
        output: dict[str, Any] = {
            "indicator_count": len(indicators),
            "text_block_count": len(text_blocks),
            "basic_info": snapshot.get("basic_info") or {},
        }
        if _capture_content():
            output["indicators"] = indicators
            output["text_blocks"] = text_blocks
        obs.record_span_output(span, output)


def _trace_evidence_load(evidence: EvidenceLoad) -> None:
    corpus = evidence.corpus
    rule_docs = evidence.rule_documents
    metadata = {
        "evidence_mode": evidence.mode,
        "knowledge_only": evidence.knowledge_only,
        "rule_set_version": corpus.rule_set_version,
        "state_rule_count": len(corpus.state_blocks),
        "risk_rule_count": len(corpus.risk_blocks),
        "intervention_rule_count": len(corpus.intervention_blocks),
        "rule_state_doc_blocks": len(rule_docs.get("rule_state") or []),
        "rule_risk_doc_blocks": len(rule_docs.get("rule_risk") or []),
        "rule_intervention_doc_blocks": len(rule_docs.get("rule_intervention") or []),
    }
    with obs.trace_span("evidence.load", metadata) as span:
        obs.record_span_output(span, metadata)


def _trace_refs(
    refs: dict[int, dict[str, Any]],
    ref_system: dict[int, str | None],
) -> None:
    capture = _capture_content()
    rows = []
    for ref, snap in sorted(refs.items()):
        row = {
            "ref": ref,
            "chunk_id": snap.get("chunk_id"),
            "document_id": snap.get("document_id"),
            "title": snap.get("title"),
            "version": snap.get("version"),
            "kind": snap.get("kind"),
            "system": ref_system.get(ref),
        }
        if capture:
            row["quote"] = str(snap.get("quote") or "")[:400]
        rows.append(row)
    with obs.trace_span("evidence.refs", {"ref_count": len(rows)}) as span:
        obs.record_span_output(span, {"ref_count": len(rows), "refs": rows})


def _trace_stage_visibility(
    stage: str,
    *,
    knowledge_only: bool,
    visible: EvidenceVisibility | None,
    materials: list[dict[str, Any]],
    corpus: RuleCorpus,
    knowledge_view: dict[str, list[dict[str, Any]]],
) -> None:
    if knowledge_only and visible is not None:
        output = {
            "stage": stage,
            "visible_ref_count": len(visible.refs),
            "visible_refs": sorted(visible.refs),
            "by_system": {
                key: sorted(values) for key, values in visible.by_system.items()
            },
            "material_count": len(materials),
        }
    else:
        output = {
            "stage": stage,
            "rule_state_count": len(corpus.state_blocks),
            "rule_risk_count": len(corpus.risk_blocks),
            "rule_intervention_count": len(corpus.intervention_blocks),
            "knowledge_view_count": sum(len(items) for items in knowledge_view.values()),
        }
    with obs.trace_span(f"evidence.stage.{stage}", {"stage": stage}) as span:
        obs.record_span_output(span, output)


def _trace_official_score(
    state_out: StateOutput,
    decision_out: DecisionOutput,
    score: ScoreResult,
) -> None:
    with obs.trace_span(
        "scoring.compute",
        {"formula_version": score.formula_version},
    ) as span:
        obs.record_span_output(
            span,
            {
                "score": score.score,
                "grade": score.grade,
                "formula_version": score.formula_version,
                "state_deduction": score.state_deduction,
                "risk_deduction": score.risk_deduction,
                "inputs": {
                    "systems": [
                        {
                            "system": item.system,
                            "state": item.state,
                            "unassessed_reason": item.unassessed_reason,
                        }
                        for item in state_out.systems
                    ],
                    "risks": [
                        {
                            "risk_code": item.risk_code,
                            "status": item.status,
                            "level": item.level,
                        }
                        for item in decision_out.risks
                    ],
                },
            },
            metadata={"formula_version": score.formula_version},
        )


def run_full_analysis(db: Session, task: AiAnalysisTask) -> None:
    """执行三段分析并在全部校验通过后统一落库；失败抛 OrchestratorError。"""
    if task.analysis_type != ANALYSIS_FULL:
        raise OrchestratorError(f"任务 {task.id} 非 full_analysis 类型")
    case = db.get(AnalysisCase, task.case_id)
    if case is None:
        raise OrchestratorError(f"AI分析 {task.case_id} 不存在")

    runtime = resolve_runtime_ai_settings(db)
    # 经模块属性调用时解析（monkeypatch 换 runner 时可被测试替换；顶层
    # from-import 会在惰性导入期固化绑定，见 test_failed_task_retry_succeeds）
    runner = runner_mod.get_full_analysis_runner()

    token_total = 0
    outputs: dict[str, dict[str, Any]] = {}
    stage_models = {
        STAGE_STATE: StateOutput,
        STAGE_DECISION: DecisionOutput,
        STAGE_KNOWLEDGE: KnowledgeOutput,
    }
    intervention_ref_nums: set[int] = set()
    intervention_materials: list[dict[str, Any]] = []
    with obs.trace_full_analysis(
        task_id=task.id,
        case_id=task.case_id,
        triggered_by=task.triggered_by,
        evidence_mode=runtime.evidence_mode,
        model_version=runner.model_version,
        prompt_versions={},
        rule_set_version="",
        is_demo=bool(task.is_demo or runner.is_demo),
        knowledge_top_k=runtime.knowledge_top_k,
        knowledge_min_score=runtime.knowledge_min_score,
    ) as root_span:
        snapshot = _build_input_snapshot(db, case)
        task.input_snapshot = snapshot
        _trace_input_snapshot(snapshot)
        evidence = _load_evidence(db)
        _trace_evidence_load(evidence)
        corpus = evidence.corpus
        risk_whitelist = load_risk_whitelist(db)
        system_codes = _system_indicator_codes(corpus)
        category_codes = _category_indicator_codes(corpus)
        from app.services.prompt_service import load_active_full_analysis_prompts

        stage_prompts, prompt_versions = load_active_full_analysis_prompts(db)
        obs.record_span_output(
            root_span,
            {},
            metadata={
                "prompt_versions": prompt_versions,
                "rule_set_version": corpus.rule_set_version,
                "evidence_mode": evidence.mode,
            },
        )
        # 知识模式：三段各见其可见依据（见 _stage_visibility）；rule 模式 visible=None、材料为空
        category_systems = load_category_systems(db) if evidence.knowledge_only else {}
        retrieval = _build_retrieval(
            db, snapshot, system_codes, knowledge_only=evidence.knowledge_only
        )
        if evidence.knowledge_only:
            # 统一编号空间：规则型（状态→风险→干预）→ 各系统文献（干预文献批 4 接线追加）
            refs, _snaps_by_system, ref_system, _ref_kind = build_knowledge_refs(
                evidence.rule_documents, retrieval
            )
        else:
            refs, _snaps_by_system, ref_system = build_ref_snapshots(retrieval)
        _trace_refs(refs, ref_system)
        supported_pairs = sorted(
            (system, dimension)
            for system, items in retrieval.items()
            if items
            for dimension in DIMENSIONS
        )
        task.prompt_versions = prompt_versions
        task.rule_set_version = corpus.rule_set_version
        # 任务执行时点的依据模式快照（Knowledge-evidence-mode 卡 A；存量回填 rule_corpus）
        task.evidence_mode = evidence.mode
        runtime = resolve_runtime_ai_settings(db)
        task.knowledge_top_k = runtime.knowledge_top_k
        task.knowledge_min_score = runtime.knowledge_min_score
        db.commit()
        knowledge_view: dict[str, list[dict[str, Any]]] = {
            system: [
                {
                    "ref": ref,
                    "title": snap["title"],
                    "section": snap["section"],
                    "content": str(snap["quote"])[:400],
                    "is_demo": snap["is_demo"],
                }
                for ref, snap in refs.items()
                if ref_system.get(ref) == system
            ]
            for system in SYSTEMS
        }
        refs_by_system: dict[str, list[int]] = {
            system: [ref for ref in refs if ref_system.get(ref) == system]
            for system in SYSTEMS
        }
        for stage in (STAGE_STATE, STAGE_DECISION, STAGE_KNOWLEDGE):
            task.stage = stage
            db.commit()
            if evidence.knowledge_only:
                if stage == STAGE_DECISION and STAGE_STATE in outputs:
                    # 干预文献：State 段之后检索（拍板 B），去重后追加编号；State 段不可见
                    non_stable = [
                        s["system"] for s in outputs[STAGE_STATE]["systems"]
                        if s.get("state") in ("subhealth", "risk", "imbalance")
                    ]
                    intervention_materials = _append_intervention_refs(
                        db, refs, ref_system, non_stable
                    )
                    intervention_ref_nums = {m["ref"] for m in intervention_materials}
                visible = _stage_visibility(
                    stage, refs, ref_system, intervention_ref_nums, category_systems
                )
                materials = _evidence_materials(refs, visible.refs)
            else:
                visible, materials = None, []
            _trace_stage_visibility(
                stage,
                knowledge_only=evidence.knowledge_only,
                visible=visible,
                materials=materials,
                corpus=corpus,
                knowledge_view=knowledge_view if stage == STAGE_KNOWLEDGE else {},
            )
            context = StageContext(
                stage=stage,
                prompts=stage_prompts[stage],
                case_digest={
                    "indicators": snapshot["indicators"],
                    "text_blocks": snapshot["text_blocks"],
                    "basic_info": snapshot["basic_info"],
                },
                rule_payload={
                    "state_blocks": corpus.state_blocks,
                    "risk_blocks": corpus.risk_blocks,
                    "intervention_blocks": corpus.intervention_blocks,
                    "risk_whitelist": risk_whitelist,
                },
                risk_whitelist=risk_whitelist,
                knowledge_view=knowledge_view if stage == STAGE_KNOWLEDGE else {},
                supported_pairs=(
                    [[s, d] for s, d in supported_pairs]
                    if stage == STAGE_KNOWLEDGE
                    else []
                ),
                prior_stages=outputs,
                system_indicator_codes=system_codes,
                category_indicator_codes=category_codes,
                refs_by_system=refs_by_system,
                evidence_mode=evidence.mode,
                evidence_materials=materials,
                visible=visible,
                intervention_refs=intervention_materials if stage != STAGE_STATE else [],
                category_systems=category_systems,
            )
            parsed = _run_stage_with_wall(
                db, task, runner, stage, stage_models[stage], context,
                corpus, risk_whitelist, refs, supported_pairs,
            )
            outputs[stage] = parsed.model_dump()
            token_total += int(
                (task.token_usage or {})
                .get("stages", {})
                .get(stage, {})
                .get("total_tokens", 0)
                or 0
            )
            budget = get_settings().ai_task_token_budget
            if budget and token_total > budget:
                obs.record_guardrail_event(
                    "token_budget_exceeded",
                    {
                        "stage": stage,
                        "token_total": token_total,
                        "budget": budget,
                    },
                )
                raise OrchestratorError(
                    f"单任务 token 用量 {token_total} 超过预算 {budget}"
                    "（护栏拦截，如实失败）"
                )

        state_out = StateOutput.model_validate(outputs[STAGE_STATE])
        decision_out = DecisionOutput.model_validate(outputs[STAGE_DECISION])
        knowledge_out = KnowledgeOutput.model_validate(outputs[STAGE_KNOWLEDGE])
        score = compute_score(state_out, decision_out)
        _trace_official_score(state_out, decision_out, score)
        _persist(
            db, task, case, corpus, refs, supported_pairs,
            state_out, decision_out, knowledge_out, score,
        )
        obs.record_task_outcome(
            status="succeeded",
            score=score.score,
            score_grade=score.grade,
            token_total=token_total,
            span=root_span,
        )


def _run_stage_with_wall(
    db: Session,
    task: AiAnalysisTask,
    runner,
    stage: str,
    model_cls,
    context: StageContext,
    corpus: RuleCorpus,
    risk_whitelist: list[str],
    refs: dict[int, dict],
    supported_pairs: list[tuple[str, str]],
):
    """单段：runner → 解析 → 契约墙（含禁词）→ 违规带纠正重试一次 → 仍败抛错。

    每轮尝试的轨迹均如实落 ai_agent_steps（含失败尝试）；State 段无自由文本，
    禁词面覆盖 Decision/Knowledge 的全部自由文本。
    """
    last_issues: list[str] = []
    for _attempt in (1, 2):
        feedback = "；".join(last_issues) if last_issues else None
        with obs.trace_stage(stage, _attempt) as stage_span:
            try:
                result: StageResult = runner.run_stage(stage, context, feedback)
            except RunnerGuardError as exc:
                obs.record_guardrail_event(
                    "turn_limit_exceeded",
                    {
                        "stage": stage,
                        "attempt": _attempt,
                        "error": str(exc)[:500],
                    },
                )
                raise
            obs.record_stage_usage(stage_span, result.usage)
            _persist_steps(db, task, result.steps)
            task.token_usage = _merge_usage(task.token_usage, stage, result.usage)
            issues: list[str] = []
            try:
                parsed = model_cls.model_validate(result.output)
                if stage == STAGE_STATE:
                    # 知识模式加传本段可见集（三条墙）；rule 模式 context.visible=None 逐字不变
                    validate_state(parsed, corpus.rule_codes, visible=context.visible)
                elif stage == STAGE_DECISION:
                    validate_decision(
                        parsed, risk_whitelist, corpus.rule_codes, visible=context.visible
                    )
                    check_forbidden_texts(
                        *[r.explanation for r in parsed.risks],
                        *[
                            text
                            for c in parsed.interventions
                            for item in c.items
                            for text in (item.content, item.reason)
                        ],
                    )
                else:
                    # 禁词红线先于回落：模型自判证据不足的格子若正文含禁词，不因丢弃而放过
                    check_forbidden_texts(*[e.content for e in parsed.explanations])
                    blocking, fallback_pairs = split_knowledge_wall(
                        parsed, set(supported_pairs), set(refs)
                    )
                    if blocking:
                        raise ContractError(blocking)
                    if fallback_pairs:
                        # 回落（Knowledge-wall-fallback，用户 2026-12-06 审核）：
                        # 模型自己判证据不足 / 整格缺失的格子交给服务端固定文案（_persist 补齐），
                        # 首投即过、不消耗第二次 LLM 调用；留痕一行便于追溯
                        sorted_pairs = sorted([s, d] for s, d in fallback_pairs)
                        _log_stage_note(
                            db, task, stage, result.steps,
                            KNOWLEDGE_FALLBACK_ACTION,
                            {
                                "attempt": _attempt,
                                "fallback_pairs": sorted_pairs,
                            },
                        )
                        obs.record_knowledge_fallback(_attempt, sorted_pairs)
                        parsed.explanations = [
                            e for e in parsed.explanations
                            if (e.system, e.dimension) not in fallback_pairs
                        ]
            except (ValidationError, ContractError) as exc:
                issues = (
                    exc.issues
                    if isinstance(exc, ContractError)
                    else [f"输出结构不符合契约：{exc.errors()[:5]}"]
                )
            if not issues:
                return parsed
            _log_wall_rejection(db, task, stage, _attempt, result.steps, issues)
            obs.record_wall_rejection(stage, _attempt, issues)
            last_issues = issues
    raise OrchestratorError(
        f"阶段 {stage} 输出未通过校验（已重试一次）：{'；'.join(last_issues)}"
    )


WALL_REJECTED_ACTION = "wall_rejected"
KNOWLEDGE_FALLBACK_ACTION = "knowledge_fallback"


def _log_stage_note(
    db: Session,
    task: AiAnalysisTask,
    stage: str,
    steps: list[runner_mod.AgentStepRecord],
    action: str,
    payload: dict[str, Any],
) -> None:
    """在某一投的步骤之后落一行编排层留痕（turn = 该投最大步骤 turn + 1），observation 存 JSON。"""
    last_turn = max((step.turn for step in steps), default=0)
    db.add(
        AiAgentStep(
            task_id=task.id,
            stage=stage,
            turn=last_turn + 1,
            action=action,
            observation=json.dumps(payload, ensure_ascii=False),
        )
    )
    db.commit()


def _log_wall_rejection(
    db: Session,
    task: AiAnalysisTask,
    stage: str,
    attempt: int,
    steps: list[runner_mod.AgentStepRecord],
    issues: list[str],
) -> None:
    """校验墙驳回日志（三段通用，只记日志不改行为）：紧随被驳回那一投的最后一步落一行
    action='wall_rejected'，observation 存完整问题清单 JSON——轨迹 action 截断 2000 字、
    墙此前不记日志，驳回原因只能翻库推测（2026-12-05 线上专业解读段失败的实际教训）。
    """
    _log_stage_note(
        db, task, stage, steps, WALL_REJECTED_ACTION,
        {"attempt": attempt, "issues": issues},
    )


def _merge_usage(
    current: dict | None, stage: str, usage: dict[str, int]
) -> dict[str, Any]:
    stored = dict(current or {})
    stages = dict(stored.get("stages") or {})
    stages[stage] = usage
    stored["stages"] = stages
    stored["total_tokens"] = sum(
        int(u.get("total_tokens", 0) or 0) for u in stages.values()
    )
    return stored


def _persist_steps(db: Session, task: AiAnalysisTask, steps) -> None:
    for step in steps:
        db.add(
            AiAgentStep(
                task_id=task.id,
                stage=step.stage,
                turn=step.turn,
                thought=step.thought,
                action=step.action,
                observation=step.observation,
            )
        )
    db.commit()


# ---------------------------------------------------------------- 落库


def _persist(
    db: Session,
    task: AiAnalysisTask,
    case: AnalysisCase,
    corpus: RuleCorpus,
    refs: dict[int, dict],
    supported_pairs: list[tuple[str, str]],
    state_out: StateOutput,
    decision_out: DecisionOutput,
    knowledge_out: KnowledgeOutput,
    score: ScoreResult,
) -> None:
    """全部校验通过后统一落库：四张结果表 + 版本/解释/引用 + 任务收尾。

    AI 行复用既有结果表（source='ai' + ai_task_id），仅刷新 algorithm 侧、
    doctor_final_* 分存不覆盖；规则执行留痕不适用（execution_id=None）。
    """
    referenced_codes = {
        ref for item in state_out.systems for ref in item.rule_refs
    } | {ref for r in decision_out.risks for ref in r.rule_refs}
    # 四段 citation_ids 并集（State / Risk / 干预类别级 / 解释）：is_demo 链与
    # knowledge_version 追溯共用（rule 模式前三段恒空，与原先逐字相同）
    citations_used = (
        {ref for item in state_out.systems for ref in item.citation_ids}
        | {ref for r in decision_out.risks for ref in r.citation_ids}
        | {ref for c in decision_out.interventions for ref in c.citation_ids}
        | {ref for e in knowledge_out.explanations for ref in e.citation_ids}
    )
    is_demo = _is_demo_or_chain(
        task.is_demo, refs, citations_used, referenced_codes, corpus.demo_rule_codes
    )
    task.is_demo = is_demo
    # 四段引用的文档版本均入 knowledge_version（含规则型文档版本）
    doc_versions: set[str] = {str(refs[r]["version"]) for r in citations_used if r in refs}

    # ---- State 八系统
    existing_state = {
        row.system: row
        for row in db.scalars(
            select(SystemStateResult).where(SystemStateResult.case_id == case.id)
        ).all()
    }
    for item in state_out.systems:
        row = existing_state.get(item.system)
        if row is None:
            row = SystemStateResult(
                case_id=case.id, system=item.system, hit_rule_codes=[]
            )
            db.add(row)
        row.algorithm_state = item.state
        row.unassessed_reason = item.unassessed_reason
        row.hit_rule_codes = list(item.rule_refs)
        row.execution_id = None
        row.source = SOURCE_AI
        row.ai_task_id = task.id
        row.is_demo = is_demo
        # 引用快照随 AI 行刷新（Knowledge-evidence-mode：知识模式写 state_citations；
        # rule 模式 citation_ids 恒空 → 仅清除防陈旧）
        db.flush()
        db.execute(
            delete(StateCitation).where(StateCitation.state_result_id == row.id)
        )
        for ref in item.citation_ids:
            if ref in refs:
                db.add(StateCitation(state_result_id=row.id, **refs[ref]))

    # ---- Risk 白名单逐类（引用为规则引擎期产物，AI 路径不产出，清除防陈旧）
    def_rows = {
        d.code: d
        for d in db.scalars(
            select(RiskDefinition).where(
                RiskDefinition.code.in_(
                    [r.risk_code for r in decision_out.risks]
                )
            )
        ).all()
    }
    existing_risk = {
        row.definition_id: row
        for row in db.scalars(
            select(RiskResult).where(RiskResult.case_id == case.id)
        ).all()
    }
    for item in decision_out.risks:
        def_row = def_rows.get(item.risk_code)
        if def_row is None:  # 墙已保证 ⊆ 白名单；防御性兜底不落野类别
            continue
        row = existing_risk.get(def_row.id)
        if row is None:
            row = RiskResult(
                case_id=case.id, definition_id=def_row.id, hit_rule_codes=[]
            )
            db.add(row)
        row.status = item.status
        row.level = item.level
        row.reject_reason = None
        row.explanation = item.explanation
        row.hit_rule_codes = list(item.rule_refs)
        row.execution_id = None
        row.source = SOURCE_AI
        row.ai_task_id = task.id
        row.is_demo = is_demo
        db.flush()
        db.execute(
            delete(RiskCitation).where(RiskCitation.risk_result_id == row.id)
        )
        # 知识模式：assessed 类别的本次引用（含 kind）落 risk_citations；rule 模式恒空
        for ref in item.citation_ids:
            if ref in refs:
                db.add(RiskCitation(risk_result_id=row.id, **refs[ref]))

    # ---- Intervention 五类（条目映射为引擎快照形状，GET/报告零改动）
    existing_iv = {
        row.category: row
        for row in db.scalars(
            select(InterventionResult).where(InterventionResult.case_id == case.id)
        ).all()
    }
    for cat in decision_out.interventions:
        row = existing_iv.get(cat.category)
        if row is None:
            row = InterventionResult(
                case_id=case.id, category=cat.category, items=[]
            )
            db.add(row)
        row.status = cat.status
        row.empty_reason = cat.empty_reason
        row.items = [
            {
                "definition_code": f"AI-{cat.category}",
                "name": item.title,
                "category": cat.category,
                "description": item.content,
                "priority_label": item.priority,
                "require_review": False,
                "rule_code": "",
                "rule_name": "AI 分析结论（非规则命中）",
                "rule_version": "",
                "matched_condition": {},
                "matched_condition_text": "AI full_analysis 结论",
                "contraindication": None,
                "contraindication_text": None,
                "reason": item.reason,
            }
            for item in cat.items
        ]
        row.execution_id = None
        row.source = SOURCE_AI
        row.ai_task_id = task.id
        row.is_demo = is_demo
        # 类别级引用快照（Knowledge-evidence-mode：recommended 类别 ≥1；无引用存 NULL）
        row.citations = [refs[ref] for ref in cat.citation_ids if ref in refs] or None
    # 规则引擎期产物：复查建议为旧链路快照，AI 路径不产出，整案例清除防陈旧
    db.execute(
        delete(ReviewRecommendation).where(ReviewRecommendation.case_id == case.id)
    )

    # ---- Knowledge 24 条（LLM 支持项 + 服务端固定 insufficient 补齐）
    version = AiAnalysisVersion(
        task_id=task.id,
        layer=LAYER_GENERATED,
        customer_draft=_customer_draft(state_out, decision_out, score, is_demo),
        doctor_status=DOCTOR_STATUS_PENDING,
        is_demo=is_demo,
    )
    db.add(version)
    db.flush()

    llm_items = {
        (e.system, e.dimension): e for e in knowledge_out.explanations
    }
    for system in SYSTEMS:
        for dimension in DIMENSIONS:
            item = llm_items.get((system, dimension))
            if item is not None:
                content = item.content
                evidence_status = item.evidence_status
                citations = [refs[r] for r in item.citation_ids if r in refs]
            else:
                content = runner_mod.INSUFFICIENT_COPY.format(
                    system_name=SYSTEM_LABELS.get(system, system)
                )
                evidence_status = "insufficient"
                citations = []
            row = AiExplanation(
                version_id=version.id,
                system=system,
                dimension=dimension,
                content=content,
                evidence_status=evidence_status,
                is_demo=is_demo,
            )
            db.add(row)
            db.flush()
            for snap in citations:
                doc_versions.add(str(snap["version"]))
                db.add(KnowledgeCitation(explanation_id=row.id, **snap))

    # ---- 任务收尾
    task.raw_state = state_out.model_dump()
    task.raw_decision = decision_out.model_dump()
    task.raw_knowledge = knowledge_out.model_dump()
    task.score = score.score
    task.score_formula_version = score.formula_version
    task.knowledge_version = (
        ",".join(sorted(doc_versions)) if doc_versions else "none"
    )
    task.stage = STAGE_DONE
    task.status = STATUS_SUCCEEDED
    task.finished_at = datetime.now(UTC)
    task.error = None
    db.commit()


def _customer_draft(
    state_out: StateOutput,
    decision_out: DecisionOutput,
    score: ScoreResult,
    is_demo: bool,
) -> str:
    """话术草稿：确定性模板组装（评分/关注系统/医生审核提示）。"""
    attention = [
        SYSTEM_LABELS.get(i.system, i.system)
        for i in state_out.systems
        if i.state in ("risk", "imbalance")
    ]
    assessed = [
        r.risk_code
        for r in decision_out.risks
        if r.status == STATUS_ASSESSED and r.level in ("high", "moderate")
    ]
    demo_note = (
        "（演示：本分析由 AI 演示链路产生，不构成医学依据。）" if is_demo else ""
    )
    return (
        "【AI 生成话术草稿 · 仅供医生审核，未经发布门禁不得提供给客户】\n"
        f"您好，本次健康数据分析已完成：健康评分 {score.score} 分"
        f"（{score.grade}，演示公式 v1）。"
        + (f"建议重点关注：{'、'.join(attention)}相关系统。" if attention else "")
        + (
            f"风险类别中 {'、'.join(assessed)} 建议由医生当面解读。"
            if assessed
            else ""
        )
        + "本内容须经医生审核并经正式发布流程后方可使用。"
        + demo_note
    )
