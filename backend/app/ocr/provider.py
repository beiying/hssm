"""OCR 提供方抽象：可插拔 OcrProvider，业务代码（任务状态机/指标行）不感知引擎。

契约：parse(file_bytes, mime, filename) → 统一结果 dict：
  {engine, engine_version, is_demo, disclaimer, items:[{raw_name, value, unit,
   reference_raw, confidence}]}
"原始输出 → 统一 schema" 的适配全部在 Provider 内部——换引擎零改下游
（沿 G5 EmbeddingProvider / G6 LLMProvider 先例）。
引擎只产结构化文本，不产生任何医学判断。
"""
from typing import Any, Protocol


class OcrParseError(Exception):
    """解析失败（文件损坏/页数超限/超时等）：任务转 failed，可走既有重试链路。"""


class OcrProvider(Protocol):
    name: str

    def parse(self, file_bytes: bytes, mime: str, filename: str) -> dict[str, Any]: ...


def get_ocr_provider(name: str | None = None) -> OcrProvider:
    """工厂：OCR_PROVIDER=mock|rapidocr（rapidocr=本地真实识别，零外发）。"""
    from app.core.config import get_settings

    provider_name = name or get_settings().ocr_provider
    if provider_name == "mock":
        from app.services.ocr_engine import MockOcrEngine

        return MockOcrEngine()
    if provider_name == "rapidocr":
        from app.ocr.rapidocr_provider import RapidOcrProvider

        return RapidOcrProvider()
    raise ValueError(f"未知 OCR 引擎：{provider_name}")
