import re
from typing import Annotated, Literal, Optional

from pydantic import (
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    field_validator,
    model_validator,
)


# =========================================================
# 1. ALLOWED VALUES
# =========================================================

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

PriorityLevel = Literal["High", "Medium", "Low"]

AuditPriority = Literal[
    "High",
    "Medium",
    "Low",
    "Not assessed",
]

EvidenceType = Literal[
    "Verified",
    "Observed",
    "Inferred",
    "Unknown",
    "Not assessed",
]

AuditStatus = Literal[
    "Meets best practice",
    "Needs improvement",
    "Needs review",
    "Not assessed",
]

AgencyService = Literal[
    "SEO",
    "AEO",
    "Performance marketing",
]

EvidenceSufficiency = Literal[
    "sufficient",
    "partial",
    "insufficient",
]

NOT_ASSESSED_TYPES = {"Unknown", "Not assessed"}

CONFIDENCE_CAPS = {
    "Unknown": 40,
    "Not assessed": 40,
    "Inferred": 70,
}

DEFAULT_GAP = "Not assessed."

VALID_SERVICES = {
    "SEO",
    "AEO",
    "Performance marketing",
}


# =========================================================
# 2. SHARED NORMALIZATION HELPERS
# =========================================================

def _clean_url(value):
    """Accept only valid-looking HTTP and HTTPS URLs."""
    if not isinstance(value, str):
        return None

    value = value.strip()

    if not value or len(value) > 1000:
        return None

    if re.match(r"^https?://[^\s]+$", value, re.IGNORECASE):
        return value

    return None


SafeUrl = Annotated[
    Optional[str],
    BeforeValidator(_clean_url),
]


def _normalize_evidence_type(value):
    if not isinstance(value, str):
        return "Not assessed"

    text = value.strip().lower()

    mapping = {
        "verified": "Verified",
        "confirmed": "Verified",
        "directly verified": "Verified",
        "observed": "Observed",
        "visible": "Observed",
        "directly observed": "Observed",
        "inferred": "Inferred",
        "inference": "Inferred",
        "estimated": "Inferred",
        "unknown": "Unknown",
        "not known": "Unknown",
        "not assessed": "Not assessed",
        "unassessed": "Not assessed",
        "not available": "Not assessed",
        "insufficient evidence": "Not assessed",
    }

    return mapping.get(text, "Not assessed")


def _normalize_priority(value):
    if not isinstance(value, str):
        return "Medium"

    text = value.strip().lower()

    mapping = {
        "high": "High",
        "critical": "High",
        "urgent": "High",
        "medium": "Medium",
        "moderate": "Medium",
        "normal": "Medium",
        "low": "Low",
        "minor": "Low",
        "not assessed": "Not assessed",
        "unknown": "Not assessed",
    }

    return mapping.get(text, "Medium")


def _normalize_finding_category(value):
    if not isinstance(value, str):
        return value

    text = value.strip().lower()

    mapping = {
        "seo": "SEO",
        "search engine optimization": "SEO",
        "search engine optimisation": "SEO",
        "local seo": "Local visibility",
        "local visibility": "Local visibility",
        "aeo": "AEO",
        "answer engine optimization": "AEO",
        "answer engine optimisation": "AEO",
        "content": "Content",
        "content marketing": "Content",
        "conversion": "Conversion",
        "conversion optimization": "Conversion",
        "conversion optimisation": "Conversion",
        "trust": "Trust",
        "technical": "Technical",
        "technical seo": "Technical",
        "social": "Social media",
        "social media": "Social media",
        "reputation": "Reputation",
        "online reputation": "Reputation",
        "reviews": "Reputation",
        "performance marketing": "Performance marketing",
        "paid advertising": "Performance marketing",
        "paid media": "Performance marketing",
    }

    return mapping.get(text, value)


def _normalize_audit_status(value):
    if not isinstance(value, str):
        return None

    text = value.strip().lower()

    mapping = {
        "meets best practice": "Meets best practice",
        "meets expectations": "Meets best practice",
        "good": "Meets best practice",
        "good condition": "Meets best practice",
        "satisfactory": "Meets best practice",
        "needs improvement": "Needs improvement",
        "improvement needed": "Needs improvement",
        "poor": "Needs improvement",
        "gap identified": "Needs improvement",
        "needs review": "Needs review",
        "requires review": "Needs review",
        "partially meets": "Needs review",
        "not assessed": "Not assessed",
        "unknown": "Not assessed",
        "insufficient evidence": "Not assessed",
        "unable to assess": "Not assessed",
    }

    return mapping.get(text)


# =========================================================
# 3. SERVICE NORMALIZATION
# =========================================================

def _normalize_service(value):
    if not isinstance(value, str):
        return value

    text = value.strip()
    lowered = text.lower()

    if not lowered:
        return text

    if (
        "aeo" in lowered
        or "answer engine" in lowered
        or "generative engine optimization" in lowered
        or "generative engine optimisation" in lowered
        or "geo optimization" in lowered
        or "geo optimisation" in lowered
    ):
        return "AEO"

    if re.search(
        r"\b(performance|paid|ppc|advertising|"
        r"advertisement|google ads|facebook ads|"
        r"meta ads|paid media|media buying)\b",
        lowered,
    ):
        return "Performance marketing"

    if re.search(
        r"\b(seo|search engine|website optimization|"
        r"website optimisation|on.page seo|technical seo|"
        r"local seo|reputation management|online reputation|"
        r"review management|local search|"
        r"search optimization|search optimisation)\b",
        lowered,
    ):
        return "SEO"

    return text


def _service_or_none(value):
    normalized = _normalize_service(value)
    if normalized in VALID_SERVICES:
        return normalized
    return None


AgencyServiceField = Annotated[
    Optional[AgencyService],
    BeforeValidator(_service_or_none),
]


# =========================================================
# 4. INDUSTRY AUDIT STATUS NORMALIZATION
# =========================================================

def _normalize_industry_audit_status(value):
    if not isinstance(value, str):
        return "Not assessed"

    text = value.strip().lower()

    if text in {"partially assessed", "partial", "partly assessed"}:
        return "Partially assessed"

    if text in {"assessed", "fully assessed", "complete"}:
        return "Assessed"

    return "Not assessed"


# =========================================================
# 5. TEN INDUSTRY AUDIT AREAS
# =========================================================

AUDIT_AREAS = {
    "Google Business Profile completeness": (
        "A complete and accurate Google Business Profile with "
        "the correct category, contact details, opening hours, "
        "photos and answered reviews."
    ),
    "Website quality": (
        "A fast, secure HTTPS website with clear business "
        "information, useful content and simple navigation."
    ),
    "SEO": (
        "Unique page titles and meta descriptions, a clear "
        "heading structure, descriptive image alt text, "
        "crawlable pages and a sitemap."
    ),
    "Local SEO": (
        "Consistent business name, address and phone details, "
        "location-relevant content, local business structured "
        "data and a complete Google Business Profile."
    ),
    "AEO readiness": (
        "Clear answers to customer questions, useful FAQ "
        "content and appropriate structured data that help "
        "answer engines understand the business."
    ),
    "Content quality": (
        "Helpful, original and up-to-date content explaining "
        "the business services, products and offers."
    ),
    "Mobile friendliness": (
        "A responsive mobile layout with easy ways to call, "
        "book, enquire and get directions."
    ),
    "Social media presence": (
        "Active official social profiles on relevant platforms, "
        "with consistent business information."
    ),
    "Online reputation and reviews": (
        "A healthy number of recent reviews, a strong rating "
        "and professional responses to customer feedback."
    ),
    "Customer enquiry and conversion process": (
        "Easy enquiry and booking options such as phone, "
        "contact forms, WhatsApp or online booking."
    ),
}


_AREA_KEYWORDS = [
    ("Local SEO", ["local seo", "local search", "local visibility"]),
    ("AEO readiness", ["aeo", "answer engine", "ai search"]),
    (
        "Google Business Profile completeness",
        ["google business", "gbp", "business profile", "google profile", "google listing"],
    ),
    (
        "Customer enquiry and conversion process",
        ["enquiry", "inquiry", "conversion", "booking", "lead capture", "contact"],
    ),
    ("Online reputation and reviews", ["reputation", "review"]),
    ("Mobile friendliness", ["mobile"]),
    ("Social media presence", ["social"]),
    ("Content quality", ["content"]),
    ("SEO", ["website seo", "technical seo", "on-page", "on page", "seo", "search engine"]),
    ("Website quality", ["website", "site quality"]),
]


def _canonical_area(value):
    if not isinstance(value, str):
        return value

    text = value.strip()
    lowered = text.lower()

    for canonical in AUDIT_AREAS:
        if lowered == canonical.lower():
            return canonical

    for canonical, keywords in _AREA_KEYWORDS:
        if any(keyword in lowered for keyword in keywords):
            return canonical

    return text


# =========================================================
# 6. BUSINESS FINDINGS
# =========================================================

class Finding(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    category: FindingCategory
    issue: str = Field(min_length=3, max_length=300)
    evidence: str = Field(min_length=3, max_length=700)
    source_url: SafeUrl = Field(default=None, max_length=1000)
    evidence_type: EvidenceType = "Unknown"
    business_impact: str = Field(default="", max_length=500)
    priority: PriorityLevel
    recommended_action: str = Field(min_length=3, max_length=700)
    agency_service: AgencyServiceField = None
    confidence: int = Field(default=50, ge=0, le=100)
    suggested_kpi: Optional[str] = Field(default=None, max_length=300)

    @field_validator("category", mode="before")
    @classmethod
    def normalize_category(cls, value):
        return _normalize_finding_category(value)

    @field_validator("evidence_type", mode="before")
    @classmethod
    def normalize_evidence(cls, value):
        return _normalize_evidence_type(value)

    @field_validator("priority", mode="before")
    @classmethod
    def normalize_finding_priority(cls, value):
        return _normalize_priority(value)

    @model_validator(mode="after")
    def limit_confidence(self):
        cap = CONFIDENCE_CAPS.get(self.evidence_type)
        if cap is not None:
            self.confidence = min(self.confidence, cap)
        return self


# =========================================================
# 7. BUSINESS STRENGTHS
# =========================================================

class Strength(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    strength: str = Field(min_length=3, max_length=300)
    evidence: str = Field(min_length=3, max_length=500)
    source_url: SafeUrl = Field(default=None, max_length=1000)
    evidence_type: EvidenceType = "Observed"

    @field_validator("evidence_type", mode="before")
    @classmethod
    def normalize_evidence(cls, value):
        return _normalize_evidence_type(value)


# =========================================================
# 8. AGENCY SERVICE RECOMMENDATIONS
# =========================================================

class ServiceRecommendation(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    service: AgencyService
    reason: str = Field(min_length=5, max_length=500)
    related_findings: list[str] = Field(default_factory=list, max_length=5)
    expected_benefit: str = Field(default="", max_length=400)

    @field_validator("service", mode="before")
    @classmethod
    def normalize_service_name(cls, value):
        normalized = _normalize_service(value)
        if normalized not in VALID_SERVICES:
            raise ValueError(
                "Service must be SEO, AEO or Performance marketing."
            )
        return normalized


# =========================================================
# 9. INDUSTRY BEST-PRACTICE AUDIT FINDING
# =========================================================

class IndustryAuditFinding(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    area: str = Field(min_length=2, max_length=150)
    best_practice: str = Field(min_length=3, max_length=600)
    actual_status: str = Field(min_length=3, max_length=600)
    evidence: str = Field(default="Evidence not available.", max_length=700)
    evidence_type: EvidenceType = "Not assessed"
    status: Optional[AuditStatus] = None
    gap: str = Field(default=DEFAULT_GAP, max_length=500)
    impact: str = Field(default="Impact not assessed.", max_length=500)
    priority: AuditPriority = "Medium"
    recommendation: str = Field(min_length=3, max_length=700)
    source_url: SafeUrl = Field(default=None, max_length=1000)

    @field_validator("area", mode="before")
    @classmethod
    def standard_area_name(cls, value):
        return _canonical_area(value)

    @field_validator("evidence_type", mode="before")
    @classmethod
    def normalize_evidence(cls, value):
        return _normalize_evidence_type(value)

    @field_validator("status", mode="before")
    @classmethod
    def normalize_status(cls, value):
        return _normalize_audit_status(value)

    @field_validator("priority", mode="before")
    @classmethod
    def normalize_priority(cls, value):
        return _normalize_priority(value)

    @model_validator(mode="after")
    def apply_evidence_rules(self):
        if self.evidence_type in NOT_ASSESSED_TYPES:
            self.status = "Not assessed"
            self.priority = "Not assessed"
            self.gap = DEFAULT_GAP
            if not self.impact.strip():
                self.impact = "Impact not assessed."
            return self

        if self.evidence_type == "Inferred":
            self.status = "Needs review"
            if self.priority == "Not assessed":
                self.priority = "Medium"
            return self

        if self.status is None:
            self.status = "Needs review"

        if self.status == "Not assessed":
            self.priority = "Not assessed"
            self.gap = DEFAULT_GAP
        elif self.status == "Meets best practice":
            if self.priority == "Not assessed":
                self.priority = "Low"
        elif self.status in {"Needs review", "Needs improvement"}:
            if self.priority == "Not assessed":
                self.priority = "Medium"

        return self


# =========================================================
# 10. PLACEHOLDER FINDINGS
# =========================================================

def _placeholder_finding(area):
    return IndustryAuditFinding(
        area=area,
        best_practice=AUDIT_AREAS[area],
        actual_status="Not assessed. No evidence was collected for this area.",
        evidence="Evidence not available.",
        evidence_type="Not assessed",
        status="Not assessed",
        gap=DEFAULT_GAP,
        impact="Impact not assessed.",
        priority="Not assessed",
        recommendation="Collect reliable evidence for this area before recommending any changes.",
    )


# =========================================================
# 11. COMPLETE INDUSTRY AUDIT
# =========================================================

class IndustryAudit(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    industry: Optional[str] = Field(default=None, max_length=150)
    audit_status: Literal["Not assessed", "Partially assessed", "Assessed"] = "Not assessed"
    findings: list[IndustryAuditFinding] = Field(default_factory=list, max_length=20)
    limitations: list[str] = Field(default_factory=list, max_length=12)

    @field_validator("audit_status", mode="before")
    @classmethod
    def normalize_audit_status(cls, value):
        return _normalize_industry_audit_status(value)

    @model_validator(mode="after")
    def complete_and_summarise(self):
        unique_findings = {}
        discarded_areas = []

        for finding in self.findings:
            area = finding.area
            if area not in AUDIT_AREAS:
                discarded_areas.append(area)
                continue
            if area not in unique_findings:
                unique_findings[area] = finding

        missing = [area for area in AUDIT_AREAS if area not in unique_findings]

        for area in missing:
            unique_findings[area] = _placeholder_finding(area)

        self.findings = [unique_findings[area] for area in AUDIT_AREAS]

        if missing and len(self.limitations) < 12:
            self.limitations.append(
                "No evidence was collected for: " + ", ".join(missing) + "."
            )

        if discarded_areas and len(self.limitations) < 12:
            self.limitations.append(
                "Unrecognised audit areas were excluded: "
                + ", ".join(discarded_areas[:5])
                + "."
            )

        assessed = [
            finding for finding in self.findings if finding.status != "Not assessed"
        ]

        if not assessed:
            self.audit_status = "Not assessed"
        elif len(assessed) == len(self.findings):
            self.audit_status = "Assessed"
        else:
            self.audit_status = "Partially assessed"

        return self


# =========================================================
# 12. COMPETITOR MODELS - BACKEND COMPATIBILITY ONLY
# =========================================================

class CompetitorObservation(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    competitor_name: str = Field(min_length=2, max_length=200)
    observation: str = Field(min_length=3, max_length=500)
    source_url: SafeUrl = Field(default=None, max_length=1000)
    evidence_type: EvidenceType = "Observed"

    @field_validator("evidence_type", mode="before")
    @classmethod
    def normalize_evidence(cls, value):
        return _normalize_evidence_type(value)


class ComparisonInsights(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    where_selected_business_performs_well: list[str] = Field(default_factory=list, max_length=8)
    where_top_business_performs_better: list[str] = Field(default_factory=list, max_length=8)
    improvements_to_learn_from: list[str] = Field(default_factory=list, max_length=8)
    online_presence_opportunities: list[str] = Field(default_factory=list, max_length=8)


# =========================================================
# 13. COMPLETE AI BUSINESS ANALYSIS
# =========================================================

class LeadAnalysis(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    # NEW: forces the model to state whether evidence was enough
    evidence_sufficiency: EvidenceSufficiency = "partial"

    # NEW: specific missing evidence items
    blocking_gaps: list[str] = Field(default_factory=list, max_length=12)

    business_summary: str = Field(min_length=10, max_length=1500)
    business_category: Optional[str] = Field(default=None, max_length=200)
    target_audience: list[str] = Field(default_factory=list, max_length=8)
    strengths: list[str] = Field(default_factory=list, max_length=8)
    detailed_strengths: list[Strength] = Field(default_factory=list, max_length=8)
    findings: list[Finding] = Field(default_factory=list, max_length=20)
    industry_audit: IndustryAudit = Field(default_factory=IndustryAudit)
    competitor_observations: list[CompetitorObservation] = Field(default_factory=list, max_length=8)
    comparison_insights: ComparisonInsights = Field(default_factory=ComparisonInsights)
    suggested_services: list[str] = Field(default_factory=list, max_length=8)
    service_recommendations: list[ServiceRecommendation] = Field(default_factory=list, max_length=8)
    outreach_angle: str = Field(min_length=5, max_length=600)
    overall_recommendation: str = Field(default="", max_length=1000)
    evidence_limitations: list[str] = Field(default_factory=list, max_length=12)
    data_gaps: list[str] = Field(default_factory=list, max_length=12)

    @model_validator(mode="after")
    def tidy(self):
        priority_rank = {"High": 0, "Medium": 1, "Low": 2}
        self.findings.sort(key=lambda f: priority_rank[f.priority])

        services = []
        candidates = list(self.suggested_services) + [
            rec.service for rec in self.service_recommendations
        ]
        for candidate in candidates:
            service = _service_or_none(candidate)
            if service and service not in services:
                services.append(service)

        self.suggested_services = services[:8]
        return self