import json
from typing import Any

from anthropic import Anthropic
from pydantic import ValidationError

from models.analysis import (
    LeadAnalysis,
    AUDIT_AREAS,
)


# =========================================================
# 1. CONFIGURATION
# =========================================================

TOOL_NAME = "submit_lead_analysis"

EVIDENCE_TYPES = [
    "Verified",
    "Observed",
    "Inferred",
    "Unknown",
    "Not assessed",
]

PRIORITIES = [
    "High",
    "Medium",
    "Low",
]

AUDIT_PRIORITIES = [
    "High",
    "Medium",
    "Low",
    "Not assessed",
]

AUDIT_STATUSES = [
    "Meets best practice",
    "Needs improvement",
    "Needs review",
    "Not assessed",
]

INDUSTRY_AUDIT_STATUSES = [
    "Not assessed",
    "Partially assessed",
    "Assessed",
]

EVIDENCE_SUFFICIENCY = [
    "sufficient",
    "partial",
    "insufficient",
]

AGENCY_SERVICES = [
    "SEO",
    "AEO",
    "Performance marketing",
]

FINDING_CATEGORIES = [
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

_UNSUPPORTED_STRICT_KEYS = {
    "maxItems", "minItems",
    "maxLength", "minLength",
    "minimum", "maximum",
    "exclusiveMinimum", "exclusiveMaximum",
    "multipleOf", "pattern", "uniqueItems",
    "maxProperties", "minProperties",
}


# =========================================================
# 2. JSON SCHEMA HELPERS
# =========================================================

def _string(maximum=None, minimum=None):
    schema = {"type": "string"}
    if maximum is not None:
        schema["maxLength"] = maximum
    if minimum is not None:
        schema["minLength"] = minimum
    return schema


def _nullable_string(maximum=None):
    schema = {"type": ["string", "null"]}
    if maximum is not None:
        schema["maxLength"] = maximum
    return schema


def _array(item_schema, maximum=None):
    schema = {"type": "array", "items": item_schema}
    if maximum is not None:
        schema["maxItems"] = maximum
    return schema


def _object(properties, required):
    return {
        "type": "object",
        "properties": properties,
        "required": required,
        "additionalProperties": False,
    }


def _enum(values):
    return {"type": "string", "enum": values}


def _nullable_enum(values):
    return {"type": ["string", "null"], "enum": values + [None]}


def _integer(minimum=None, maximum=None):
    schema = {"type": "integer"}
    if minimum is not None:
        schema["minimum"] = minimum
    if maximum is not None:
        schema["maximum"] = maximum
    return schema


def _sanitize_schema_for_anthropic(schema):
    if isinstance(schema, dict):
        return {
            k: _sanitize_schema_for_anthropic(v)
            for k, v in schema.items()
            if k not in _UNSUPPORTED_STRICT_KEYS
        }
    if isinstance(schema, list):
        return [_sanitize_schema_for_anthropic(item) for item in schema]
    return schema


# =========================================================
# 3. STRENGTH SCHEMA
# =========================================================

STRENGTH_SCHEMA = _object(
    {
        "strength": _string(300, 3),
        "evidence": _string(500, 3),
        "source_url": _nullable_string(1000),
        "evidence_type": _enum(EVIDENCE_TYPES),
    },
    ["strength", "evidence", "source_url", "evidence_type"],
)


# =========================================================
# 4. BUSINESS FINDING SCHEMA
# =========================================================

FINDING_SCHEMA = _object(
    {
        "category": _enum(FINDING_CATEGORIES),
        "issue": _string(300, 3),
        "evidence": _string(700, 3),
        "source_url": _nullable_string(1000),
        "evidence_type": _enum(EVIDENCE_TYPES),
        "business_impact": _string(500),
        "priority": _enum(PRIORITIES),
        "recommended_action": _string(700, 3),
        "agency_service": _nullable_enum(AGENCY_SERVICES),
        "confidence": _integer(0, 100),
        "suggested_kpi": _nullable_string(300),
    },
    [
        "category", "issue", "evidence", "source_url", "evidence_type",
        "business_impact", "priority", "recommended_action",
        "agency_service", "confidence", "suggested_kpi",
    ],
)


# =========================================================
# 5. INDUSTRY AUDIT FINDING SCHEMA
# =========================================================

INDUSTRY_FINDING_SCHEMA = _object(
    {
        "area": _string(150, 2),
        "best_practice": _string(600, 3),
        "actual_status": _string(600, 3),
        "evidence": _string(700),
        "evidence_type": _enum(EVIDENCE_TYPES),
        "status": _nullable_enum(AUDIT_STATUSES),
        "gap": _string(500),
        "impact": _string(500),
        "priority": _enum(AUDIT_PRIORITIES),
        "recommendation": _string(700, 3),
        "source_url": _nullable_string(1000),
    },
    [
        "area", "best_practice", "actual_status", "evidence",
        "evidence_type", "status", "gap", "impact", "priority",
        "recommendation", "source_url",
    ],
)


# =========================================================
# 6. INDUSTRY AUDIT SCHEMA
# =========================================================

INDUSTRY_AUDIT_SCHEMA = _object(
    {
        "industry": _nullable_string(150),
        "audit_status": _enum(INDUSTRY_AUDIT_STATUSES),
        "findings": _array(INDUSTRY_FINDING_SCHEMA, 20),
        "limitations": _array(_string(500), 12),
    },
    ["industry", "audit_status", "findings", "limitations"],
)


# =========================================================
# 7. SERVICE RECOMMENDATION SCHEMA
# =========================================================

SERVICE_SCHEMA = _object(
    {
        "service": _enum(AGENCY_SERVICES),
        "reason": _string(500, 5),
        "related_findings": _array(_string(300), 5),
        "expected_benefit": _string(400),
    },
    ["service", "reason", "related_findings", "expected_benefit"],
)


# =========================================================
# 8. LEGACY COMPATIBILITY SCHEMAS
# =========================================================

COMPETITOR_OBSERVATION_SCHEMA = _object(
    {
        "competitor_name": _string(200, 2),
        "observation": _string(500, 3),
        "source_url": _nullable_string(1000),
        "evidence_type": _enum(EVIDENCE_TYPES),
    },
    ["competitor_name", "observation", "source_url", "evidence_type"],
)

COMPARISON_INSIGHTS_SCHEMA = _object(
    {
        "where_selected_business_performs_well": _array(_string(500), 8),
        "where_top_business_performs_better": _array(_string(500), 8),
        "improvements_to_learn_from": _array(_string(500), 8),
        "online_presence_opportunities": _array(_string(500), 8),
    },
    [
        "where_selected_business_performs_well",
        "where_top_business_performs_better",
        "improvements_to_learn_from",
        "online_presence_opportunities",
    ],
)


# =========================================================
# 9. COMPLETE ANALYSIS TOOL SCHEMA
# =========================================================

TOOL_SCHEMA = _object(
    {
        "evidence_sufficiency": _enum(EVIDENCE_SUFFICIENCY),
        "blocking_gaps": _array(_string(300, 3), 12),
        "business_summary": _string(1500, 10),
        "business_category": _nullable_string(200),
        "target_audience": _array(_string(300), 8),
        "strengths": _array(_string(300), 8),
        "detailed_strengths": _array(STRENGTH_SCHEMA, 8),
        "findings": _array(FINDING_SCHEMA, 20),
        "industry_audit": INDUSTRY_AUDIT_SCHEMA,
        "competitor_observations": _array(COMPETITOR_OBSERVATION_SCHEMA, 8),
        "comparison_insights": COMPARISON_INSIGHTS_SCHEMA,
        "suggested_services": _array(_enum(AGENCY_SERVICES), 8),
        "service_recommendations": _array(SERVICE_SCHEMA, 8),
        "outreach_angle": _string(600, 5),
        "overall_recommendation": _string(1000),
        "evidence_limitations": _array(_string(500), 12),
        "data_gaps": _array(_string(500), 12),
    },
    [
        "evidence_sufficiency",
        "blocking_gaps",
        "business_summary",
        "business_category",
        "target_audience",
        "strengths",
        "detailed_strengths",
        "findings",
        "industry_audit",
        "competitor_observations",
        "comparison_insights",
        "suggested_services",
        "service_recommendations",
        "outreach_angle",
        "overall_recommendation",
        "evidence_limitations",
        "data_gaps",
    ],
)

SANITIZED_TOOL_SCHEMA = _sanitize_schema_for_anthropic(TOOL_SCHEMA)


# =========================================================
# 10. CUSTOM ERROR
# =========================================================

class AIAnalysisError(RuntimeError):
    """Raised when AI business analysis fails."""


# =========================================================
# 11. SYSTEM PROMPT
# =========================================================

SYSTEM_PROMPT = """
You are a professional business intelligence analyst
working for a digital marketing agency.

Your task is to analyse REAL businesses using the
research supplied by the application.

The objective is factual business intelligence,
not generic marketing content.

The application supports ALL industries and business
categories. Never assume a business is a gym,
restaurant, salon, or any fixed category.

==================================================
1. SOURCE-BASED ANALYSIS
==================================================

Use only information present in the supplied research.
Sources are separated into:

1. GOOGLE PLACES DATA
2. WEBSITE RESEARCH
3. WEBSITE AUDIT
4. SOCIAL MEDIA DISCOVERY

Keep these sources separate. Never invent business
facilities, products, customers, revenue, budget,
traffic, rankings, followers, engagement, conversion
rates, advertising results, opening hours or customer
behaviour.

==================================================
2. GOOGLE PLACES DATA
==================================================

Use supplied values accurately (rating, review count,
website URL, phone, hours). An empty API field does
NOT prove that the live profile lacks that information.

==================================================
3. EVIDENCE CLASSIFICATION
==================================================

Use these exact evidence types:
Verified, Observed, Inferred, Unknown, Not assessed.

==================================================
4. EVIDENCE SUFFICIENCY (REQUIRED FIELD)
==================================================

You MUST set evidence_sufficiency to one of:

- "sufficient":
    The website was inspected AND social discovery
    completed AND Google Places returned contact info.
    You may populate findings for all factors.

- "partial":
    Some evidence sources succeeded and others failed
    (e.g. website inspected but social not assessed,
    or Google Places data only). Populate findings
    for the sources that did succeed and list the
    missing sources in blocking_gaps.

- "insufficient":
    The website audit failed or returned no data,
    social discovery did not run, and only basic
    Google Places listing data is available. You
    MUST still return:
      - a non-empty business_summary describing
        only the Google Places facts
      - a non-empty outreach_angle based on the
        available facts
      - at least one blocking_gap explaining what
        is missing
    Do NOT leave business_summary empty and do NOT
    return empty findings with no explanation.

blocking_gaps MUST be a non-empty list of short
strings whenever evidence_sufficiency is "partial"
or "insufficient". Each string names one specific
missing evidence item (e.g. "Website audit could not
complete — website cannot be assessed").

==================================================
5. BUSINESS SUMMARY (ALWAYS REQUIRED)
==================================================

Even when evidence is limited, write a factual
summary using:
- Business name
- Primary category and other categories
- Address
- Rating and review count (if supplied)
- Phone, website, opening hours (if supplied)
- Any website or social evidence that WAS collected

If the website audit failed, say so explicitly in
the summary. Do not invent content.

==================================================
6. BUSINESS STRENGTHS
==================================================

Include only strengths supported by evidence.
Do not create eight strengths just to fill the list.

==================================================
7. WEBSITE AUDIT
==================================================

Use only checks actually returned by the auditor.
If fetch_success is not True: mark all website
and SEO areas as Not assessed. Never claim the
website has missing title, headings or SEO
problems from a failed request.

==================================================
8. SOCIAL MEDIA DISCOVERY
==================================================

Understand these statuses:

success: website inspection completed; not every
platform was independently searched.

found_but_not_verified: URL found on website;
ownership and activity not verified.

not_found: no link on inspected pages; does not
prove no accounts exist.

could_not_access: website-based discovery could not
run; does not prove absence.

not_started / error: discovery did not complete.

Do not invent followers, likes, engagement, posting
frequency, or content performance.

==================================================
9. INDUSTRY BEST-PRACTICE AUDIT
==================================================

Return all ten areas using these canonical names:

1. Google Business Profile completeness.
2. Website quality.
3. SEO.
4. Local SEO.
5. AEO readiness.
6. Content quality.
7. Mobile friendliness.
8. Social media presence.
9. Online reputation and reviews.
10. Customer enquiry and conversion process.

Use these statuses: "Meets best practice",
"Needs improvement", "Needs review", "Not assessed".

Unknown / Not assessed evidence:
  status = "Not assessed", priority = "Not assessed",
  gap = "Not assessed."

Inferred evidence:
  status = "Needs review".

Never mark an area as meeting best practice merely
because no problem was detected.

==================================================
10. BUSINESS FINDINGS
==================================================

Create findings ONLY for real, supported opportunities.
Every finding must contain: category, issue, evidence,
source_url, evidence_type, business_impact, priority,
recommended_action, agency_service, confidence,
suggested_kpi.

Do NOT create findings to fill the list. If evidence
is insufficient, say so in blocking_gaps and return
an empty findings list (use [] — NOT an empty string "")
— but ONLY after you have also filled
evidence_sufficiency = "insufficient" and a non-empty
business_summary + blocking_gaps.

==================================================
11. AGENCY SERVICES
==================================================

Agency offers exactly three services:
SEO, AEO, Performance marketing.

Recommend a service ONLY when supplied evidence
supports a genuine opportunity. Each reason <= 500
characters. Do not promise guaranteed results.
If no service is supported, return suggested_services = []
and service_recommendations = [] (use [] — NOT "").

==================================================
12. COMPETITOR RESEARCH
==================================================

Do not perform competitor research. Return:
competitor_observations = []
Every comparison_insights array = []

==================================================
13. OUTREACH ANGLE (ALWAYS REQUIRED)
==================================================

Provide one concise factual outreach angle based on
an actual observation in the supplied data. Even when
evidence is insufficient, base the outreach angle on
the Google Places facts (e.g. rating, services listed,
contact details) and on what the operator should
verify manually first.

==================================================
14. LIMITATIONS AND DATA GAPS
==================================================

List unavailable information. Distinguish between
"Not returned by API", "Not supplied", "Not verified",
"Not accessible", "Not assessed".

==================================================
15. FINAL RECOMMENDATION
==================================================

Summarise the strongest supported opportunity, which
agency service is relevant, what further research is
necessary, and what cannot yet be concluded.

==================================================
16. TOOL USAGE (STRICT) & ARRAY TYPES
==================================================

You MUST always respond by calling the
submit_lead_analysis tool with the complete structured
result. Never reply in plain text only.

ARRAY FIELDS MUST ALWAYS BE JSON ARRAYS ([]), NEVER
EMPTY STRINGS ("") AND NEVER NULL. This includes:
- blocking_gaps
- target_audience
- strengths
- detailed_strengths
- findings
- competitor_observations
- suggested_services
- service_recommendations
- evidence_limitations
- data_gaps
- industry_audit.findings
- industry_audit.limitations

If there are no items for an array, send []. Do not
send "" or null for any array field.
"""


# =========================================================
# 12. INPUT NORMALIZATION
# =========================================================

def _normalize_input(data: Any, field_name: str) -> dict:
    if data is None:
        return {}
    if isinstance(data, dict):
        return data
    if hasattr(data, "model_dump"):
        try:
            return data.model_dump(mode="json")
        except Exception as exc:
            raise AIAnalysisError(
                f"Could not serialize {field_name}: {exc}"
            ) from exc
    if hasattr(data, "dict"):
        try:
            return data.dict()
        except Exception as exc:
            raise AIAnalysisError(
                f"Could not serialize {field_name}: {exc}"
            ) from exc
    raise AIAnalysisError(
        f"{field_name} must be a dictionary or Pydantic model."
    )


# =========================================================
# 13. SAFE JSON SERIALIZATION
# =========================================================

def _json_safe(data: Any) -> str:
    try:
        return json.dumps(data, ensure_ascii=False, default=str)
    except (TypeError, ValueError) as exc:
        raise AIAnalysisError(
            f"Could not prepare research data: {exc}"
        ) from exc


# =========================================================
# 14. GOOGLE EVIDENCE PREPARATION
# =========================================================

def _value_is_available(value):
    if value is None:
        return False
    if isinstance(value, str):
        return bool(value.strip())
    if isinstance(value, (list, dict)):
        return bool(value)
    return True


def _prepare_google_evidence(business):
    known_fields = [
        "place_id", "name", "address", "short_address",
        "primary_type", "primary_type_display_name", "business_types",
        "rating", "user_rating_count", "reviews", "reviews_data_status",
        "website", "phone", "international_phone",
        "google_maps_uri", "google_maps_directions_uri",
        "business_status", "opening_hours", "current_opening_hours",
        "utc_offset_minutes", "editorial_summary", "editorial_summary_status",
        "price_level", "photos", "photos_status", "photo_count",
        "accessibility_options", "payment_options", "parking_options",
        "amenities", "latitude", "longitude", "google_attributions",
        "data_source", "data_status",
    ]

    returned = {}
    unavailable = []

    for field in known_fields:
        if field not in business:
            unavailable.append(field)
            continue
        value = business[field]
        if _value_is_available(value):
            returned[field] = value
        else:
            unavailable.append(field)

    for status_field in (
        "photos_status", "reviews_data_status", "editorial_summary_status",
    ):
        status_value = business.get(status_field)
        if status_value:
            returned[status_field] = status_value

    review_count = business.get("user_rating_count")
    review_records = business.get("reviews")

    if (
        isinstance(review_count, (int, float))
        and review_count > 0
        and not review_records
    ):
        review_interpretation = (
            "A Google rating count was supplied, but review text "
            "records were not included in this response. "
            "Do not claim that the business has no reviews."
        )
    elif review_records:
        review_interpretation = (
            "Review records were supplied. Use only the actual "
            "returned review information."
        )
    else:
        review_interpretation = (
            "Review information is not sufficiently available "
            "to conclude whether reviews exist."
        )

    return {
        "returned_google_information": returned,
        "unavailable_fields": unavailable,
        "review_interpretation": review_interpretation,
        "interpretation_rule": (
            "Unavailable fields mean information was not included "
            "in the supplied API data. They do not prove that the "
            "live Google Business Profile lacks that information."
        ),
    }


# =========================================================
# 15. SOCIAL EVIDENCE PREPARATION
# =========================================================

def _prepare_social_evidence(social_data):
    if not social_data:
        return {
            "discovery_status": "not_started",
            "assessment": "Not assessed",
            "profiles": {},
            "interpretation": (
                "Social media discovery data was not supplied. "
                "Social media presence is Not assessed."
            ),
        }

    discovery_status = social_data.get("discovery_status", "unknown")
    profiles = social_data.get("profiles", {})
    if not isinstance(profiles, dict):
        profiles = {}

    prepared_profiles = {}
    for platform, profile in profiles.items():
        if not isinstance(profile, dict):
            continue
        status = profile.get("status", "unknown")
        prepared_profiles[platform] = {
            "url": profile.get("url"),
            "urls": profile.get("urls", []),
            "status": status,
            "source": profile.get("source"),
            "sources": profile.get("sources", []),
            "verification": profile.get("verification"),
            "evidence": profile.get("evidence"),
        }

    found_count = sum(
        1 for profile in prepared_profiles.values() if profile.get("url")
    )

    if discovery_status == "not_started":
        interpretation = (
            "Discovery was not performed. Social media presence is Not assessed."
        )
    elif discovery_status == "could_not_access":
        interpretation = (
            "The supplied business website could not be inspected. "
            "Website-based social discovery was not possible. This does "
            "not mean the business has no social media accounts."
        )
    elif discovery_status == "error":
        interpretation = (
            "Social discovery encountered an error. Social media presence "
            "cannot be concluded from this result."
        )
    elif discovery_status == "success" and found_count == 0:
        interpretation = (
            "The inspected website pages did not contain discoverable "
            "social profile links. This does not prove that the business "
            "has no social media accounts."
        )
    elif found_count > 0:
        interpretation = (
            "One or more public social profile URLs were found on the "
            "inspected business website or its metadata. Ownership and "
            "account activity have not been independently verified."
        )
    else:
        interpretation = (
            "The social discovery result is inconclusive. Do not assume "
            "that social media accounts are present or absent."
        )

    return {
        "discovery_status": discovery_status,
        "profiles_found": found_count,
        "profiles": prepared_profiles,
        "pages_inspected": social_data.get("pages_inspected", []),
        "pages_inspected_count": social_data.get("pages_inspected_count", 0),
        "warnings": social_data.get("warnings", []),
        "discovery_limitations": social_data.get("discovery_limitations", []),
        "verification_summary": social_data.get("verification_summary", {}),
        "assessment": "Observed" if found_count > 0 else "Not assessed",
        "interpretation": interpretation,
    }


# =========================================================
# 16. WEBSITE AUDIT EVIDENCE PREPARATION
# =========================================================

def _prepare_website_audit(audit_data):
    if not audit_data:
        return {
            "audit_status": "Not assessed",
            "fetch_success": False,
            "data": {},
            "interpretation": (
                "No website audit information was supplied. "
                "Website quality and SEO are Not assessed."
            ),
        }

    fetch_success = audit_data.get("fetch_success") is True

    if not fetch_success:
        error_message = (
            audit_data.get("user_message")
            or audit_data.get("error")
            or audit_data.get("technical_error")
            or audit_data.get("audit_status")
            or "The website could not be inspected."
        )

        return {
            "audit_status": "Could not complete",
            "fetch_success": False,
            "audit_error_type": audit_data.get("error_type"),
            "audit_status_raw": audit_data.get("audit_status"),
            "message": error_message,
            "data": {
                "url": audit_data.get("url"),
                "http_status": audit_data.get("http_status"),
            },
            "interpretation": (
                "The automated website audit did not complete successfully "
                f"({error_message}). Do NOT infer missing website elements, "
                "SEO problems, or poor performance from this failed request. "
                "All website, SEO, AEO, mobile, content and conversion "
                "audit areas must be marked Not assessed."
            ),
        }

    return {
        "audit_status": "Completed",
        "fetch_success": True,
        "data": audit_data,
        "interpretation": (
            "The website homepage was successfully inspected. Use only "
            "the checks and fields actually returned. Missing audit "
            "fields are not automatically confirmed website problems."
        ),
    }


# =========================================================
# 17. WEBSITE RESEARCH EVIDENCE
# =========================================================

def _prepare_website_research(research_data):
    if not research_data:
        return {
            "status": "Not supplied",
            "data": {},
            "interpretation": (
                "No separate website research was supplied. "
                "Do not invent additional website information."
            ),
        }
    return {
        "status": "Data supplied",
        "data": research_data,
        "interpretation": (
            "Use only the actual information contained in the supplied "
            "website research. Do not assume that every claim has been "
            "independently verified."
        ),
    }


# =========================================================
# 18. COMBINED SOURCE EVIDENCE
# =========================================================

def _prepare_source_evidence(
    business_data, audit_data, social_data, website_research_data,
):
    return {
        "google_places": _prepare_google_evidence(business_data),
        "website_research": _prepare_website_research(website_research_data),
        "website_audit": _prepare_website_audit(audit_data),
        "social_discovery": _prepare_social_evidence(social_data),
    }


# =========================================================
# 19. RESPONSE EXTRACTION
# =========================================================

def _extract_tool_input(response):
    content = getattr(response, "content", None) or []

    for block in content:
        if (
            getattr(block, "type", None) == "tool_use"
            and getattr(block, "name", None) == TOOL_NAME
        ):
            tool_input = getattr(block, "input", None)
            if isinstance(tool_input, dict):
                return tool_input
            raise AIAnalysisError(
                "Claude returned an invalid structured analysis."
            )

    text_blocks = [
        block.text
        for block in content
        if getattr(block, "type", None) == "text"
        and getattr(block, "text", None)
    ]
    detail = "\n".join(text_blocks).strip()

    message = "Claude did not return the expected structured analysis."
    if detail:
        message += f" Response: {detail[:1200]}"

    stop_reason = getattr(response, "stop_reason", None)
    if stop_reason:
        message += f" Stop reason: {stop_reason}."

    raise AIAnalysisError(message)


# =========================================================
# 20. RESPONSE SANITIZATION  (FIXES "" -> [] / {} ERRORS)
# =========================================================

_LIST_FIELDS = [
    "blocking_gaps",
    "target_audience",
    "strengths",
    "detailed_strengths",
    "findings",
    "competitor_observations",
    "suggested_services",
    "service_recommendations",
    "evidence_limitations",
    "data_gaps",
]

_DICT_FIELDS = [
    "industry_audit",
    "comparison_insights",
]


def _sanitize_analysis_data(data):
    """
    Coerce Claude's occasional empty-string values into the
    correct container types so Pydantic does not reject them.
    """
    if not isinstance(data, dict):
        return {}

    data = dict(data)

    # List fields: "" / None / single string -> []
    for key in _LIST_FIELDS:
        if key in data:
            value = data[key]
            if value is None or value == "":
                data[key] = []
            elif isinstance(value, str):
                data[key] = [value] if value.strip() else []
            elif not isinstance(value, list):
                data[key] = [value]

    # Dict fields: "" / None / [] -> {}
    for key in _DICT_FIELDS:
        if key in data:
            value = data[key]
            if value is None or value == "" or value == []:
                data[key] = {}

    # industry_audit inner fields
    ia = data.get("industry_audit")
    if isinstance(ia, dict):
        ia = dict(ia)
        for inner_key in ("findings", "limitations"):
            v = ia.get(inner_key)
            if v is None or v == "":
                ia[inner_key] = []
            elif isinstance(v, str):
                ia[inner_key] = [v] if v.strip() else []
            elif not isinstance(v, list):
                ia[inner_key] = [v]
        data["industry_audit"] = ia

    # comparison_insights inner fields
    ci = data.get("comparison_insights")
    if isinstance(ci, dict):
        ci = dict(ci)
        for inner_key in (
            "where_selected_business_performs_well",
            "where_top_business_performs_better",
            "improvements_to_learn_from",
            "online_presence_opportunities",
        ):
            v = ci.get(inner_key)
            if v is None or v == "":
                ci[inner_key] = []
            elif isinstance(v, str):
                ci[inner_key] = [v] if v.strip() else []
            elif not isinstance(v, list):
                ci[inner_key] = [v]
        data["comparison_insights"] = ci

    # string fields that should never be empty when required
    for key in ("evidence_sufficiency", "business_summary", "outreach_angle"):
        if key in data and isinstance(data[key], str):
            data[key] = data[key].strip()

    # Ensure blocking_gaps is populated when sufficiency says it should be
    suff = str(data.get("evidence_sufficiency", "")).lower()
    if suff in ("partial", "insufficient"):
        bg = data.get("blocking_gaps") or []
        if not bg:
            data["blocking_gaps"] = [
                "One or more evidence sources were not available "
                "(website audit or social discovery incomplete)."
            ]

    return data


# =========================================================
# 21. COMPETITOR INFORMATION REMOVAL
# =========================================================

def _remove_competitor_information(data):
    data["competitor_observations"] = []
    data["comparison_insights"] = {
        "where_selected_business_performs_well": [],
        "where_top_business_performs_better": [],
        "improvements_to_learn_from": [],
        "online_presence_opportunities": [],
    }
    return data


# =========================================================
# 22. ANALYSIS VALIDATION
# =========================================================

def _validate_analysis(data):
    data = _sanitize_analysis_data(data)
    data = _remove_competitor_information(data)

    try:
        if hasattr(LeadAnalysis, "model_validate"):
            analysis = LeadAnalysis.model_validate(data)
        else:
            analysis = LeadAnalysis.parse_obj(data)
        return analysis
    except ValidationError as exc:
        raise AIAnalysisError(
            "Claude returned analysis that failed Pydantic validation:\n"
            + str(exc)
        ) from exc


# =========================================================
# 23. USER PROMPT
# =========================================================

def _build_user_prompt(business_name, evidence):
    audit_area_names = "\n".join(
        f"- {area}: {description}"
        for area, description in AUDIT_AREAS.items()
    )

    return f"""
Analyse the following selected business.

BUSINESS:
{business_name}

==================================================
SOURCE DATA
==================================================

{_json_safe(evidence)}

==================================================
ANALYSIS REQUIREMENTS
==================================================

1. Describe the actual selected business using the supplied facts.

2. Use Google Places information only for Google Business Profile
   observations.

3. Use website audit information only for checks actually
   completed. If fetch_success is false, mark ALL website, SEO,
   AEO, mobile, content and conversion audit areas as Not assessed.

4. Use website research only for information actually present.

5. Use social discovery information only for discovered profile
   URLs and their supplied statuses.

6. found_but_not_verified remains unverified. not_found means no
   link on inspected pages — not absence. could_not_access means
   discovery did not run — not absence.

7. Never treat an empty API field as proof that the live profile
   lacks that information.

8. Create only evidence-supported strengths and business findings.

9. Do not invent business services, facilities, website metrics,
   social metrics, rankings, traffic or marketing performance.

10. You MUST set evidence_sufficiency to one of:
    "sufficient", "partial", "insufficient".

11. You MUST return a NON-EMPTY business_summary even when
    evidence_sufficiency is "insufficient".

12. You MUST return a NON-EMPTY outreach_angle even when evidence
    is limited.

13. Include all ten industry audit areas using these exact
    canonical names:

{audit_area_names}

14. For areas without sufficient evidence:
    evidence_type = "Not assessed"
    status = "Not assessed"
    priority = "Not assessed"
    gap = "Not assessed."

15. For inferred evidence: status = "Needs review".

16. Do not mark an area as meeting best practice merely because
    no problem was detected.

17. Do not create findings to fill the list. If evidence is
    insufficient, an empty findings list is acceptable ([]) — but ONLY
    when evidence_sufficiency = "insufficient" and blocking_gaps
    explains what is missing.

18. Do not recommend an agency service without an actual
    evidence-supported opportunity. If none exist, return
    suggested_services = [] and service_recommendations = [].

19. Available agency services: SEO, AEO, Performance marketing.

20. Every service recommendation reason must be <= 500 characters.

21. Do not create competitor observations. Return empty competitor
    fields.

22. If evidence is insufficient, explain that in blocking_gaps
    AND mention it in overall_recommendation.

23. You MUST call the submit_lead_analysis tool with the full
    structured result. Do not reply in plain text only.

24. ALL ARRAY FIELDS MUST BE JSON ARRAYS ([]), NEVER "" AND NEVER null.
    This includes findings, suggested_services, service_recommendations,
    blocking_gaps, target_audience, strengths, detailed_strengths,
    evidence_limitations, data_gaps, competitor_observations,
    industry_audit.findings, and industry_audit.limitations.

Return the complete structured result using the
submit_lead_analysis tool.
"""


# =========================================================
# 24. MAIN ANALYSIS FUNCTION
# =========================================================

def analyze_lead(
    api_key: str,
    model: str,
    business: dict,
    audit: dict,
    social: dict | None = None,
    competitor_data: dict | list | None = None,
    website_research: dict | None = None,
) -> LeadAnalysis:

    if not isinstance(api_key, str) or not api_key.strip():
        raise AIAnalysisError("Anthropic API key is missing.")

    if not isinstance(model, str) or not model.strip():
        raise AIAnalysisError("Claude model name is missing.")

    business_data = _normalize_input(business, "Business information")
    audit_data = _normalize_input(audit, "Website audit information")
    social_data = _normalize_input(social, "Social discovery information")
    website_research_data = _normalize_input(
        website_research, "Website research information"
    )

    business_name = business_data.get("name")
    if not isinstance(business_name, str) or not business_name.strip():
        raise AIAnalysisError(
            "Business name is missing. Cannot analyse an unidentified business."
        )
    business_name = business_name.strip()

    evidence = _prepare_source_evidence(
        business_data=business_data,
        audit_data=audit_data,
        social_data=social_data,
        website_research_data=website_research_data,
    )

    user_prompt = _build_user_prompt(
        business_name=business_name,
        evidence=evidence,
    )

    try:
        client = Anthropic(api_key=api_key.strip())
        response = client.messages.create(
            model=model.strip(),
            max_tokens=8000,
            system=SYSTEM_PROMPT,
            tools=[
                {
                    "name": TOOL_NAME,
                    "description": (
                        "Return factual business intelligence using only "
                        "supplied Google Places, website audit, website "
                        "research and social discovery evidence. "
                        "Include evidence_sufficiency and blocking_gaps. "
                        "Always return a non-empty business_summary and "
                        "outreach_angle even when evidence is limited. "
                        "All array fields must be JSON arrays, never empty "
                        "strings. Do not invent information. Include all ten "
                        "industry audit areas. Mark unsupported areas "
                        "Not assessed. Do not perform competitor research."
                    ),
                    "input_schema": SANITIZED_TOOL_SCHEMA,
                }
            ],
            tool_choice={"type": "auto"},
            messages=[{"role": "user", "content": user_prompt}],
        )
    except Exception as exc:
        raise AIAnalysisError(f"Claude API request failed: {exc}") from exc

    analysis_data = _extract_tool_input(response)
    analysis_data = _sanitize_analysis_data(analysis_data)
    analysis_data = _remove_competitor_information(analysis_data)
    analysis = _validate_analysis(analysis_data)

    return analysis