"""State 演示规则夹具（G4）。

D04（四级状态阈值/聚合算法/指标→系统映射）未交付前，仅以本夹具驱动
State 引擎与测试链路；全部规则 is_demo=true，阈值数字与系统归属均为
演示驱动数据，不构成医学依据，禁止进入正式报告链路。
"""
from typing import Any

RULE_SET_VERSION = "demo-state-1"
FIXTURE_SOURCE = "G4 演示夹具（待 D04 正式状态规则交付后替换）"

# 每条：code / system / name / indicator（字典 code）/ operator / threshold /
# action（状态级别）/ priority（越小越高）/ exclusive_group（同组仅最高优先级命中存活）
# 神经/肠道/骨骼肌肉故意无规则：端到端演示「未评估」合法空态。
ENTRIES: list[dict[str, Any]] = [
    # ---- 肝脏 ----
    {"code": "LIVER-ALT-ELEV", "system": "liver", "name": "谷丙转氨酶升高",
     "indicator": "ALT", "operator": ">=", "threshold": 45, "action": "subhealth",
     "priority": 30, "exclusive_group": "liver_alt"},
    {"code": "LIVER-ALT-HIGH", "system": "liver", "name": "谷丙转氨酶显著升高",
     "indicator": "ALT", "operator": ">=", "threshold": 90, "action": "risk",
     "priority": 20, "exclusive_group": "liver_alt"},
    {"code": "LIVER-AST-ELEV", "system": "liver", "name": "谷草转氨酶升高",
     "indicator": "AST", "operator": ">=", "threshold": 40, "action": "subhealth",
     "priority": 30, "exclusive_group": None},
    {"code": "LIVER-GGT-ELEV", "system": "liver", "name": "γ-谷氨酰转肽酶升高",
     "indicator": "GGT", "operator": ">=", "threshold": 60, "action": "subhealth",
     "priority": 30, "exclusive_group": None},
    {"code": "LIVER-TBIL-ELEV", "system": "liver", "name": "总胆红素升高",
     "indicator": "TBIL", "operator": ">=", "threshold": 21, "action": "subhealth",
     "priority": 30, "exclusive_group": None},
    {"code": "LIVER-ALB-LOW", "system": "liver", "name": "白蛋白偏低",
     "indicator": "ALB", "operator": "<=", "threshold": 35, "action": "risk",
     "priority": 25, "exclusive_group": None},
    # ---- 血管 ----
    {"code": "VASC-TC-ELEV", "system": "vascular", "name": "总胆固醇升高",
     "indicator": "TC", "operator": ">=", "threshold": 5.18, "action": "subhealth",
     "priority": 30, "exclusive_group": None},
    {"code": "VASC-LDL-ELEV", "system": "vascular", "name": "低密度脂蛋白胆固醇升高",
     "indicator": "LDLC", "operator": ">=", "threshold": 3.37, "action": "subhealth",
     "priority": 30, "exclusive_group": "vasc_ldlc"},
    {"code": "VASC-LDL-HIGH", "system": "vascular", "name": "低密度脂蛋白胆固醇显著升高",
     "indicator": "LDLC", "operator": ">=", "threshold": 4.9, "action": "risk",
     "priority": 20, "exclusive_group": "vasc_ldlc"},
    {"code": "VASC-HDL-LOW", "system": "vascular", "name": "高密度脂蛋白胆固醇偏低",
     "indicator": "HDLC", "operator": "<", "threshold": 1.0, "action": "subhealth",
     "priority": 30, "exclusive_group": None},
    {"code": "VASC-TG-ELEV", "system": "vascular", "name": "甘油三酯升高",
     "indicator": "TG", "operator": ">=", "threshold": 1.7, "action": "subhealth",
     "priority": 30, "exclusive_group": None},
    # ---- 代谢 ----
    {"code": "MET-FPG-ELEV", "system": "metabolic", "name": "空腹血糖升高",
     "indicator": "FPG", "operator": ">=", "threshold": 6.1, "action": "subhealth",
     "priority": 30, "exclusive_group": "met_fpg"},
    {"code": "MET-FPG-HIGH", "system": "metabolic", "name": "空腹血糖显著升高",
     "indicator": "FPG", "operator": ">=", "threshold": 7.0, "action": "risk",
     "priority": 20, "exclusive_group": "met_fpg"},
    {"code": "MET-HBA1C-ELEV", "system": "metabolic", "name": "糖化血红蛋白升高",
     "indicator": "HBA1C", "operator": ">=", "threshold": 6.0, "action": "subhealth",
     "priority": 30, "exclusive_group": "met_hba1c"},
    {"code": "MET-HBA1C-HIGH", "system": "metabolic", "name": "糖化血红蛋白显著升高",
     "indicator": "HBA1C", "operator": ">=", "threshold": 6.5, "action": "risk",
     "priority": 20, "exclusive_group": "met_hba1c"},
    {"code": "MET-UA-ELEV", "system": "metabolic", "name": "尿酸升高",
     "indicator": "UA", "operator": ">=", "threshold": 420, "action": "subhealth",
     "priority": 30, "exclusive_group": "met_ua"},
    {"code": "MET-UA-HIGH", "system": "metabolic", "name": "尿酸显著升高",
     "indicator": "UA", "operator": ">=", "threshold": 540, "action": "risk",
     "priority": 20, "exclusive_group": "met_ua"},
    # ---- 免疫 ----
    {"code": "IMM-WBC-LOW", "system": "immune", "name": "白细胞计数偏低",
     "indicator": "WBC", "operator": "<", "threshold": 3.5, "action": "subhealth",
     "priority": 30, "exclusive_group": None},
    {"code": "IMM-WBC-HIGH", "system": "immune", "name": "白细胞计数偏高",
     "indicator": "WBC", "operator": ">", "threshold": 10.0, "action": "subhealth",
     "priority": 30, "exclusive_group": None},
    # ---- 内分泌 ----
    {"code": "ENDO-HBA1C-BORDER", "system": "endocrine", "name": "糖化血红蛋白临界偏高",
     "indicator": "HBA1C", "operator": ">=", "threshold": 5.7, "action": "subhealth",
     "priority": 40, "exclusive_group": None},
]
