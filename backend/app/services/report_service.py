"""G10：审核后客户报告（八章节快照组装 / 发布门禁 / 版本不可覆盖 / H5 链接）。

组装为纯读消费 G1~G9 已落库结果：不调用 State/Risk/干预引擎、不触发 LLM、
不检索知识库（零重算零外发）。医生结论优先并列（未覆盖条目展示算法结论，
display_source 如实标注）；发布快照固化——其后源数据变化不影响已发布版本。
已发布版本无内容更新路径，修改=重新生成新 version_no（PRD 13.3）。
"""
import hashlib
from datetime import UTC, datetime, timedelta
from uuid import uuid4

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai import service as ai_service
from app.core.security import (
    REPORT_TOKEN_TTL_SECONDS,
    create_report_token,
    decode_report_token,
)
from app.models.ai_analysis_task import (
    STATUS_SUCCEEDED as AI_TASK_SUCCEEDED,
    AiAnalysisTask,
)
from app.models.ai_analysis_version import (
    LAYER_PUBLISHED,
    AiAnalysisVersion,
)
from app.models.ai_explanation import AiExplanation
from app.models.analysis_case import AnalysisCase
from app.models.knowledge_citation import KnowledgeCitation
from app.models.report_file import ReportFile
from app.models.report_version import (
    STATUS_DRAFT,
    STATUS_PUBLISHED,
    ReportVersion,
)
from app.models.user import User
from app.reporting import templates
from app.reporting.pdf import render_pdf
from app.rules.engine import SYSTEMS, SYSTEM_LABELS
from app.services import indicator_mark_service
from app.services import intervention_service, risk_service, state_service
from app.storage import get_storage

# 模板与免责声明：演示文案（is_demo），D09《标准报告内容结构与字段清单》
# 交付后仅替换模板与文案并走 P06 审查，组装结构不动。
DISCLAIMER_DEMO = (
    "本报告为系统演示版本：其中医学规则、知识库与 AI 解读均为演示数据，"
    "不构成医学诊断、治疗建议或医疗依据；如有健康问题请及时就医并遵循"
    "执业医生意见。（免责声明为演示文案，D09 交付后按正式口径替换）"
)
TEMPLATE_NOTE = (
    "报告结构为 PRD V1.1 §13.2 章节基线（演示模板，is_demo）；"
    "D09《标准报告内容结构与字段清单》交付后按正式模板替换"
)
# 模板与免责声明是否演示版（D09 开关）：报告级 is_demo = 任一段 is_demo ∨ 本值。
# D09 交付后改 False 并替换模板与免责声明文案（走 P06 审查），组装结构不动。
TEMPLATE_IS_DEMO = True

REPORT_TOKEN_HASH_LEN = 64


# ---------------------------------------------------------------- 组装（纯读）


def _citation(c) -> dict:
    """引用快照公共素材字段（AI / 风险 / 状态 / 干预四段同形，含依据类型 kind）。"""
    return {
        "title": c.title,
        "source_type": c.source_type,
        "version": c.version,
        "quote": c.quote,
        "evidence_level": c.evidence_level,
        "kind": c.kind,
        "is_demo": c.is_demo,
    }


def _state_section(db: Session, case: AnalysisCase) -> dict:
    """八大系统结论 + AI 行引用快照（state_citations，复用 state_service 分组）。"""
    state = state_service.get_case_state(db, case)
    systems = []
    for row in state.systems:  # SYSTEMS 序，恒八系统（含未评估）
        display = row.doctor_final_state or row.algorithm_state
        source = (
            "doctor"
            if row.doctor_final_state
            else ("algorithm" if row.algorithm_state else None)
        )
        systems.append(
            {
                "system": row.system,
                "system_name": SYSTEM_LABELS.get(row.system, row.system),
                "algorithm_state": row.algorithm_state,
                # 无结果行的系统沿既有「not_calculated」呈现（服务层对缺行给 None）
                "unassessed_reason": row.unassessed_reason
                or ("not_calculated" if row.algorithm_state is None else None),
                "doctor_final_state": row.doctor_final_state,
                "hit_rule_codes": row.hit_rule_codes or [],
                "display_state": display,
                "display_source": source,
                "citations": [_citation(c) for c in row.citations],
            }
        )
    return {
        "calculated": state.calculated,
        "is_demo": state.is_demo,  # 随结果行真实传播（规则 execution / AI 行）
        "systems": systems,
    }


def _indicator_section(db: Session, case: AnalysisCase) -> dict:
    ind = indicator_mark_service.get_case_indicators(db, case)
    rows = [
        {
            "name": r.standard_name or r.raw_name,
            "raw_name": r.raw_name,
            "value": r.raw_value,
            "unit": r.raw_unit,
            "normalized_value": r.normalized_value,
            "normalized_unit": r.normalized_unit,
            "reference_range": r.reference_range,
            "derived_mark": r.derived_mark,
            "doctor_mark": r.doctor_mark,
            "display_mark": r.doctor_mark or r.derived_mark,
            "doctor_note": r.doctor_note,
        }
        for r in ind.rows
    ]
    return {
        "summary": ind.summary,
        "borderline_rule": {
            "ratio": ind.borderline_rule.ratio,
            "is_demo": ind.borderline_rule.is_demo,
            "note": ind.borderline_rule.note,
        },
        "rows": rows,
    }


def _ai_section(db: Session, case: AnalysisCase) -> dict:
    analysis = ai_service.get_case_analysis(db, case)
    current = analysis.current_version
    return {
        "analyzed": analysis.analyzed,
        "model_version": (
            analysis.latest_task.model_version if analysis.latest_task else None
        ),
        "version_id": current.id if current else None,
        "doctor_status": current.doctor_status if current else None,
        "customer_draft": current.customer_draft if current else None,
        # 当前版本行的演示标注（任务 is_demo 四段并集传播）；无版本按演示（未产出）
        "is_demo": current.is_demo if current else True,
        "explanations": (
            [
                {
                    "system": e.system,
                    "system_name": e.system_name,
                    "dimension": e.dimension,
                    "content": e.content,
                    "evidence_status": e.evidence_status,
                    "citations": [_citation(c) for c in e.citations],
                }
                for e in current.explanations
            ]
            if current
            else []
        ),
    }


def _risk_section(db: Session, case: AnalysisCase) -> dict:
    risk = risk_service.get_case_risk(db, case)
    return {
        "calculated": risk.calculated,
        "is_demo": risk.is_demo,
        "results": [
            {
                "code": r.definition_code,
                "name": r.definition_name,
                "system": r.system,
                "system_name": r.system_name,
                "status": r.status,
                "level": r.level,
                "reject_reason": r.reject_reason,
                "explanation": r.explanation,
                "hit_rule_codes": r.hit_rule_codes,
                "doctor_final_status": r.doctor_final_status,
                "doctor_final_level": r.doctor_final_level,
                "display_status": r.doctor_final_status or r.status,
                "display_level": r.doctor_final_level or r.level,
                "citations": [_citation(c) for c in r.citations],
            }
            for r in risk.results
        ],
    }


def _intervention_section(db: Session, case: AnalysisCase) -> dict:
    iv = intervention_service.get_case_interventions(db, case)
    if not iv.calculated:
        # 未计算：显式空态（恒定五类归零呈现，不编造空类别条目）
        return {
            "calculated": False,
            "is_demo": iv.is_demo,
            "categories": [],
            "review_recommendations": [],
        }
    return {
        "calculated": iv.calculated,
        "is_demo": iv.is_demo,
        "categories": [
            {
                "category": c.category,
                "category_name": c.category_name,
                "status": c.status,
                "empty_reason": c.empty_reason,
                "empty_reason_text": c.empty_reason_text,
                "items": [
                    {
                        "definition_code": i.definition_code,
                        "name": i.name,
                        "priority_label": i.priority_label,
                        "description": i.description,
                        "reason": i.reason,
                        "require_review": i.require_review,
                    }
                    for i in c.items
                ],
                "doctor_final_status": c.doctor_final_status,
                "display_status": c.doctor_final_status or c.status,
                # 类别级引用快照（AI 行 intervention_results.citations，含 kind）
                "citations": [_citation(x) for x in c.citations],
            }
            for c in iv.categories
        ],
        "review_recommendations": [
            {
                "code": r.code,
                "name": r.name,
                "priority_label": r.priority_label,
                "period_demo": r.period_demo,
                "related_ref": r.related_ref,
                "rule_version": r.rule_version,
            }
            for r in iv.review_recommendations
        ],
    }


def _citations_section(
    state_section: dict, ai_section: dict, risk_section: dict, iv_section: dict
) -> list[dict]:
    """引用汇总（conclusion-level；快照自包含）：四来源按章节序——
    状态（系统结论）→ AI 解释 → 风险结论 → 干预类别；每条带依据类型 kind。"""
    citations: list[dict] = []
    for row in state_section["systems"]:
        for cite in row["citations"]:
            citations.append({**cite, "from": "state", "system": row["system_name"]})
    for exp in ai_section["explanations"]:
        for cite in exp["citations"]:
            citations.append(
                {
                    **cite,
                    "from": "ai",
                    "system": exp["system_name"],
                    "dimension": exp["dimension"],
                }
            )
    for result in risk_section["results"]:
        for cite in result["citations"]:
            citations.append(
                {**cite, "from": "risk", "system": result["system_name"]}
            )
    for cat in iv_section["categories"]:
        for cite in cat["citations"]:
            citations.append(
                {**cite, "from": "intervention", "category": cat["category_name"]}
            )
    return citations


def assemble_sections(db: Session, case: AnalysisCase) -> dict:
    """八章节全量快照（PRD 13.2 基线）。纯读：不重算、不触发 LLM/检索。"""
    customer = case.customer
    files = db.scalars(
        select(ReportFile)
        .where(ReportFile.analysis_case_id == case.id)
        .order_by(ReportFile.id)
    ).all()

    state_section = _state_section(db, case)
    ai_section = _ai_section(db, case)
    risk_section = _risk_section(db, case)
    iv_section = _intervention_section(db, case)

    return {
        "customer": {
            "name": customer.name,
            "gender": customer.gender,
            "birth_date": customer.birth_date.isoformat() if customer.birth_date else None,
            "case_name": case.name,
            "case_date": case.case_date.isoformat(),
            "data_sources": [
                {
                    "file_name": f.original_filename,
                    "uploaded_at": f.created_at.isoformat() if f.created_at else None,
                }
                for f in files
            ],
        },
        "state_summary": state_section,
        "indicators": _indicator_section(db, case),
        "ai_explanations": ai_section,
        "risk": risk_section,
        "interventions": iv_section,
        "citations": _citations_section(state_section, ai_section, risk_section, iv_section),
        "review": {
            "doctor_review_note": None,
            "generated_at": None,
            "published_at": None,
            "version_no": None,
            "disclaimer": DISCLAIMER_DEMO,
            # 报告级演示标注 = 任一结论段演示 ∨ 模板演示（D09 前恒 true，如实表达）
            "is_demo": TEMPLATE_IS_DEMO
            or any(
                s["is_demo"] for s in (state_section, ai_section, risk_section, iv_section)
            ),
        },
    }


# ---------------------------------------------------------------- 发布门禁


def _latest_ai_context(db: Session, case_id: int):
    """最新 AI 任务与其当前版本层（发布复制 published 快照层用）。"""
    task = db.scalar(
        select(AiAnalysisTask)
        .where(AiAnalysisTask.case_id == case_id)
        .order_by(AiAnalysisTask.id.desc())
        .limit(1)
    )
    if task is None:
        return None, None
    version = db.scalar(
        select(AiAnalysisVersion)
        .where(AiAnalysisVersion.task_id == task.id)
        .order_by(AiAnalysisVersion.id.desc())
        .limit(1)
    )
    return task, version


def check_gate(db: Session, case: AnalysisCase) -> list[dict]:
    """发布门禁两项（AI-triple-engine 新判据）：
    指标校验完成（存在 calculable 任务）+ full_analysis 成功。

    原四项（分步计算 + AI 解读已处置）随三引擎上线退役；报告级审核发布
    流程（审核意见必填、发布人留痕）原样保留——「报告发布必经医生审核」
    硬红线不动。
    """
    from app.services.state_service import _calculable_tasks

    indicators_ok = bool(_calculable_tasks(db, case.id))
    latest_full = db.scalar(
        select(AiAnalysisTask)
        .where(
            AiAnalysisTask.case_id == case.id,
            AiAnalysisTask.analysis_type == "full_analysis",
        )
        .order_by(AiAnalysisTask.id.desc())
        .limit(1)
    )
    full_ok = (
        latest_full is not None and latest_full.status == AI_TASK_SUCCEEDED
    )
    return [
        {
            "key": "indicators_confirmed",
            "passed": indicators_ok,
            "message": (
                "指标校验已完成"
                if indicators_ok
                else "请先上传报告并完成指标校验确认，或在 OCR 校验列表勾选参与分析的报告"
            ),
            "target": "/ocr-review",
        },
        {
            "key": "full_analysis_succeeded",
            "passed": full_ok,
            "message": "AI 分析已完成" if full_ok else "请先完成一次 AI 分析",
            "target": "/ai-analysis",
        },
    ]


# ---------------------------------------------------------------- 生成与发布


def _latest_row(db: Session, case_id: int) -> ReportVersion | None:
    return db.scalar(
        select(ReportVersion)
        .where(ReportVersion.case_id == case_id)
        .order_by(ReportVersion.version_no.desc())
        .limit(1)
    )


def _stamp_review(content: dict, **fields) -> dict:
    """回填 review 章节。重建 review 子字典而非原位修改：JSON 列变更检测
    按相等比较，浅拷贝嵌套修改会被判定未变化而跳过 UPDATE（已实测踩坑）。"""
    return {**content, "review": {**content["review"], **fields}}


def generate_report(db: Session, user: User, case: AnalysisCase) -> ReportVersion:
    """生成报告草稿：draft 同版本号覆盖重建；最新版本已发布则递增版本号。"""
    gate = {g["key"]: g["passed"] for g in check_gate(db, case)}
    if not gate["indicators_confirmed"]:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "code": "conflict",
                "message": "请先上传报告并完成指标校验确认（或在 OCR 校验列表勾选参与分析的报告），再生成报告",
            },
        )
    if not gate["full_analysis_succeeded"]:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "code": "conflict",
                "message": "请先完成一次 AI 分析，再生成报告",
            },
        )
    now = datetime.now(UTC)
    latest = _latest_row(db, case.id)
    content = assemble_sections(db, case)
    is_demo = content["review"]["is_demo"]  # 段级并集 ∨ 模板演示（随内容刷新）
    if latest is not None and latest.status == STATUS_DRAFT:
        latest.content = _stamp_review(
            content, version_no=latest.version_no, generated_at=now.isoformat()
        )
        latest.generated_by = user.id
        latest.generated_at = now
        latest.is_demo = is_demo
        db.commit()
        db.refresh(latest)
        return latest
    version_no = latest.version_no + 1 if latest else 1
    row = ReportVersion(
        case_id=case.id,
        version_no=version_no,
        status=STATUS_DRAFT,
        content=_stamp_review(
            content, version_no=version_no, generated_at=now.isoformat()
        ),
        generated_by=user.id,
        generated_at=now,
        is_demo=is_demo,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return row


def _copy_ai_published_layer(
    db: Session, user: User, case_id: int, version_no: int
) -> AiAnalysisVersion | None:
    """报告发布时复制 AI 当前层为 published 快照层（三级版本追溯）。

    沿 G6 doctor_edited 复制先例：解释与引用逐字复制；既有层零改动。
    """
    task, current = _latest_ai_context(db, case_id)
    if current is None:
        return None
    new_version = AiAnalysisVersion(
        task_id=task.id,
        layer=LAYER_PUBLISHED,
        parent_version_id=current.id,
        customer_draft=current.customer_draft,
        doctor_status=current.doctor_status,
        edited_by=user.id,
        edited_at=datetime.now(UTC),
        edit_reason=f"报告 v{version_no} 发布快照（G10）",
        is_demo=current.is_demo,
    )
    db.add(new_version)
    db.flush()
    rows = db.scalars(
        select(AiExplanation)
        .where(AiExplanation.version_id == current.id)
        .order_by(AiExplanation.id)
    ).all()
    cites = ai_service._citations_by_explanation(db, [r.id for r in rows])
    for row in rows:
        new_exp = AiExplanation(
            version_id=new_version.id,
            system=row.system,
            dimension=row.dimension,
            content=row.content,
            evidence_status=row.evidence_status,
            is_demo=row.is_demo,
        )
        db.add(new_exp)
        db.flush()
        for cite in cites.get(row.id, []):
            db.add(
                KnowledgeCitation(
                    explanation_id=new_exp.id,
                    source_id=cite.source_id,
                    document_id=cite.document_id,
                    chunk_id=cite.chunk_id,
                    title=cite.title,
                    source_type=cite.source_type,
                    version=cite.version,
                    page=cite.page,
                    section=cite.section,
                    quote=cite.quote,
                    evidence_level=cite.evidence_level,
                    is_demo=cite.is_demo,
                )
            )
    return new_version


def publish_report(
    db: Session, user: User, case: AnalysisCase, note: str
) -> ReportVersion:
    """发布：门禁校验 → 不可变发布行 → AI published 层 → PDF 落存储 → H5 token。"""
    latest = _latest_row(db, case.id)
    if latest is None or latest.status != STATUS_DRAFT:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "code": "conflict",
                "message": "请先生成报告草稿，再发布（已发布版本不可修改，修改请生成新版本）",
            },
        )
    gate = check_gate(db, case)
    failed = [g for g in gate if not g["passed"]]
    if failed:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "code": "conflict",
                "message": "发布门禁未通过：请先补齐缺失环节",
                "details": gate,
            },
        )

    now = datetime.now(UTC)
    latest.status = STATUS_PUBLISHED
    latest.doctor_review_note = note
    latest.published_by = user.id
    latest.published_at = now
    latest.content = _stamp_review(
        dict(latest.content),
        doctor_review_note=note,
        published_at=now.isoformat(),
    )

    # AI 三级版本：published 快照层（解释逐字复制；重发布各自新层）
    _copy_ai_published_layer(db, user, case.id, latest.version_no)

    # PDF 渲染（HTML 模板与 H5 同构）→ 对象存储；DB 只存 key（禁 Base64）
    html = templates.build_report_html(latest.content, case_name=case.name)
    pdf_bytes = render_pdf(html)
    key = f"report-pdf/case-{case.id}-v{latest.version_no}-{uuid4().hex[:8]}.pdf"
    get_storage().save(key, pdf_bytes)
    latest.pdf_storage_key = key

    # 客户 H5 签名链接（7 天可重复访问；轮换失效见 regenerate_h5_link）
    token, ttl = create_report_token(latest.id)
    latest.h5_token_hash = hashlib.sha256(token.encode()).hexdigest()
    latest.h5_token_expires_at = now + timedelta(seconds=ttl)

    db.commit()
    db.refresh(latest)
    latest._h5_token = token  # 响应回传（非持久字段）
    latest._pdf_size = len(pdf_bytes)  # 审计 meta 用（非持久字段）
    return latest


def regenerate_h5_link(db: Session, user: User, case: AnalysisCase) -> ReportVersion:
    """重新生成最新已发布版本的 H5 链接（旧 token 立即失效）。"""
    row = db.scalar(
        select(ReportVersion)
        .where(
            ReportVersion.case_id == case.id,
            ReportVersion.status == STATUS_PUBLISHED,
        )
        .order_by(ReportVersion.version_no.desc())
        .limit(1)
    )
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "code": "conflict",
                "message": "尚无已发布报告版本，请先生成并发布报告",
            },
        )
    token, ttl = create_report_token(row.id)
    row.h5_token_hash = hashlib.sha256(token.encode()).hexdigest()
    row.h5_token_expires_at = datetime.now(UTC) + timedelta(seconds=ttl)
    db.commit()
    db.refresh(row)
    row._h5_token = token  # 响应用（非持久字段）
    return row


# ---------------------------------------------------------------- 查询与公开解析


def latest_out(row: ReportVersion | None, token: str | None = None) -> dict | None:
    if row is None:
        return None
    return {
        "id": row.id,
        "version_no": row.version_no,
        "status": row.status,
        "content": row.content,
        "doctor_review_note": row.doctor_review_note,
        "generated_at": row.generated_at,
        "published_at": row.published_at,
        "h5": (
            {
                "token": token,
                "url_path": f"/h5/report/{token}" if token else None,
                "expires_at": row.h5_token_expires_at,
            }
            if row.status == STATUS_PUBLISHED and row.h5_token_expires_at is not None
            else None
        ),
        "pdf_available": row.pdf_storage_key is not None,
    }


def get_case_report(
    db: Session, case: AnalysisCase, version_no: int | None = None
) -> dict:
    versions = list(
        db.scalars(
            select(ReportVersion)
            .where(ReportVersion.case_id == case.id)
            .order_by(ReportVersion.version_no.desc())
        ).all()
    )
    shown = versions[0] if versions else None
    if version_no is not None:
        shown = next((v for v in versions if v.version_no == version_no), None)
        if shown is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail={
                    "code": "not_found",
                    "message": f"报告版本 v{version_no} 不存在",
                },
            )
    gate = check_gate(db, case)
    return {
        "case_id": case.id,
        "case_name": case.name,
        "generated": bool(versions),
        "versions": versions,
        "latest": latest_out(shown),
        "gate": gate,
        "publishable": all(g["passed"] for g in gate),
        "template": {"is_demo": TEMPLATE_IS_DEMO, "note": TEMPLATE_NOTE},
    }


def resolve_public_report(db: Session, token: str) -> ReportVersion | None:
    """公开 token 解析：签名有效 + 版本已发布 + 哈希匹配（轮换后旧 token 失效）。"""
    version_id = decode_report_token(token)
    if version_id is None:
        return None
    row = db.get(ReportVersion, version_id)
    if row is None or row.status != STATUS_PUBLISHED:
        return None
    if row.h5_token_hash != hashlib.sha256(token.encode()).hexdigest():
        return None
    return row
