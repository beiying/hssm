"""Mock 演示 OCR 引擎：合成低置信结果，is_demo 恒真（永久保留）。

实现 OcrProvider 契约（app/ocr/provider.py）：接收文件字节，忽略内容，
按固定 7 行样本输出——供测试与演示失败路径使用；
正式引擎为 app/ocr/rapidocr_provider.py（OCR_PROVIDER 配置切换）。
本层输出仅为原始报告数据的结构化文本，不产生任何医学判断。
"""
from typing import Any

from app.ocr.provider import OcrParseError  # noqa: F401  （向后兼容重导出）


class MockOcrEngine:
    name = "mock"

    def parse(self, file_bytes: bytes, mime: str, filename: str) -> dict[str, Any]:
        lowered = filename.lower()
        if "fail" in lowered or "bad" in lowered:
            raise OcrParseError("解析失败：文件格式待确认（演示失败路径）")
        return {
            "engine": self.name,
            "engine_version": "mock-1",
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
