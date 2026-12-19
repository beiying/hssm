"""指标标准化：单位落在参考范围里时仍能换算；报告常用名能映射到演示字典。"""
from types import SimpleNamespace

from app.models.ocr_indicator import OcrIndicator
from app.services.indicator_service import match_dictionary, refresh_row_state
from app.db.base import SessionLocal


def _entry(unit: str, conversions=None):
    return SimpleNamespace(id=7, standard_unit=unit, unit_conversion=conversions)


def test_missing_unit_recovered_from_reference_tail():
    row = OcrIndicator(
        raw_name="空腹血糖",
        raw_value="7.2",
        raw_unit=None,
        raw_reference_range="3.9--6.1 mmol/L ↑",
        confidence=1.0,
    )
    refresh_row_state(row, _entry("mmol/L"))
    assert row.normalized_value == 7.2
    assert row.normalized_unit == "mmol/L"
    assert row.flag == "abnormal"


def test_reference_stuffed_into_unit_field_still_normalizes():
    row = OcrIndicator(
        raw_name="总胆固醇",
        raw_value="5.60",
        raw_unit="≤5.2mmol/L↑",
        raw_reference_range=None,
        confidence=1.0,
    )
    refresh_row_state(row, _entry("mmol/L"))
    assert row.normalized_value == 5.6
    assert row.flag == "abnormal"


def test_micro_unit_spelling_matches_dictionary():
    row = OcrIndicator(
        raw_name="血清尿酸",
        raw_value="340.8",
        raw_unit=None,
        raw_reference_range="202--416 umol/L",
        confidence=1.0,
    )
    refresh_row_state(row, _entry("μmol/L"))
    assert row.normalized_value == 340.8
    assert row.flag == "normal"


def test_incompatible_unit_is_not_guessed():
    row = OcrIndicator(
        raw_name="红细胞压积",
        raw_value="0.45",
        raw_unit=None,
        raw_reference_range="0.4--0.5 L/L",
        confidence=1.0,
    )
    refresh_row_state(row, _entry("%"))
    assert row.normalized_value is None


def test_snapshot_reference_recovers_range_from_unit_column():
    from app.services.indicator_service import _effective_unit_and_reference

    _unit, reference = _effective_unit_and_reference("≤5.2mmol/L↑", None)
    assert reference == "≤5.2"
    _unit, reference = _effective_unit_and_reference(None, "3.9--6.1 mmol/L ↑")
    assert reference == "3.9--6.1"


def test_report_names_match_demo_dictionary():
    with SessionLocal() as db:
        assert match_dictionary(db, "血清丙氨酸氨基转移酶").code == "ALT"
        assert match_dictionary(db, "血清天冬氨酸氨基转移酶").code == "AST"
        assert match_dictionary(db, "血清γ-谷氨酰基转移酶").code == "GGT"
        assert match_dictionary(db, "血清尿酸").code == "UA"
        assert match_dictionary(db, "血清肌酐").code == "CREA"
        assert match_dictionary(db, "血清尿素").code == "BUN"
