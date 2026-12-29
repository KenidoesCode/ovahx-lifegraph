import pytest

from app.services.standardisation import mapping as m


def test_known_conversions():
    assert m.convert(90, "2345-7", "mg/dL", "mmol/L") == pytest.approx(4.995, abs=0.001)
    assert m.convert(1.2, "2160-0", "mg/dL", "umol/L") == pytest.approx(106.08)
    assert m.convert(106.08, "2160-0", "µmol/L", "mg/dL") == pytest.approx(1.2)
    assert m.standardise("HbA1c", 6.5, "%").converted_value == 6.5


@pytest.mark.parametrize("name,code", [
    ("HBA1C", "4548-4"), ("Hb A1c", "4548-4"), ("Glycosylated Hemoglobin", "4548-4"),
    ("S. Creatinine", "2160-0"), ("Serum Creat", "2160-0"), ("Fasting Glucose", "2345-7"),
])
def test_aliases(name, code):
    assert m.standardise(name, 1.0, {"4548-4": "%"}.get(code, "mg/dL")).standard_code == code


def test_fasting_is_marked_as_a_broader_mapping():
    assert m.standardise("Glucose Fasting", 90, "mg/dL").mapping_confidence == "BROADER"


@pytest.mark.parametrize("test,unit,status", [
    ("Creatinine", "g/L", "UNKNOWN_UNIT"), ("Creatinine", "", "MISSING_UNIT"),
    ("HbA1c", "mmol/mol", "UNKNOWN_UNIT"), ("Creat clearance", "mL/min", "UNMAPPED_TEST"),
    ("Serum Uric Acid", "mg/dL", "UNMAPPED_TEST"), ("Urine creatinine", "mg/dL", "UNMAPPED_TEST"),
])
def test_nothing_is_guessed(test, unit, status):
    result = m.standardise(test, 1.0, unit)
    assert result.conversion_status == status and result.converted_value is None


def test_conflicting_code_and_name_are_rejected():
    assert m.standardise("HbA1c", 1.0, "%", loinc="2160-0").conversion_status == "UNMAPPED_TEST"
    assert m.standardise("Creatinine", 1.0, "mg/dL", loinc="9999-9").conversion_status == "UNMAPPED_TEST"


def test_original_measurement_is_preserved(loaded):
    from sqlalchemy import select
    from app.database import session_scope
    from app.models import tables as t
    with session_scope() as s:
        o = s.scalars(select(t.Observation).where(t.Observation.conversion_status == "CONVERTED")).first()
    assert o.original_value != o.converted_value and o.original_unit != o.canonical_unit
