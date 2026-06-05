import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from app.models.schemas import ConferenceSchema
from app.registry.registry import lookup_schema

SCHEMAS_DIR = Path(__file__).resolve().parents[1] / "app" / "registry" / "schemas"

SCHEMA_FILES = [
    "ieee_tran_10pt.json",
    "acm_sigconf.json",
    "neurips_2025.json",
]


@pytest.mark.parametrize("filename", SCHEMA_FILES)
def test_conference_schema_json_validates(filename: str) -> None:
    path = SCHEMAS_DIR / filename
    data = json.loads(path.read_text(encoding="utf-8"))
    schema = ConferenceSchema.model_validate(data)
    assert schema.conference_id
    assert schema.document_class


def test_ieee_tran_typography_body_font_size() -> None:
    path = SCHEMAS_DIR / "ieee_tran_10pt.json"
    schema = ConferenceSchema.model_validate(json.loads(path.read_text(encoding="utf-8")))
    assert schema.typography.body_font_size_pt == 10.0


def test_acm_sigconf_anonymous_submission() -> None:
    path = SCHEMAS_DIR / "acm_sigconf.json"
    schema = ConferenceSchema.model_validate(json.loads(path.read_text(encoding="utf-8")))
    assert schema.anonymous_submission is True


def test_registry_lookup_ieee_tran_hit() -> None:
    schema = lookup_schema("IEEEtran", ["10pt", "twocolumn", "conference"])
    assert schema is not None
    assert schema.document_class == "IEEEtran"
    assert schema.conference_id == "ieee_tran_10pt"
    assert schema.typography.body_font_size_pt == 10.0


def test_registry_lookup_unknown_miss() -> None:
    assert lookup_schema("unknown_class", []) is None


def test_section_requirement_has_order_field() -> None:
    schema = lookup_schema("IEEEtran", ["10pt", "twocolumn", "conference"])
    assert schema is not None
    orders = [s.order for s in schema.sections]
    assert orders == sorted(orders)
    assert all(s.order >= 1 for s in schema.sections)


def test_compliance_mismatch_accepts_optional_location() -> None:
    from app.models.schemas import ComplianceMismatch, LocationHint, Severity

    mismatch = ComplianceMismatch(
        rule_id="font.size",
        severity=Severity.MAJOR,
        check_type="deterministic",
        expected="10pt",
        actual="12pt",
        actionable_fix="Remove \\large override.",
    )
    assert mismatch.location is None

    with_location = ComplianceMismatch(
        rule_id="font.size",
        severity=Severity.MAJOR,
        check_type="deterministic",
        expected="10pt",
        actual="12pt",
        location=LocationHint(section_name="Introduction", line_number=42),
        actionable_fix="Remove \\large override.",
    )
    assert with_location.location is not None
    assert with_location.location.section_name == "Introduction"


def test_page_layout_columns_bounds() -> None:
    from app.models.schemas import PageLayout

    with pytest.raises(ValidationError):
        PageLayout(columns=0)
    with pytest.raises(ValidationError):
        PageLayout(columns=4)
