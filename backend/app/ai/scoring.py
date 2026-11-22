"""健康评分（AI-triple-engine / D15 登记突破：PRD 排除项「健康 0~100 分数」
的有意最小突破，转正前置=业务方新版 PRD）。

评分 = 代码公式确定性推导，LLM 不打分：分数属结构化医学结论数值形态，
LLM 给分不可复算不可测试锁定。本模块为纯函数：
- 同结论必同分（确定性），参数服务端钉死，不采信 agent 传参；
- 公式版本化常量（演示公式 v1），随任务落 score_formula_version 留痕；
- 公式细节为演示口径（非医学依据），正式公式随新版 PRD/医学签认替换。

演示公式 v1：
    基础分 100
    系统状态扣分：imbalance −12 / risk −8 / subhealth −4 / stable 0 / 未评估 −2
    风险等级扣分：high −10 / moderate −6 / low −3 / no_elevation 与拒答态 0
    等级带：≥90 优秀 / 80~89 良好 / 70~79 一般 / <70 需关注
    下限钳制 0（干预建议不影响评分：干预是对结果的响应，不是状态本身）
"""
from dataclasses import dataclass

from app.ai.contracts import DecisionOutput, StateOutput

SCORE_FORMULA_VERSION = "demo-v1"

_STATE_DEDUCTION = {"imbalance": 12, "risk": 8, "subhealth": 4, "stable": 0}
_UNASSESSED_DEDUCTION = 2
_RISK_DEDUCTION = {"high": 10, "moderate": 6, "low": 3, "no_elevation": 0}


@dataclass(frozen=True)
class ScoreResult:
    score: int
    grade: str
    formula_version: str
    state_deduction: int
    risk_deduction: int


def _grade(score: int) -> str:
    if score >= 90:
        return "优秀"
    if score >= 80:
        return "良好"
    if score >= 70:
        return "一般"
    return "需关注"


def compute_score(state: StateOutput, decision: DecisionOutput) -> ScoreResult:
    """从已校验的三段结论确定性推导评分（纯函数，零 IO）。"""
    state_deduction = sum(
        _UNASSESSED_DEDUCTION
        if item.state is None
        else _STATE_DEDUCTION.get(item.state, 0)
        for item in state.systems
    )
    risk_deduction = sum(
        _RISK_DEDUCTION.get(r.level or "", 0) for r in decision.risks
    )
    score = max(0, 100 - state_deduction - risk_deduction)
    return ScoreResult(
        score=score,
        grade=_grade(score),
        formula_version=SCORE_FORMULA_VERSION,
        state_deduction=state_deduction,
        risk_deduction=risk_deduction,
    )
