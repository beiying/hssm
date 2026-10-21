"""Intervention 演示夹具（G8）。

D07（干预规则 / 复查规则 / 物理修复与精准抗衰白名单）未交付前，
仅以本夹具驱动 Intervention 引擎与测试链路（前置决定 2026-10-21）：
三类演示条目（临床 2 / 生活方式 4 / 营养 2）+ 两类零条目（物理修复 /
精准抗衰无批准白名单 → 恒定空态）+ 1 条禁忌演示规则（肝=risk 时过滤
护肝类营养条目，证明过滤链路）+ 复查规则 2 条（周期数字纯示意）。
全部 is_demo=true，条件与阈值纯编造，不构成医学依据，禁止进入正式报告链路。
"""
from typing import Any

RULE_SET_VERSION = "demo-intervention-1"
FIXTURE_SOURCE = "G8 演示夹具（待 D07 正式干预规则与白名单交付后替换）"

# 干预条目：code 唯一 / category 五类枚举 / description 自带演示标注。
# 物理修复与精准抗衰零条目：无批准白名单不推荐（PRD 11.1，空态为唯一合法输出）。
DEFINITIONS: list[dict[str, Any]] = [
    # ---- 临床干预（2）----
    {"code": "CLIN-CARDIO", "category": "clinical", "name": "心血管专科随访评估",
     "description": "演示条目：就医/专科建议，V1 不做转诊单流程（非医学依据）",
     "version": RULE_SET_VERSION},
    {"code": "CLIN-METAB", "category": "clinical", "name": "代谢专科门诊评估",
     "description": "演示条目：就医/专科建议，V1 不做转诊单流程（非医学依据）",
     "version": RULE_SET_VERSION},
    # ---- 生活方式（4）----
    {"code": "LS-DIET", "category": "lifestyle", "name": "饮食结构调整",
     "description": "演示条目：低油低糖等饮食方向示例（非个体化处方）",
     "version": RULE_SET_VERSION},
    {"code": "LS-EXERCISE", "category": "lifestyle", "name": "规律运动安排",
     "description": "演示条目：每周中等强度运动方向示例（非个体化处方）",
     "version": RULE_SET_VERSION},
    {"code": "LS-SLEEP", "category": "lifestyle", "name": "睡眠节律管理",
     "description": "演示条目：规律作息方向示例（非个体化处方）",
     "version": RULE_SET_VERSION},
    {"code": "LS-STRESS", "category": "lifestyle", "name": "压力管理指导",
     "description": "演示条目：正念/放松方向示例（非个体化处方）",
     "version": RULE_SET_VERSION},
    # ---- 营养补充（2）----
    {"code": "NUT-OMEGA", "category": "nutrition", "name": "示例营养素 A（鱼油类）",
     "description": "演示条目：与血脂类指标相关的口服营养示例；剂量与周期规则待 D07，不展示剂量",
     "version": RULE_SET_VERSION},
    {"code": "NUT-LIVER", "category": "nutrition", "name": "示例营养素 B（护肝类）",
     "description": "演示条目：含禁忌演示规则（肝系统为风险时禁用）",
     "version": RULE_SET_VERSION},
]

# 规则：code / definition（条目 code）/ name / condition（结构化结论条件）/
# contraindication（同构，命中即过滤）/ priority_label 业务命名 /
# require_review / conflicts（条目互斥，演示夹具不填）
ENTRIES: list[dict[str, Any]] = [
    {"code": "CLIN-CARDIO-R1", "definition": "CLIN-CARDIO", "name": "血脂异常升高时建议心血管专科随访（演示）",
     "condition": {"source": "risk", "code": "DLP",
                   "match_status": "assessed", "match_level": "elevated"},
     "priority_label": "priority", "require_review": True, "version": RULE_SET_VERSION},
    {"code": "CLIN-METAB-R1", "definition": "CLIN-METAB", "name": "尿酸升高时建议代谢专科门诊评估（演示）",
     "condition": {"source": "risk", "code": "HUA",
                   "match_status": "assessed", "match_level": "elevated"},
     "priority_label": "recommended", "require_review": True, "version": RULE_SET_VERSION},
    {"code": "LS-DIET-R1", "definition": "LS-DIET", "name": "代谢系统亚健康时建议饮食结构调整（演示）",
     "condition": {"source": "state", "system": "metabolic", "match_state": "subhealth"},
     "priority_label": "recommended", "require_review": False, "version": RULE_SET_VERSION},
    {"code": "LS-EXERCISE-R1", "definition": "LS-EXERCISE", "name": "血管系统亚健康时建议规律运动（演示）",
     "condition": {"source": "state", "system": "vascular", "match_state": "subhealth"},
     "priority_label": "recommended", "require_review": False, "version": RULE_SET_VERSION},
    {"code": "LS-SLEEP-R1", "definition": "LS-SLEEP", "name": "代谢系统亚健康时建议睡眠节律管理（演示）",
     "condition": {"source": "state", "system": "metabolic", "match_state": "subhealth"},
     "priority_label": "optional", "require_review": False, "version": RULE_SET_VERSION},
    {"code": "LS-STRESS-R1", "definition": "LS-STRESS", "name": "血管系统亚健康时建议压力管理（演示）",
     "condition": {"source": "state", "system": "vascular", "match_state": "subhealth"},
     "priority_label": "optional", "require_review": False, "version": RULE_SET_VERSION},
    {"code": "NUT-OMEGA-R1", "definition": "NUT-OMEGA", "name": "血脂异常升高时匹配示例营养素 A（演示）",
     "condition": {"source": "risk", "code": "DLP",
                   "match_status": "assessed", "match_level": "elevated"},
     "priority_label": "recommended", "require_review": True, "version": RULE_SET_VERSION},
    # 禁忌演示（测试项 10）：条目匹配尿酸升高，但肝系统为风险时禁用并留痕
    {"code": "NUT-LIVER-R1", "definition": "NUT-LIVER", "name": "尿酸升高时匹配示例营养素 B（演示）",
     "condition": {"source": "risk", "code": "HUA",
                   "match_status": "assessed", "match_level": "elevated"},
     "contraindication": {"source": "state", "system": "liver",
                          "match_state": "risk"},
     "priority_label": "optional", "require_review": False, "version": RULE_SET_VERSION},
]

# 复查建议规则（PRD 11.3）：周期数字纯演示示意，复查规则库待 D07 交付
REVIEW_ENTRIES: list[dict[str, Any]] = [
    {"code": "RVW-DLP-LIPID", "name": "血脂四项复查", "priority_label": "priority",
     "period_demo": "示意 3–6 个月，非正式标准（复查规则库待 D07 交付）",
     "condition": {"source": "risk", "code": "DLP",
                   "match_status": "assessed", "match_level": "elevated"},
     "related_ref": "risk:DLP", "version": RULE_SET_VERSION},
    {"code": "RVW-HUA-URIC", "name": "尿酸复查", "priority_label": "recommended",
     "period_demo": "示意 3 个月，非正式标准（复查规则库待 D07 交付）",
     "condition": {"source": "risk", "code": "HUA",
                   "match_status": "assessed", "match_level": "elevated"},
     "related_ref": "risk:HUA", "version": RULE_SET_VERSION},
]
