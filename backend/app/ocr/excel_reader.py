"""Excel 直读通道（openpyxl）：表头推断定位指标列，不走图像识别。

结构化文件无识别不确定性：行置信度取 1.0；四字段列映射复用
pipeline.table_matrix_to_items（表头关键词/位置回退/PHI 与分组行过滤同源）。
"""
from io import BytesIO
from typing import Any

from app.ocr import pipeline


def _cell_str(value: Any) -> str:
    """单元格值转字符串：整数化浮点去尾零；日期/公式等非文本置空不猜测。"""
    if value is None:
        return ""
    if isinstance(value, bool):
        return ""
    if isinstance(value, float):
        return str(int(value)) if value.is_integer() else str(value)
    if isinstance(value, int):
        return str(value)
    if isinstance(value, str):
        return value.strip()
    return ""  # datetime/公式等：直读层不解释


def read_xlsx_items(file_bytes: bytes) -> list[dict]:
    """xlsx → 四字段条目（全部工作表；表头行由关键词/位置推断）。"""
    from openpyxl import load_workbook

    wb = load_workbook(BytesIO(file_bytes), data_only=True, read_only=True)
    items: list[dict] = []
    try:
        for ws in wb.worksheets:
            matrix = [
                [_cell_str(c) for c in row]
                for row in ws.iter_rows(values_only=True)
            ]
            matrix = [r for r in matrix if any(r)]  # 全空行剔除
            if not matrix:
                continue
            sheet_items = pipeline.table_matrix_to_items(
                matrix, row_confidences=[1.0] * len(matrix)
            )
            items.extend(sheet_items)
    finally:
        wb.close()
    return items
