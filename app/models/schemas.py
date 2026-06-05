from enum import Enum
from typing import Literal, Optional

from pydantic import BaseModel, Field


class Severity(str, Enum):
    CRITICAL = "critical"  # desk rejection risk
    MAJOR = "major"
    MINOR = "minor"


class SectionRequirement(BaseModel):
    name: str
    required: bool
    order: int  # 1-indexed ordinal — MUST be present for sequence validation
    max_words: Optional[int] = None
    heading_level: int = 1


class PageLayout(BaseModel):
    columns: int = Field(ge=1, le=3)
    margin_top_pt: Optional[float] = None
    margin_bottom_pt: Optional[float] = None
    margin_left_pt: Optional[float] = None
    margin_right_pt: Optional[float] = None
    column_gap_pt: Optional[float] = None
    text_width_pt: Optional[float] = None


class TypographySpec(BaseModel):
    font_family: str  # "Times New Roman", "Computer Modern"
    body_font_size_pt: float
    line_spacing: Optional[float] = None
    caption_font_size_pt: Optional[float] = None


class BibliographySpec(BaseModel):
    style: str  # "IEEE", "ACM", "natbib", "biblatex"
    package: Optional[str] = None
    max_references: Optional[int] = None
    et_al_threshold: int = 3
    include_doi: Optional[bool] = None


class LocationHint(BaseModel):
    section_name: Optional[str] = None
    paragraph_index: Optional[int] = None
    line_number: Optional[int] = None
    context_snippet: Optional[str] = Field(None, max_length=200)


class ComplianceMismatch(BaseModel):
    rule_id: str
    severity: Severity
    check_type: Literal["deterministic", "semantic"]
    expected: str
    actual: str
    location: Optional[LocationHint] = None
    actionable_fix: str


class ConferenceSchema(BaseModel):
    conference_id: str
    template_source: Literal["registry", "llm_extracted", "hybrid"]
    schema_version: str = "1.0"
    document_class: str
    document_class_options: list[str] = []
    max_pages: Optional[int] = None
    max_pages_references_included: bool = True
    sections: list[SectionRequirement]
    layout: PageLayout
    typography: TypographySpec
    bibliography: BibliographySpec
    anonymous_submission: bool
    prohibitions: list[str] = []


class ComplianceReport(BaseModel):
    job_id: str
    conference_id: str
    submission_filename: str
    overall_pass: bool
    desk_rejection_risk: bool
    mismatches: list[ComplianceMismatch]
    deterministic_check_count: int
    semantic_check_count: int
    processing_time_seconds: float
    llm_model_used: str
    schema_version: str
