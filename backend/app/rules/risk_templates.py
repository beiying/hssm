"""风险说明模板（G7）：确定性模板组装，零 LLM、零外发、同输入同输出。

沿 G6 LocalDemoLLM 先例：内容全部来自规则引擎已产生的结构化事实
（类别/等级/命中规则码/标准化指标值）+ 知识检索命中的演示资料标题，
套固定句式。文案不含演示阈值数字、概率、确诊、时间窗或确定性断言
（测试锁定禁词）；拒答四态使用固定文案，无等级输出。
"""
from app.rules.engine import SYSTEM_LABELS
from app.rules.risk_engine import (
    LEVEL_ELEVATED,
    LEVEL_HIGH,
    LEVEL_LOW,
    LEVEL_MODERATE,
    LEVEL_NO_ELEVATION,
    RiskDefinition,
    RiskEvaluation,
    STATUS_ASSESSED,
    STATUS_EVIDENCE_INSUFFICIENT,
    STATUS_NEED_DOCTOR_REVIEW,
    STATUS_NEED_FURTHER_EXAMINATION,
    STATUS_UNABLE_TO_DETERMINE,
)

# 四级等级标签（AI-triple-engine；elevated 输入别名防御性保留）
LEVEL_LABELS = {
    LEVEL_HIGH: "升高",
    LEVEL_MODERATE: "中度升高",
    LEVEL_LOW: "轻度升高",
    LEVEL_NO_ELEVATION: "未升高",
    LEVEL_ELEVATED: "升高",
}

# 四态拒答固定文案（每态一段，含演示与医生标注；无等级、无编造）
_REJECT_COPY = {
    STATUS_EVIDENCE_INSUFFICIENT: (
        "「{name}」类别缺少可用标准化指标，证据不足，暂无法判断："
        "请补充相应检查数据后重新评估。（演示固定文案：拒答态不输出风险等级，"
        "须医生结合临床判断。）"
    ),
    STATUS_UNABLE_TO_DETERMINE: (
        "「{name}」类别现有规则不足以支持判断，暂无法判断："
        "待正式风险规则交付后再评估。（演示固定文案：拒答态不输出风险等级，"
        "不编造结论，须医生结合临床判断。）"
    ),
    STATUS_NEED_FURTHER_EXAMINATION: (
        "「{name}」类别关键指标处于演示临界区间，需进一步检查或复查后再评估。"
        "（演示固定文案：拒答态不输出风险等级，须医生结合临床判断。）"
    ),
    STATUS_NEED_DOCTOR_REVIEW: (
        "「{name}」类别规则结果需要医生复核确认后方可使用。"
        "（演示固定文案：拒答态不输出风险等级。）"
    ),
}

_ASSESSED_TEMPLATE = (
    "「{name}」类别经规则引擎评估为「{level}」（命中演示规则：{codes}）。"
    "本次纳入标准化指标：{indicators}。"
    "机制链说明：{evidence}该类别与{system}系统相关指标水平的关联可结合上述资料"
    "作背景理解，具体机制与临床意义须由医生结合完整病史与检查判断。"
    "（演示：等级由演示规则计算，阈值非医学依据，不构成诊断或风险预测。）"
)

_EVIDENCE_WITH_HITS = "结合知识库检索命中的《{titles}》等演示资料，"
_EVIDENCE_NO_HITS = "知识库暂无匹配的演示资料，"


def _indicator_text(ev: RiskEvaluation) -> str:
    if not ev.inputs:
        return "无"
    return "、".join(
        f"{i.get('standard_name') or i.get('code')}"
        f"{float(i.get('value')):g} {i.get('unit') or ''}".strip()
        for i in ev.inputs
    )


def render_explanation(
    ev: RiskEvaluation, definition: RiskDefinition, citation_titles: list[str]
) -> str:
    """一次评估 → 一段确定性说明。等级/规则码/指标值是事实，阈值不入文案。"""
    if ev.status == STATUS_ASSESSED:
        titles = "》《".join(citation_titles[:2])
        evidence = (
            _EVIDENCE_WITH_HITS.format(titles=titles)
            if citation_titles
            else _EVIDENCE_NO_HITS
        )
        return _ASSESSED_TEMPLATE.format(
            name=definition.name,
            level=LEVEL_LABELS.get(ev.level or "", str(ev.level)),
            codes="、".join(ev.hit_rule_codes),
            indicators=_indicator_text(ev),
            evidence=evidence,
            system=SYSTEM_LABELS.get(definition.system, definition.system),
        )
    copy = _REJECT_COPY.get(ev.status)
    if copy is None:  # 引擎状态值域受限，防御性兜底同样不编造
        copy = _REJECT_COPY[STATUS_UNABLE_TO_DETERMINE]
    return copy.format(name=definition.name)
