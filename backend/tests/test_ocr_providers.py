"""OCR 真实引擎 Provider 测试：三通道 + 统一流水线降级 + 超时 + PHI（真实模型推理）。

验收对应：Excel 直读（用例1）/ 文本层 PDF 短路（用例2）/ 图片全链路（用例3）/
降级路径（用例4）/ PHI 与页数防御（用例5/6）。全部合成文件。
"""
import pytest

from app.ocr import rapidocr_provider
from app.ocr.provider import OcrParseError, get_ocr_provider
from tests import ocr_fixtures


@pytest.fixture
def rapidocr_mode(monkeypatch):
    """临时切换 OCR_PROVIDER=rapidocr（单例 Settings 属性注入，用后还原）。"""
    from app.core.config import get_settings

    monkeypatch.setattr(get_settings(), "ocr_provider", "rapidocr")


class TestMockContract:
    def test_mock_new_contract_ignores_bytes(self):
        engine = get_ocr_provider("mock")
        result = engine.parse(b"%PDF-1.4 demo bytes", "application/pdf", "体检报告.pdf")
        assert result["engine"] == "mock"
        assert result["is_demo"] is True
        assert len(result["items"]) == 7

    def test_mock_demo_fail_path(self):
        engine = get_ocr_provider("mock")
        with pytest.raises(OcrParseError):
            engine.parse(b"x", "application/pdf", "坏文件_fail.pdf")

    def test_factory_unknown_provider(self):
        with pytest.raises(ValueError, match="未知 OCR 引擎"):
            get_ocr_provider("paddle_cloud")

    def test_factory_rapidocr(self, rapidocr_mode):
        assert get_ocr_provider().name == "rapidocr"


class TestExcelDirect:
    def test_xlsx_direct_read(self, rapidocr_mode, monkeypatch):
        """用例1：xlsx 直读——四字段正确、不经图像识别、PHI/分组行跳过。"""
        # 防御性断言：任何图像识别尝试都会爆炸（不依赖测试顺序的引擎单例状态）
        def _no_ocr(image):
            raise AssertionError("Excel 直读不应触发图像识别")

        monkeypatch.setattr(rapidocr_provider, "_ocr_image", _no_ocr)
        provider = get_ocr_provider()
        result = provider.parse(
            ocr_fixtures.make_xlsx(),
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            "检验报告.xlsx",
        )
        assert result["engine"] == "rapidocr/excel-direct"
        assert result["paths"] == ["excel"]
        by_name = {i["raw_name"]: i for i in result["items"]}
        # 四字段直读正确（数值单元格 135 int / 6.2 float → 干净字符串）
        assert by_name["白细胞计数"]["value"] == "6.2"
        assert by_name["白细胞计数"]["unit"] == "10^9/L"
        assert by_name["白细胞计数"]["reference_raw"] == "3.5 - 9.5"
        assert by_name["血红蛋白"]["value"] == "135"
        # PHI 行（姓名 张三）与分组行（血常规）、标题行不产出
        assert "张三" not in str(result)
        assert all("血常规" != i["raw_name"] for i in result["items"])
        # 直读无识别不确定性
        assert all(i["confidence"] == 1.0 for i in result["items"])


class TestPdfChannels:
    def test_text_layer_shortcut(self, rapidocr_mode, monkeypatch):
        """用例2a：有文本层 PDF 直接抽文本——不触发 OCR 模型，engine 记录短路。"""
        # 防御性断言：任何图像识别尝试都会爆炸
        def _no_ocr():
            raise AssertionError("文本层 PDF 不应触发 OCR 模型")

        monkeypatch.setattr(rapidocr_provider, "_get_ocr_engine", _no_ocr)
        provider = get_ocr_provider()
        pdf_bytes = ocr_fixtures.make_text_pdf(
            [
                ["WBC 6.2 10^9/L 3.5-9.5", "HGB 135 g/L 115-150"],
                ["UA 480 umol/L 208-428"],
            ]
        )
        result = provider.parse(pdf_bytes, "application/pdf", "电子报告.pdf")
        assert result["engine"] == "rapidocr/pdf-text-layer"
        assert result["paths"] == ["pdf-text", "pdf-text"]
        by_name = {i["raw_name"]: i for i in result["items"]}
        assert by_name["WBC"]["value"] == "6.2"
        assert by_name["WBC"]["unit"] == "10^9/L"
        assert by_name["WBC"]["reference_raw"] == "3.5-9.5"
        assert by_name["HGB"]["value"] == "135"
        assert by_name["UA"]["value"] == "480"
        assert all(i["confidence"] == 1.0 for i in result["items"])

    def test_scanned_pdf_renders_and_recognizes(self, rapidocr_mode):
        """用例2b：无文本层 PDF（图像转 PDF）→ 渲染 300dpi → 识别路径。"""
        provider = get_ocr_provider()
        result = provider.parse(
            ocr_fixtures.make_image_pdf(), "application/pdf", "扫描报告.pdf"
        )
        assert result["engine"] == "rapidocr/onnx"
        by_name = {i["raw_name"]: i for i in result["items"]}
        # 真实识别（表格路径或降级路径均可，四字段正确即验收）
        assert by_name["白细胞计数"]["value"] == "6.2"
        assert by_name["尿酸"]["value"] == "480"
        assert by_name["尿酸"]["unit"] in ("μmol/L", "umol/L")
        assert all(i["confidence"] is not None for i in result["items"])

    def test_page_limit_defense(self, rapidocr_mode):
        """用例6（防御路径）：页数 >30 → OcrParseError（重试链路兜底）。"""
        from app.core.config import get_settings

        assert get_settings().ocr_max_pages == 30
        pdf_bytes = ocr_fixtures.make_text_pdf([["WBC 6.2 10^9/L 3.5-9.5"]] * 31)
        provider = get_ocr_provider()
        with pytest.raises(OcrParseError, match="页数超限"):
            provider.parse(pdf_bytes, "application/pdf", "超厚报告.pdf")

    def test_timeout_cooperative(self, rapidocr_mode, monkeypatch):
        """用例6：协作式超时——超时 → OcrParseError（failed + 重试链路）。"""
        from app.core.config import get_settings

        monkeypatch.setattr(get_settings(), "ocr_timeout_seconds", 0)
        pdf_bytes = ocr_fixtures.make_text_pdf(
            [["WBC 6.2 10^9/L 3.5-9.5"], ["HGB 135 g/L 115-150"]]
        )
        provider = get_ocr_provider()
        with pytest.raises(OcrParseError, match="解析超时"):
            provider.parse(pdf_bytes, "application/pdf", "两页报告.pdf")


class TestImageFullChain:
    def test_table_image_full_chain(self, rapidocr_mode):
        """用例3：Pillow 表格图 → RapidOCR+RapidTable → 四字段 + 行置信度 + 演示态。"""
        provider = get_ocr_provider()
        result = provider.parse(
            ocr_fixtures.draw_table_image(), "image/png", "体检表格.png"
        )
        assert result["engine"] == "rapidocr/onnx"
        assert result["is_demo"] is True
        assert "PP-OCRv4" in result["engine_version"]
        assert result["disclaimer"]
        by_name = {i["raw_name"]: i for i in result["items"]}
        assert by_name["白细胞计数"]["value"] == "6.2"
        assert by_name["白细胞计数"]["unit"] == "10^9/L"
        assert by_name["白细胞计数"]["reference_raw"] == "3.5 - 9.5"
        assert by_name["血红蛋白"]["value"] == "135"
        assert by_name["空腹血糖"]["value"] == "5.4"
        # 行置信度入库（真实推理分数，表格路径=行内覆盖框最小分）
        assert all(i["confidence"] is not None and i["confidence"] > 0.5 for i in result["items"])
        # PHI 行（姓名 张三）不产出、不出现在任何输出文本中
        assert "张三" not in str(result)
        assert "姓名" not in str(result)

    def test_plain_lines_degrade_path(self, rapidocr_mode):
        """用例4：无表格线版式 → 行聚类 + 模式匹配仍产出四字段（运行时降级）。"""
        provider = get_ocr_provider()
        result = provider.parse(
            ocr_fixtures.draw_plain_lines_image(), "image/png", "段落报告.png"
        )
        assert result["paths"] == ["lines"]  # 降级路径留痕
        by_name = {i["raw_name"]: i for i in result["items"]}
        assert by_name["白细胞计数"]["value"] == "6.2"
        assert by_name["血红蛋白"]["value"] == "135"
        assert by_name["血红蛋白"]["unit"] == "g/L"

    def test_unsupported_type_rejected(self, rapidocr_mode):
        provider = get_ocr_provider()
        with pytest.raises(OcrParseError, match="不支持的文件类型"):
            provider.parse(b"x", "text/plain", "notes.txt")
