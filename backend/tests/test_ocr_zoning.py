"""列对齐分区 + 非结构化文字留痕（方案一）纯函数与 Provider 测试。

分区规则（无模板先验）：
- 多片段行与相邻多片段行有 ≥2 个 x 对齐列 → 表格区网格行 → 四字段切分；
- 多片段不对齐行 → 叙述文本区 → 原文留痕（不做切分，防误切）；
- 单片段行按内容：切分成功 → 指标条目；失败 → 叙述留痕。
"""
from app.ocr import pipeline, zoning
from app.ocr.provider import get_ocr_provider
from tests import ocr_fixtures


def _line(text_fragments, y, score=0.95, xs=None):
    """构造聚类行：fragments/x 坐标/合并文本。"""
    if xs is None:
        xs = [100 + i * 200 for i in range(len(text_fragments))]
    return {
        "texts": list(text_fragments),
        "text": " ".join(text_fragments),
        "confidence": score,
        "y": y,
        "xs": xs,
        "centers": [(x, y) for x in xs],
    }


class TestClusterLinesKeepsGeometry:
    def test_lines_include_xs_and_centers(self):
        boxes = [[[30, 30], [180, 30], [180, 70], [30, 70]]]
        lines = pipeline.cluster_lines(boxes, ["白细胞计数"], [0.99])
        assert lines[0]["xs"] == [105.0]
        assert lines[0]["centers"] == [(105.0, 50.0)]


class TestPartitionLines:
    def test_aligned_multi_fragment_rows_are_table_zone(self):
        # 三行四列对齐（x 一致）→ 网格行 → 切分产出条目
        lines = [
            _line(["项目", "结果", "单位", "参考范围"], 100),
            _line(["白细胞计数", "6.2", "10^9/L", "3.5 - 9.5"], 160),
            _line(["血红蛋白", "135", "g/L", "115 - 150"], 220),
        ]
        items, blocks = zoning.partition_lines(lines)
        assert {i["raw_name"] for i in items} == {"白细胞计数", "血红蛋白"}
        # 表头行切分失败 → 丢弃（表格内部噪声，不留痕）
        assert blocks == []

    def test_unaligned_multi_fragment_lines_are_narrative(self):
        # 多片段叙述行（片段 x 与相邻行不共享列簇）→ 原文留痕，不做切分
        lines = [
            _line(["双肾形态大小正常，", "皮髓质分界清晰，", "集合系统未见分离。"], 100, xs=[80, 420, 760]),
            _line(["检验结论：", "上述各项", "未见明显异常。"], 170, xs=[250, 560, 900]),
        ]
        items, blocks = zoning.partition_lines(lines)
        assert items == []
        assert len(blocks) == 2
        assert "皮髓质分界清晰" in blocks[0]

    def test_column_jitter_within_cell_still_grid(self):
        # 单元格内文本长度不同导致中心抖动（±40px）→ 列簇归并，仍判网格行
        lines = [
            _line(["项目", "结果", "单位", "参考范围"], 100, xs=[60, 340, 540, 720]),
            _line(["白细胞计数", "6.2", "10^9/L", "3.5 - 9.5"], 160, xs=[100, 330, 550, 740]),
        ]
        items, blocks = zoning.partition_lines(lines)
        assert [i["raw_name"] for i in items] == ["白细胞计数"]
        assert blocks == []

    def test_single_fragment_split_success_is_item(self):
        # 单片段整行（OCR 打包行）：内容可切分 → 指标条目（既有降级路径行为保持）
        lines = [_line(["白细胞计数6.210~9/L3.5-9.5"], 100)]
        items, blocks = zoning.partition_lines(lines)
        assert items and items[0]["raw_name"] == "白细胞计数"
        assert items[0]["value"] == "6.2"
        assert blocks == []

    def test_single_fragment_split_failure_is_narrative(self):
        lines = [_line(["复查建议：三个月后复查血脂各项指标"], 100)]
        items, blocks = zoning.partition_lines(lines)
        assert items == []
        assert blocks == ["复查建议：三个月后复查血脂各项指标"]

    def test_mixed_page_partition(self):
        lines = [
            _line(["项目", "结果", "单位", "参考范围"], 100),
            _line(["尿酸", "480", "μmol/L", "208 - 428"], 160),
            _line(["双侧甲状腺形态大小正常，未见明显占位性病变。"], 240),
        ]
        items, blocks = zoning.partition_lines(lines)
        assert [i["raw_name"] for i in items] == ["尿酸"]
        assert len(blocks) == 1
        assert "甲状腺" in blocks[0]


class TestInAnyRect:
    def test_point_in_and_out(self):
        rects = [(0, 0, 100, 50), (200, 0, 300, 50)]
        assert zoning.in_any_rect((50, 25), rects) is True
        assert zoning.in_any_rect((150, 25), rects) is False


class TestProviderTextBlocks:
    def _rapidocr(self, monkeypatch):
        from app.core.config import get_settings

        monkeypatch.setattr(get_settings(), "ocr_provider", "rapidocr")

    def test_mixed_image_items_and_text_blocks(self, monkeypatch):
        """混合版式图：指标行产出条目，叙述段原文留痕（PHI 不入留痕）。"""
        self._rapidocr(monkeypatch)
        provider = get_ocr_provider()
        result = provider.parse(
            ocr_fixtures.draw_mixed_image(), "image/png", "混合报告.png"
        )
        by_name = {i["raw_name"]: i for i in result["items"]}
        assert by_name["白细胞计数"]["value"] == "6.2"
        assert by_name["尿酸"]["value"] == "480"
        blocks = "\n".join(b["text"] for b in result.get("text_blocks", []))
        assert "形态大小正常" in blocks  # 叙述原文可见
        # PHI 不入留痕
        assert "张三" not in str(result)

    def test_text_layer_pdf_narrative_preserved(self, monkeypatch):
        """文本层 PDF：切分失败的叙述行留痕，指标行照常产出。

        手写最小 PDF 夹具为 latin-1/Helvetica，叙述句用 ASCII（叙述/指标的
        分区判定不依赖中文；CJK 叙述见混合图像用例）。
        """
        self._rapidocr(monkeypatch)
        provider = get_ocr_provider()
        pdf = ocr_fixtures.make_text_pdf(
            [
                [
                    "WBC 6.2 10^9/L 3.5-9.5",
                    "Impression: no significant abnormality found.",
                    "Both kidneys unremarkable on examination.",
                ]
            ]
        )
        result = provider.parse(pdf, "application/pdf", "混合电子.pdf")
        assert result["engine"] == "rapidocr/pdf-text-layer"
        assert {i["raw_name"] for i in result["items"]} == {"WBC"}
        blocks = result.get("text_blocks", [])
        texts = "\n".join(b["text"] for b in blocks)
        assert "no significant abnormality" in texts
        assert "Both kidneys unremarkable" in texts
        assert blocks[0]["page"] == 1

    def test_all_indicator_pdf_has_no_text_blocks(self, monkeypatch):
        """纯指标文本 PDF：无叙述 → 不产生 text_blocks 键（结果干净）。"""
        self._rapidocr(monkeypatch)
        provider = get_ocr_provider()
        pdf = ocr_fixtures.make_text_pdf([["WBC 6.2 10^9/L 3.5-9.5"]])
        result = provider.parse(pdf, "application/pdf", "纯指标.pdf")
        assert "text_blocks" not in result
