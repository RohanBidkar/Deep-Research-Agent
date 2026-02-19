from pydantic import BaseModel, Field


class ResearchRequest(BaseModel):
    topic: str = Field(..., min_length=3, max_length=300)
    objectives: str = Field(default="", max_length=3000)


class SourceAssessment(BaseModel):
    url: str
    domain: str
    score: int
    label: str
    reason: str


class EvidenceRow(BaseModel):
    claim: str
    evidence: str
    source: str


class QualityChecks(BaseModel):
    word_count: int
    source_count: int
    has_evidence_matrix: bool
    flags: list[str]


class ResearchResponse(BaseModel):
    topic: str
    report_markdown: str
    sources: list[str]
    research_plan: list[str]
    source_assessments: list[SourceAssessment]
    evidence_matrix: list[EvidenceRow]
    quality_checks: QualityChecks
    generated_at: str


class PdfRequest(BaseModel):
    title: str = Field(..., min_length=3, max_length=300)
    report_markdown: str = Field(..., min_length=10)
