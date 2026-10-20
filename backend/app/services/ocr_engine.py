"""OCR 引擎层。当前仅 Mock 演示实现——合成低置信结果，is_demo 恒真。

正式引擎（云 OCR API / PaddleOCR）待 D01（报告模板范围与验收口径）交付后接入；
本层输出仅为原始报告数据的结构化文本，不产生任何医学判断。
"""
from typing import Any


class OcrParseError(Exception):
    """解析失败（演示实现：文件名包含 'fail' 或 'bad' 时触发）。"""


class MockOcrEngine:
    name = "mock"

    def parse(self, filename: str, mime: str) -> dict[str, Any]:
        lowered = filename.lower()
        if "fail" in lowered or "bad" in lowered:
            raise OcrParseError("解析失败：文件格式待确认（演示失败路径）")
        return {
            "engine": self.name,
            "is_demo": True,
            "disclaimer": "演示数据：Mock 引擎合成，非真实 OCR 结果；正式引擎待 D01 交付后接入",
            "items": [
                {  # 低置信 → 人工校验
                    "raw_name": "总胆固醇",
                    "value": "5.20",
                    "unit": "mmol/L",
                    "reference_raw": "3.10 - 5.70",
                    "confidence": 0.52,
                },
                {  # 低置信 → 人工校验
                    "raw_name": "低密度脂蛋白胆固醇",
                    "value": "3.36",
                    "unit": "mmol/L",
                    "reference_raw": "2.07 - 3.37",
                    "confidence": 0.48,
                },
                {  # 低置信 → 人工校验
                    "raw_name": "空腹血糖",
                    "value": "5.4",
                    "unit": "mmol/L",
                    "reference_raw": "3.90 - 6.10",
                    "confidence": 0.55,
                },
                {  # 高置信正常 → 无需校验，直接标准化
                    "raw_name": "血红蛋白",
                    "value": "135",
                    "unit": "g/L",
                    "reference_raw": "115 - 150",
                    "confidence": 0.93,
                },
                {  # 超出报告原始参考范围（数据层比较）→ 人工校验
                    "raw_name": "尿酸",
                    "value": "480",
                    "unit": "μmol/L",
                    "reference_raw": "208 - 428",
                    "confidence": 0.88,
                },
                {  # 别名（血葡萄糖→空腹血糖）+ 字典内单位换算 mg/dL→mmol/L
                    "raw_name": "血葡萄糖",
                    "value": "99",
                    "unit": "mg/dL",
                    "reference_raw": "70 - 99",
                    "confidence": 0.91,
                },
                {  # 无法映射到字典 → 人工校验，标准化留空
                    "raw_name": "血清视黄醇结合蛋白",
                    "value": "42",
                    "unit": "mg/L",
                    "reference_raw": "25 - 70",
                    "confidence": 0.82,
                },
            ],
        }
