"""干预理由与空态文案模板（G8）：确定性组装，零 LLM、零外发、同输入同输出。

沿 G7 risk_templates 先例：内容全部来自规则引擎已产生的结构化事实
（条目名 / 优先级 / 命中条件 / 规则码与版本），套固定句式。
文案不含剂量数字、概率、确诊、疗效承诺或确定性断言（测试锁定禁词）；
空态三原因（无依据 / 禁忌全滤 / 冲突滤空）与白名单未交付使用固定文案。
"""
from typing import Any

from app.rules.intervention_engine import (
    CATEGORY_LABELS,
    EMPTY_CONFLICT_FILTERED_ALL,
    EMPTY_CONTRAINDICATED_ALL,
    EMPTY_NO_MATCH,
    EMPTY_WHITELIST_NOT_DELIVERED,
    PRIORITY_DISPLAY,
)

_ITEM_TEMPLATE = (
    "「{name}」因适用条件命中（{condition}，演示规则 {rule_code}）而匹配，"
    "优先级：{priority}。{category_note}"
    "该建议由演示规则驱动、非医学依据；是否采纳与具体安排须医生结合个体情况确认。"
    "（演示：剂量与周期规则待 D07 交付，不展示剂量。）"
)

# 类别专属边界说明（PRD 11.1 输出边界）
_CATEGORY_NOTES = {
    "clinical": "V1 临床干预仅输出就医/专科建议，不做转诊单流程。",
    "lifestyle": "属一般性生活方式方向示例，非个体化处方。",
    "nutrition": "口服营养类演示条目，高风险方案与静脉路径不在演示范围。",
}

_EMPTY_COPY = {
    EMPTY_NO_MATCH: (
        "「{label}」类暂无匹配的干预条目：现有结构化结论不足以支持推荐，"
        "无合适干预为合法输出，不强行推荐，须医生判断。"
    ),
    EMPTY_CONTRAINDICATED_ALL: (
        "「{label}」类命中条目均因禁忌条件被过滤：存在禁忌时不推荐，"
        "被滤条目与禁忌条件已在追溯链留痕，须医生结合临床判断。"
    ),
    EMPTY_CONFLICT_FILTERED_ALL: (
        "「{label}」类命中条目均因条目冲突（互斥）被过滤，无剩余可推荐条目，"
        "须医生判断。"
    ),
    EMPTY_WHITELIST_NOT_DELIVERED: (
        "「{label}」类批准项目白名单未交付（D07）：无批准白名单不主动生成推荐，"
        "空态为唯一合法结果，不编造方案与疗效。"
    ),
}


def render_item_reason(item: dict[str, Any]) -> str:
    """条目快照 → 一段确定性理由（事实来自引擎输出，剂量数字不入文案）。"""
    category = str(item.get("category", ""))
    return _ITEM_TEMPLATE.format(
        name=item.get("name", ""),
        condition=item.get("matched_condition_text", ""),
        rule_code=item.get("rule_code", ""),
        priority=PRIORITY_DISPLAY.get(
            str(item.get("priority_label", "")),
            str(item.get("priority_label", "")),
        ),
        category_note=_CATEGORY_NOTES.get(category, ""),
    )


def render_empty_reason(category: str, empty_reason: str) -> str:
    """空态原因 → 固定文案（三原因 + 白名单未交付，值域外抛错不编造）。"""
    if empty_reason not in _EMPTY_COPY:
        raise ValueError(f"未知空态原因：{empty_reason}")
    label = CATEGORY_LABELS.get(category, category)
    return _EMPTY_COPY[empty_reason].format(label=label)
