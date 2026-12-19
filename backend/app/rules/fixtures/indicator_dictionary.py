"""标准指标字典演示夹具（G3）。

D02（正式标准指标字典/别名/单位换算/参考范围策略）未交付前，仅以本夹具
驱动标准化链路与测试；全部条目 is_demo=true，禁止进入正式报告链路。
条目为常见四类面板的合成示例，不构成医学依据。
"""
from typing import Any

FIXTURE_VERSION = "demo-1"
FIXTURE_SOURCE = "G3 演示夹具（待 D02 正式字典交付后替换）"

# 每条：code / standard_name / aliases / category / standard_unit /
# unit_conversion: [{"from_unit": 源单位, "factor": 乘数}]（换算后取 4 位小数）
ENTRIES: list[dict[str, Any]] = [
    # ---- 血常规 ----
    {"code": "WBC", "standard_name": "白细胞计数", "aliases": ["白细胞", "WBC"],
     "category": "血常规", "standard_unit": "10^9/L", "unit_conversion": None},
    {"code": "RBC", "standard_name": "红细胞计数", "aliases": ["红细胞", "RBC"],
     "category": "血常规", "standard_unit": "10^12/L", "unit_conversion": None},
    {"code": "HGB", "standard_name": "血红蛋白", "aliases": ["血红蛋白", "HGB", "Hb"],
     "category": "血常规", "standard_unit": "g/L",
     "unit_conversion": [{"from_unit": "g/dL", "factor": 10.0}]},
    {"code": "HCT", "standard_name": "红细胞压积", "aliases": ["红细胞压积", "血细胞比容", "HCT"],
     "category": "血常规", "standard_unit": "%", "unit_conversion": None},
    {"code": "MCH", "standard_name": "平均红细胞血红蛋白量", "aliases": ["平均红细胞血红蛋白含量", "MCH"],
     "category": "血常规", "standard_unit": "pg", "unit_conversion": None},
    {"code": "PLT", "standard_name": "血小板计数", "aliases": ["血小板", "PLT"],
     "category": "血常规", "standard_unit": "10^9/L", "unit_conversion": None},
    # ---- 肝功能 ----
    {"code": "ALT", "standard_name": "谷丙转氨酶", "aliases": ["丙氨酸氨基转移酶", "血清丙氨酸氨基转移酶", "ALT", "SGPT"],
     "category": "肝功能", "standard_unit": "U/L", "unit_conversion": None},
    {"code": "AST", "standard_name": "谷草转氨酶", "aliases": ["天门冬氨酸氨基转移酶", "天冬氨酸氨基转移酶", "血清天冬氨酸氨基转移酶", "AST", "SGOT"],
     "category": "肝功能", "standard_unit": "U/L", "unit_conversion": None},
    {"code": "GGT", "standard_name": "γ-谷氨酰转肽酶", "aliases": ["γ-谷氨酰转肽酶", "γ-谷氨酰基转移酶", "血清γ-谷氨酰基转移酶", "GGT", "γ-GT"],
     "category": "肝功能", "standard_unit": "U/L", "unit_conversion": None},
    {"code": "ALP", "standard_name": "碱性磷酸酶", "aliases": ["碱性磷酸酶", "ALP"],
     "category": "肝功能", "standard_unit": "U/L", "unit_conversion": None},
    {"code": "TBIL", "standard_name": "总胆红素", "aliases": ["总胆红素", "TBIL", "TBil"],
     "category": "肝功能", "standard_unit": "μmol/L",
     "unit_conversion": [{"from_unit": "mg/dL", "factor": 17.1}]},
    {"code": "ALB", "standard_name": "白蛋白", "aliases": ["血清白蛋白", "ALB"],
     "category": "肝功能", "standard_unit": "g/L",
     "unit_conversion": [{"from_unit": "g/dL", "factor": 10.0}]},
    # ---- 肾功能 ----
    {"code": "CREA", "standard_name": "肌酐", "aliases": ["血肌酐", "血清肌酐", "Cr", "CREA", "SCr"],
     "category": "肾功能", "standard_unit": "μmol/L",
     "unit_conversion": [{"from_unit": "mg/dL", "factor": 88.4}]},
    {"code": "BUN", "standard_name": "尿素氮", "aliases": ["尿素", "血清尿素", "BUN"],
     "category": "肾功能", "standard_unit": "mmol/L",
     "unit_conversion": [{"from_unit": "mg/dL", "factor": 0.357}]},
    {"code": "UA", "standard_name": "尿酸", "aliases": ["尿酸", "血清尿酸", "UA"],
     "category": "肾功能", "standard_unit": "μmol/L",
     "unit_conversion": [{"from_unit": "mg/dL", "factor": 59.48}]},
    {"code": "EGFR", "standard_name": "估算肾小球滤过率", "aliases": ["eGFR", "肾小球滤过率"],
     "category": "肾功能", "standard_unit": "mL/min/1.73m²", "unit_conversion": None},
    # ---- 血脂 ----
    {"code": "TC", "standard_name": "总胆固醇", "aliases": ["CHOL", "CHOL-T", "TC"],
     "category": "血脂", "standard_unit": "mmol/L",
     "unit_conversion": [{"from_unit": "mg/dL", "factor": 0.0259}]},
    {"code": "TG", "standard_name": "甘油三酯", "aliases": ["三酰甘油", "TG"],
     "category": "血脂", "standard_unit": "mmol/L",
     "unit_conversion": [{"from_unit": "mg/dL", "factor": 0.0113}]},
    {"code": "HDLC", "standard_name": "高密度脂蛋白胆固醇", "aliases": ["HDL-C", "HDL"],
     "category": "血脂", "standard_unit": "mmol/L",
     "unit_conversion": [{"from_unit": "mg/dL", "factor": 0.0259}]},
    {"code": "LDLC", "standard_name": "低密度脂蛋白胆固醇", "aliases": ["LDL-C", "LDL"],
     "category": "血脂", "standard_unit": "mmol/L",
     "unit_conversion": [{"from_unit": "mg/dL", "factor": 0.0259}]},
    # ---- 血糖代谢 ----
    {"code": "FPG", "standard_name": "空腹血糖", "aliases": ["血糖", "葡萄糖", "GLU", "FBG", "血葡萄糖"],
     "category": "血糖代谢", "standard_unit": "mmol/L",
     "unit_conversion": [{"from_unit": "mg/dL", "factor": 0.0555}]},
    {"code": "HBA1C", "standard_name": "糖化血红蛋白", "aliases": ["HbA1c", "HBA1C"],
     "category": "血糖代谢", "standard_unit": "%", "unit_conversion": None},
]
