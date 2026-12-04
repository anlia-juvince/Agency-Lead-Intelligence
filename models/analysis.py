from typing import Literal
from pydantic import BaseModel, Field, ConfigDict


class Finding(BaseModel):
    category: Literal[
        "SEO", "Content", "Conversion", "Trust", "Technical", "Local visibility"
    ]
    issue: str = Field(min_length=3, max_length=300)
    evidence: str = Field(min_length=3, max_length=500)
    priority: Literal["High", "Medium", "Low"]
    recommended_action: str = Field(min_length=3, max_length=500)


class LeadAnalysis(BaseModel):
    model_config = ConfigDict(extra="forbid")

    business_summary: str = Field(min_length=10, max_length=1000)
    strengths: list[str] = Field(default_factory=list, max_length=8)
    findings: list[Finding] = Field(default_factory=list, max_length=12)
    suggested_services: list[str] = Field(default_factory=list, max_length=8)
    outreach_angle: str = Field(min_length=5, max_length=600)
    evidence_limitations: list[str] = Field(default_factory=list, max_length=8)
