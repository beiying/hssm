"""Risk 演示规则与白名单夹具（G7）。

D06（风险白名单 / 分级阈值 / 趋势规则）未交付前，仅以本夹具驱动
Risk 引擎与测试链路；白名单恒定 3 类（2026-10-21 前置决定）：
血脂异常（血管 · TC/LDLC）、尿酸升高（代谢 · UA）、糖代谢（代谢 · FPG/HBA1C）。
全部规则 is_demo=true，阈值数字纯编造，不构成医学依据，禁止进入正式报告链路。
"""
from typing import Any

RULE_SET_VERSION = "demo-risk-1"
FIXTURE_SOURCE = "G7 演示夹具（待 D06 正式风险规则与白名单交付后替换）"

# 白名单类别：code 唯一；description 自带演示标注；trend 字段 D06 后落地
DEFINITIONS: list[dict[str, Any]] = [
    {
        "code": "DLP",
        "name": "血脂异常",
        "system": "vascular",
        "description": "演示类别：总胆固醇 / 低密度脂蛋白胆固醇水平（非医学依据）",
        "version": RULE_SET_VERSION,
    },
    {
        "code": "HUA",
        "name": "尿酸升高",
        "system": "metabolic",
        "description": "演示类别：血尿酸水平（非医学依据）",
        "version": RULE_SET_VERSION,
    },
    {
        "code": "GLU",
        "name": "糖代谢",
        "system": "metabolic",
        "description": "演示类别：空腹血糖 / 糖化血红蛋白水平（非医学依据）",
        "version": RULE_SET_VERSION,
    },
]

# 每条：code / definition（白名单 code）/ name / indicator（字典 code）/
# operator / threshold / action / priority（越小越高）/ exclusive_group
# 指标组内 ELEV(最高优先)–NORM(最低) 成对；GLU 两组含临界拒答演示路径。
ENTRIES: list[dict[str, Any]] = [
    # ---- 血脂异常（TC / LDLC）----
    {"code": "DLP-TC-ELEV", "definition": "DLP", "name": "总胆固醇达演示升高标准",
     "indicator": "TC", "operator": ">=", "threshold": 5.18,
     "action": "elevated", "priority": 10, "exclusive_group": "dlp_tc"},
    {"code": "DLP-TC-NORM", "definition": "DLP", "name": "总胆固醇未达演示升高标准",
     "indicator": "TC", "operator": "<", "threshold": 5.18,
     "action": "no_elevation", "priority": 30, "exclusive_group": "dlp_tc"},
    {"code": "DLP-LDL-ELEV", "definition": "DLP", "name": "低密度脂蛋白胆固醇达演示升高标准",
     "indicator": "LDLC", "operator": ">=", "threshold": 3.37,
     "action": "elevated", "priority": 10, "exclusive_group": "dlp_ldl"},
    {"code": "DLP-LDL-NORM", "definition": "DLP", "name": "低密度脂蛋白胆固醇未达演示升高标准",
     "indicator": "LDLC", "operator": "<", "threshold": 3.37,
     "action": "no_elevation", "priority": 30, "exclusive_group": "dlp_ldl"},
    # ---- 尿酸升高（UA）----
    {"code": "HUA-UA-ELEV", "definition": "HUA", "name": "血尿酸达演示升高标准",
     "indicator": "UA", "operator": ">=", "threshold": 420,
     "action": "elevated", "priority": 10, "exclusive_group": "hua_ua"},
    {"code": "HUA-UA-NORM", "definition": "HUA", "name": "血尿酸未达演示升高标准",
     "indicator": "UA", "operator": "<", "threshold": 420,
     "action": "no_elevation", "priority": 30, "exclusive_group": "hua_ua"},
    # ---- 糖代谢（FPG / HBA1C，含临界拒答演示路径）----
    {"code": "GLU-FPG-ELEV", "definition": "GLU", "name": "空腹血糖达演示升高标准",
     "indicator": "FPG", "operator": ">=", "threshold": 7.0,
     "action": "elevated", "priority": 10, "exclusive_group": "glu_fpg"},
    {"code": "GLU-FPG-FUR", "definition": "GLU", "name": "空腹血糖处于演示临界区间",
     "indicator": "FPG", "operator": ">=", "threshold": 6.1,
     "action": "need_further_examination", "priority": 20,
     "exclusive_group": "glu_fpg"},
    {"code": "GLU-FPG-NORM", "definition": "GLU", "name": "空腹血糖未达演示升高标准",
     "indicator": "FPG", "operator": "<", "threshold": 6.1,
     "action": "no_elevation", "priority": 30, "exclusive_group": "glu_fpg"},
    {"code": "GLU-HBA1C-ELEV", "definition": "GLU", "name": "糖化血红蛋白达演示升高标准",
     "indicator": "HBA1C", "operator": ">=", "threshold": 6.0,
     "action": "elevated", "priority": 10, "exclusive_group": "glu_hba1c"},
    {"code": "GLU-HBA1C-REVIEW", "definition": "GLU", "name": "糖化血红蛋白处于演示临界区间",
     "indicator": "HBA1C", "operator": ">=", "threshold": 5.7,
     "action": "need_doctor_review", "priority": 20, "exclusive_group": "glu_hba1c"},
    {"code": "GLU-HBA1C-NORM", "definition": "GLU", "name": "糖化血红蛋白未达演示升高标准",
     "indicator": "HBA1C", "operator": "<", "threshold": 5.7,
     "action": "no_elevation", "priority": 30, "exclusive_group": "glu_hba1c"},
]
