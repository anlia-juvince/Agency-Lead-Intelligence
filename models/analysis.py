
from typing import Literal, Optional

from pydantic import BaseModel, Field, ConfigDict


# Allowed analysis categories
FindingCategory = Literal[
    "SEO",
    "Content",
    "Conversion",
    "Trust",
    "Technical",
    "Local visibility",
    "AEO",
    "Social media",
    "Reputation",
    "Performance marketing",
]


PriorityLevel = Literal[
    "High",
    "Medium",
    "Low",
]


EvidenceType = Literal[
    "Verified",
    "Observed",
    "Inferred",
    "Unknown",
    "Not assessed",
]


class Finding(BaseModel):
    """A specific business issue or growth opportunity."""

    model_config = ConfigDict(extra="forbid")

    category: FindingCategory

    issue: str = Field(
        min_length=3,
        max_length=300,
    )

    evidence: str = Field(
        min_length=3,
        max_length=700,
    )

    source_url: Optional[str] = Field(
        default=None,
        max_length=1000,
    )

    evidence_type: EvidenceType = "Observed"

    business_impact: str = Field(
        default="",
        max_length=500,
    )

    priority: PriorityLevel

    recommended_action: str = Field(
        min_length=3,
        max_length=700,
    )

    confidence: int = Field(
        default=50,
        ge=0,
        le=100,
    )

    suggested_kpi: Optional[str] = Field(
        default=None,
        max_length=300,
    )


class Strength(BaseModel):
    """A positive business or digital presence observation."""

    model_config = ConfigDict(extra="forbid")

    strength: str = Field(
        min_length=3,
        max_length=300,
    )

    evidence: str = Field(
        min_length=3,
        max_length=500,
    )

    source_url: Optional[str] = None


class ServiceRecommendation(BaseModel):
    """Agency service recommendation based on actual findings."""

    model_config = ConfigDict(extra="forbid")

    service: str = Field(
        min_length=2,
        max_length=100,
    )

    reason: str = Field(
        min_length=5,
        max_length=500,
    )

    related_findings: list[str] = Field(
        default_factory=list,
        max_length=5,
    )

    expected_benefit: str = Field(
        default="",
        max_length=400,
    )


class RoadmapItem(BaseModel):
    """A recommended growth action within a time period."""

    model_config = ConfigDict(extra="forbid")

    action: str = Field(
        min_length=3,
        max_length=300,
    )

    objective: str = Field(
        min_length=3,
        max_length=300,
    )

    suggested_kpi: Optional[str] = Field(
        default=None,
        max_length=300,
    )


class GrowthRoadmap(BaseModel):
    """A practical 30/60/90-day growth plan."""

    model_config = ConfigDict(extra="forbid")

    days_30: list[RoadmapItem] = Field(
        default_factory=list,
        max_length=6,
    )

    days_60: list[RoadmapItem] = Field(
        default_factory=list,
        max_length=6,
    )

    days_90: list[RoadmapItem] = Field(
        default_factory=list,
        max_length=6,
    )


class CompetitorObservation(BaseModel):
    """Competitor information only when evidence is available."""

    model_config = ConfigDict(extra="forbid")

    competitor_name: str = Field(
        min_length=2,
        max_length=200,
    )

    observation: str = Field(
        min_length=3,
        max_length=500,
    )

    source_url: Optional[str] = None

    evidence_type: EvidenceType = "Observed"


class LeadAnalysis(BaseModel):
    """Complete AI-generated business intelligence analysis."""

    model_config = ConfigDict(extra="forbid")

    # Business overview
    business_summary: str = Field(
        min_length=10,
        max_length=1500,
    )

    business_category: Optional[str] = None

    target_audience: list[str] = Field(
        default_factory=list,
        max_length=8,
    )

    # Positive observations
    strengths: list[str] = Field(
        default_factory=list,
        max_length=8,
    )

    detailed_strengths: list[Strength] = Field(
        default_factory=list,
        max_length=8,
    )

    # Problems and opportunities
    findings: list[Finding] = Field(
        default_factory=list,
        max_length=20,
    )

    # Agency recommendations
    suggested_services: list[str] = Field(
        default_factory=list,
        max_length=8,
    )

    service_recommendations: list[ServiceRecommendation] = Field(
        default_factory=list,
        max_length=8,
    )

    # Sales intelligence
    outreach_angle: str = Field(
        min_length=5,
        max_length=600,
    )

    # Evidence and limitations
    evidence_limitations: list[str] = Field(
        default_factory=list,
        max_length=12,
    )

    data_gaps: list[str] = Field(
        default_factory=list,
        max_length=12,
    )

    # Competitor observations
    competitor_observations: list[CompetitorObservation] = Field(
        default_factory=list,
        max_length=8,
    )

    # Growth strategy
    growth_roadmap: GrowthRoadmap = Field(
        default_factory=GrowthRoadmap,
    )

    # Overall recommendation
    overall_recommendation: str = Field(
        default="",
        max_length=1000,
    )
