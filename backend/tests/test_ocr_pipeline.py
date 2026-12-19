"""OCR 真实引擎：解析管道纯函数测试（TDD 先行）。

覆盖：检测框 y 聚类成行、四字段切分、表格 HTML→矩阵、结构校验、
表头映射、单元格置信度、去噪（跨页页眉页脚）、PHI 过滤、
编辑距离匹配、公共层字段校验、同名重复标记。
全部纯函数：零 DB / 零模型 / 零网络。
"""
from types import SimpleNamespace

from app.ocr import field_check, noise, pipeline


def _box(x1, y1, x2, y2, text, score):
    """构造 RapidOCR 风格的四点框 + 文本 + 置信度。"""
    return (
        [[x1, y1], [x2, y1], [x2, y2], [x1, y2]],
        text,
        score,
    )


# ---------- 行聚类 ----------


class TestClusterLines:
    def test_y_cluster_and_x_sort(self):
        # 三行内容，输入顺序打乱（按 y 中心聚类，行内按 x 排序）
        raw = [
            _box(320, 90, 380, 130, "6.2", 0.98),      # 第 2 行 value
            _box(30, 30, 180, 70, "白细胞计数", 0.99),  # 第 1 行 name
            _box(700, 30, 830, 70, "3.5 - 9.5", 0.91),  # 第 1 行 ref
            _box(30, 90, 180, 130, "血红蛋白", 0.95),   # 第 2 行 name
            _box(320, 30, 520, 70, "6.2x", 0.97),      # 第 1 行 value
        ]
        boxes = [r[0] for r in raw]
        texts = [r[1] for r in raw]
        scores = [r[2] for r in raw]
        lines = pipeline.cluster_lines(boxes, texts, scores)
        assert len(lines) == 2
        assert lines[0]["texts"] == ["白细胞计数", "6.2x", "3.5 - 9.5"]
        assert lines[0]["text"] == "白细胞计数 6.2x 3.5 - 9.5"
        # 行置信度 = 行内各文本框最小值
        assert lines[0]["confidence"] == 0.91
        assert lines[1]["texts"] == ["血红蛋白", "6.2"]
        assert lines[1]["confidence"] == 0.95

    def test_empty_input(self):
        assert pipeline.cluster_lines([], [], []) == []


# ---------- 四字段切分 ----------


class TestSplitFourFields:
    def test_standard_line(self):
        item = pipeline.split_four_fields("白细胞计数 6.2 10^9/L 3.5 - 9.5")
        assert item == {
            "raw_name": "白细胞计数",
            "value": "6.2",
            "unit": "10^9/L",
            "reference_raw": "3.5 - 9.5",
        }

    def test_unit_with_inner_space(self):
        # RapidTable/OCR 常见：单位内混入空格（μmol/ L）
        item = pipeline.split_four_fields("尿酸 480 μmol/ L 208 - 428")
        assert item["unit"] == "μmol/L"
        assert item["value"] == "480"
        assert item["reference_raw"] == "208 - 428"

    def test_reference_without_spaces(self):
        item = pipeline.split_four_fields("血红蛋白 135 g/L 115 -150")
        assert item["value"] == "135"
        assert item["unit"] == "g/L"
        assert item["reference_raw"] == "115 -150"

    def test_value_with_arrow_marker(self):
        # 结果列常带 ↑↓*H L 标记：剥离后取数值
        item = pipeline.split_four_fields("尿酸 480↑ μmol/L 208-428")
        assert item["value"] == "480"
        assert item["unit"] == "μmol/L"
        assert item["reference_raw"] == "208-428"

    def test_english_alias_line(self):
        item = pipeline.split_four_fields("HGB 135 g/L 115 - 150")
        assert item["raw_name"] == "HGB"
        assert item["value"] == "135"

    def test_no_reference_range(self):
        # 无参考范围：value 之后到行尾视为单位/备注（剥离箭头与纯中文备注）
        item = pipeline.split_four_fields("空腹血糖 5.4 mmol/L")
        assert item["raw_name"] == "空腹血糖"
        assert item["value"] == "5.4"
        assert item["unit"] == "mmol/L"
        assert item["reference_raw"] is None

    def test_line_without_number_returns_none(self):
        assert pipeline.split_four_fields("某某医院检验科报告") is None

    def test_only_number_no_name_returns_none(self):
        assert pipeline.split_four_fields("6.2 10^9/L") is None


class TestSplitCompactLines:
    """紧凑行（CJK OCR 常无空格）：真实识别输出形态。"""

    def test_compact_with_power_unit_and_reference(self):
        # 真实识别样例：^ 误读为 ~、无任何空格
        item = pipeline.split_four_fields("白细胞计数6.210~9/L3.5-9.5")
        assert item == {
            "raw_name": "白细胞计数",
            "value": "6.2",
            "unit": "10^9/L",
            "reference_raw": "3.5-9.5",
        }

    def test_compact_with_fullwidth_dash_reference(self):
        item = pipeline.split_four_fields("血红蛋白135g/L115－150")
        assert item["raw_name"] == "血红蛋白"
        assert item["value"] == "135"
        assert item["unit"] == "g/L"
        assert item["reference_raw"] == "115－150"

    def test_compact_value_only(self):
        item = pipeline.split_four_fields("尿酸480")
        assert item == {
            "raw_name": "尿酸",
            "value": "480",
            "unit": None,
            "reference_raw": None,
        }

    def test_compact_prefix_digits_stay_with_value(self):
        # 尾段首字母前有数字（135g/L）：数字留给值，字母起为单位
        item = pipeline.split_four_fields("白蛋白48g/L35-55")
        assert item["value"] == "48"
        assert item["unit"] == "g/L"
        assert item["reference_raw"] == "35-55"

    def test_compact_without_number_returns_none(self):
        assert pipeline.split_four_fields("某某医院检验报告") is None


class TestReportLayoutSplit:
    """体检报告常见版式：单位写在参考范围之后，或参考范围是单侧上限。"""

    def test_unit_after_double_dash_reference(self):
        item = pipeline.split_four_fields("空腹血糖 7.2 3.9--6.1 mmol/L ↑")
        assert item["raw_name"] == "空腹血糖"
        assert item["value"] == "7.2"
        assert item["unit"] == "mmol/L"
        assert item["reference_raw"] == "3.9--6.1"

    def test_power_unit_after_reference(self):
        item = pipeline.split_four_fields("白细胞 5.46 3.5--9.5 ×10^9/L")
        assert item["unit"] == "10^9/L"
        assert item["reference_raw"] == "3.5--9.5"

    def test_upper_bound_reference_is_not_unit(self):
        item = pipeline.split_four_fields("总胆固醇 5.60 ≤5.2mmol/L↑")
        assert item["value"] == "5.60"
        assert item["unit"] == "mmol/L"
        assert item["reference_raw"] == "≤5.2"

    def test_ascii_upper_bound_reference(self):
        item = pipeline.split_four_fields("甘油三酯 1.47 <1.7mmol/L")
        assert item["unit"] == "mmol/L"
        assert item["reference_raw"] == "<1.7"


class TestReferenceParse:
    def test_double_dash_keeps_positive_upper_bound(self):
        assert field_check.parse_reference("3.9--6.1 mmol/L ↑") == (3.9, 6.1)
        assert field_check.parse_reference("0--40 U/L") == (0.0, 40.0)

    def test_upper_bound_only(self):
        assert field_check.parse_reference("≤5.2") == (None, 5.2)
        assert field_check.parse_reference("<1.7") == (None, 1.7)


# ---------- 表格 HTML → 矩阵 ----------


class TestParseTableHtml:
    def test_basic_table(self):
        html = (
            "<html><body><table><tr><td>项目</td><td>结果</td></tr>"
            "<tr><td>白细胞计数</td><td>6.2</td></tr></table></body></html>"
        )
        matrix = pipeline.parse_table_html(html)
        assert matrix == [["项目", "结果"], ["白细胞计数", "6.2"]]

    def test_empty_html(self):
        assert pipeline.parse_table_html("<html><body></body></html>") == []


# ---------- 结构校验 ----------


class TestValidateTableStructure:
    def test_valid_matrix_passes(self):
        matrix = [
            ["项目", "结果", "单位", "参考范围"],
            ["白细胞计数", "6.2", "10^9/L", "3.5 - 9.5"],
            ["血红蛋白", "135", "g/L", "115 - 150"],
        ]
        ocr_texts = ["项目", "结果", "单位", "参考范围", "白细胞计数", "6.2", "10^9/L", "3.5 - 9.5", "血红蛋白", "135", "g/L", "115 - 150"]
        assert pipeline.validate_table_structure(matrix, ocr_texts) is True

    def test_too_many_columns_fails(self):
        matrix = [["a", "b", "c", "d", "e", "f", "g", "h", "i", "j", "k", "l", "m"]]
        assert pipeline.validate_table_structure(matrix, list("abcdefghijklm")) is False

    def test_low_fill_rate_fails(self):
        # 12 格仅 2 格非空 → 填充率不足
        matrix = [["项目", "", "", ""], ["白细胞", "", "", ""], ["", "", "", ""], ["", "", "", ""]]
        assert pipeline.validate_table_structure(matrix, ["项目", "白细胞"]) is False

    def test_hallucinated_cells_fail_consistency(self):
        # 表格还原编造了 OCR 未识别到的单元格内容 → 一致性不足
        matrix = [
            ["项目", "结果"],
            ["编造的指标甲", "编造的数值乙"],
            ["虚构内容丙", "幻觉内容丁"],
        ]
        assert pipeline.validate_table_structure(matrix, ["项目", "结果", "白细胞"]) is False


# ---------- 表头映射 → 四字段条目 ----------


class TestTableMatrixToItems:
    def test_header_keyword_mapping(self):
        matrix = [
            ["项目", "结果", "单位", "参考范围"],
            ["白细胞计数", "6.2", "10^9/L", "3.5 - 9.5"],
            ["血红蛋白", "135", "g/L", "115 - 150"],
        ]
        items = pipeline.table_matrix_to_items(matrix, row_confidences=[None, 0.97, 0.93])
        assert len(items) == 2
        first = items[0]
        assert first["raw_name"] == "白细胞计数"
        assert first["value"] == "6.2"
        assert first["unit"] == "10^9/L"
        assert first["reference_raw"] == "3.5 - 9.5"
        assert first["confidence"] == 0.97

    def test_header_synonyms(self):
        # 常见表头别名：检验项目/检测结果/生物参考区间
        matrix = [
            ["检验项目", "检测结果", "单位", "生物参考区间"],
            ["尿酸", "480", "μmol/L", "208 - 428"],
        ]
        items = pipeline.table_matrix_to_items(matrix, row_confidences=[None, 0.9])
        assert items[0]["raw_name"] == "尿酸"
        assert items[0]["reference_raw"] == "208 - 428"

    def test_position_fallback_without_header(self):
        # 无表头关键词：按列位置回退（0名称/1结果/2单位/3参考）
        matrix = [
            ["白细胞计数", "6.2", "10^9/L", "3.5 - 9.5"],
            ["血红蛋白", "135", "g/L", "115 - 150"],
        ]
        items = pipeline.table_matrix_to_items(matrix, row_confidences=[0.99, 0.98])
        assert items[0]["raw_name"] == "白细胞计数"
        assert items[0]["value"] == "6.2"

    def test_section_row_skipped(self):
        # 分组标题行（无结果值）跳过，不产出
        matrix = [
            ["项目", "结果", "单位", "参考范围"],
            ["血常规", "", "", ""],
            ["白细胞计数", "6.2", "10^9/L", "3.5 - 9.5"],
        ]
        items = pipeline.table_matrix_to_items(matrix, row_confidences=[None, 0.9, 0.9])
        assert [i["raw_name"] for i in items] == ["白细胞计数"]


# ---------- 单元格置信度 ----------


class TestCellConfidences:
    def test_row_confidence_is_min_of_covered_boxes(self):
        # 2×2 单元格矩形；行 0 覆盖两个 box（0.99/0.91），行 1 覆盖一个（0.95）
        cell_rects = [
            (0, 0, 100, 50),   # (r0,c0)
            (100, 0, 200, 50),  # (r0,c1)
            (0, 50, 100, 100),  # (r1,c0)
            (100, 50, 200, 100),
        ]
        logic_points = [[0, 0, 0, 0], [0, 0, 1, 1], [1, 1, 0, 0], [1, 1, 1, 1]]
        n_rows = 2
        boxes = [
            [[20, 10], [80, 10], [80, 40], [20, 40]],   # r0c0 内，中心 (50,25)
            [[120, 5], [180, 5], [180, 45], [120, 45]],  # r0c1 内，中心 (150,25)
            [[20, 60], [80, 60], [80, 90], [20, 90]],    # r1c0 内，中心 (50,75)
        ]
        scores = [0.99, 0.91, 0.95]
        confs = pipeline.cell_row_confidences(cell_rects, logic_points, n_rows, boxes, scores)
        assert confs == [0.91, 0.95]

    def test_row_without_box_gets_none(self):
        cell_rects = [(0, 0, 100, 50), (0, 50, 100, 100)]
        logic_points = [[0, 0, 0, 0], [1, 1, 0, 0]]
        confs = pipeline.cell_row_confidences(cell_rects, logic_points, 2, [], [])
        assert confs == [None, None]


# ---------- PHI 过滤 ----------


class TestPhiFilter:
    def test_phi_keywords_detected(self):
        for line in (
            "姓名：张三",
            "性别 男",
            "年龄 32 岁",
            "身份证号 110101199001011234",
            "门诊号 A20260101",
            "条码号 8001234",
            "样本号 S-01",
        ):
            assert noise.is_phi_line(line) is True, line

    def test_indicator_lines_not_phi(self):
        for line in ("白细胞计数 6.2", "血红蛋白 135 g/L", "空腹血糖 5.4 mmol/L"):
            assert noise.is_phi_line(line) is False, line


# ---------- 跨页页眉页脚去噪 ----------


class TestCrossPageRepeatFilter:
    def test_repeated_header_footer_removed(self):
        # 3 页：页首均含医院名，页脚含页码（数字不同 → 归一化后视为重复）
        pages = [
            {
                "lines": ["某某医院健康体检报告", "白细胞计数 6.2 10^9/L 3.5-9.5", "第 1 页 共 3 页"],
                "edge_lines": ["某某医院健康体检报告", "第 1 页 共 3 页"],
            },
            {
                "lines": ["某某医院健康体检报告", "血红蛋白 135 g/L 115-150", "第 2 页 共 3 页"],
                "edge_lines": ["某某医院健康体检报告", "第 2 页 共 3 页"],
            },
            {
                "lines": ["某某医院健康体检报告", "尿酸 480 μmol/L 208-428", "第 3 页 共 3 页"],
                "edge_lines": ["某某医院健康体检报告", "第 3 页 共 3 页"],
            },
        ]
        kept = noise.filter_cross_page_repeats(pages)
        assert all("某某医院健康体检报告" not in page["lines"] for page in kept)
        # 页码归一化（数字替换）后跨页一致 → 过滤
        assert all(not any("共 3 页" in ln for ln in page["lines"]) for page in kept)
        # 正文指标行保留
        assert kept[0]["lines"] == ["白细胞计数 6.2 10^9/L 3.5-9.5"]

    def test_single_page_content_untouched(self):
        pages = [
            {
                "lines": ["仅此一页的标题", "白细胞计数 6.2"],
                "edge_lines": ["仅此一页的标题"],
            }
        ]
        kept = noise.filter_cross_page_repeats(pages)
        assert kept[0]["lines"] == ["仅此一页的标题", "白细胞计数 6.2"]


# ---------- 编辑距离匹配 ----------


class TestFuzzyMatch:
    def test_distance_one_matches(self):
        # OCR 常见误读：白 → 自
        assert field_check.fuzzy_match("血红蛋自", ["血红蛋白"]) == "血红蛋白"

    def test_distance_two_rejected(self):
        assert field_check.fuzzy_match("血红XX白", ["血红蛋白"]) is None

    def test_short_name_not_fuzzy_matched(self):
        # 过短（<2 字符）不做模糊匹配，避免误命中
        assert field_check.fuzzy_match("A", ["AB"]) is None

    def test_exact_match_passthrough(self):
        assert field_check.fuzzy_match("尿酸", ["尿酸"]) == "尿酸"


# ---------- 公共层字段校验 ----------


def _entry(standard_name="尿酸", standard_unit="μmol/L", from_units=("mg/dL",)):
    conversion = [{"from_unit": u, "factor": 1.0} for u in from_units] if from_units else None
    return SimpleNamespace(
        standard_name=standard_name,
        aliases=[standard_name],
        standard_unit=standard_unit,
        unit_conversion=conversion,
    )


class TestCheckItemFields:
    def test_all_fields_pass(self):
        item = {"raw_name": "尿酸", "value": "480", "unit": "μmol/L", "reference_raw": "208 - 428"}
        # entry=None 表示字典未匹配（名称检查失败）
        assert field_check.check_item_fields(item, entry=_entry()) == []

    def test_value_unparseable(self):
        item = {"raw_name": "尿酸", "value": "4x0", "unit": "μmol/L", "reference_raw": "208 - 428"}
        assert "value_unparseable" in field_check.check_item_fields(item, entry=_entry())

    def test_unit_not_in_dictionary(self):
        item = {"raw_name": "尿酸", "value": "480", "unit": "mg/kg", "reference_raw": "208 - 428"}
        assert "unit_not_in_dictionary" in field_check.check_item_fields(item, entry=_entry())

    def test_unit_with_inner_space_normalized(self):
        # 单位内的空格在比较前清洗（μmol/ L == μmol/L）
        item = {"raw_name": "尿酸", "value": "480", "unit": "μmol/ L", "reference_raw": "208 - 428"}
        assert field_check.check_item_fields(item, entry=_entry()) == []

    def test_unit_from_conversion_rule_accepted(self):
        item = {"raw_name": "尿酸", "value": "8.0", "unit": "mg/dL", "reference_raw": "3.5 - 7.2"}
        assert field_check.check_item_fields(item, entry=_entry()) == []

    def test_reference_unparseable(self):
        item = {"raw_name": "尿酸", "value": "480", "unit": "μmol/L", "reference_raw": "见报告"}
        assert "reference_unparseable" in field_check.check_item_fields(item, entry=_entry())

    def test_reference_missing_counts_as_unparseable(self):
        item = {"raw_name": "尿酸", "value": "480", "unit": "μmol/L", "reference_raw": None}
        assert "reference_unparseable" in field_check.check_item_fields(item, entry=_entry())

    def test_name_unmatched(self):
        item = {"raw_name": "血清视黄醇结合蛋白", "value": "42", "unit": "mg/L", "reference_raw": "25 - 70"}
        assert "name_unmatched" in field_check.check_item_fields(item, entry=None)


# ---------- 同名重复标记 ----------


class TestDuplicateNames:
    def test_duplicate_names_flagged(self):
        items = [
            {"raw_name": "白细胞计数", "value": "6.2"},
            {"raw_name": "血红蛋白", "value": "135"},
            {"raw_name": "白细胞计数", "value": "7.1"},
        ]
        dup = field_check.find_duplicate_names(items)
        assert dup == {"白细胞计数"}

    def test_unique_names_not_flagged(self):
        items = [
            {"raw_name": "白细胞计数", "value": "6.2"},
            {"raw_name": "血红蛋白", "value": "135"},
        ]
        assert field_check.find_duplicate_names(items) == set()
