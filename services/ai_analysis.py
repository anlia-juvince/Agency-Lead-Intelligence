
import json

from anthropic import Anthropic
from pydantic import ValidationError

from models.analysis import LeadAnalysis


TOOL_NAME = "submit_lead_analysis"

EVIDENCE_TYPES = [
    "Verified",
    "Observed",
    "Inferred",
    "Unknown",
    "Not assessed",
]

PRIORITIES = ["High", "Medium", "Low"]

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


# ---------------------------------------------------------
# ANTHROPIC STRUCTURED OUTPUT SCHEMA
# ---------------------------------------------------------

TOOL_SCHEMA = {
    "type": "object",
    "properties": {
        "business_summary": {"type": "string"},
        "business_category": {"type": ["string", "null"]},
        "target_audience": {
            "type": "array",
            "items": {"type": "string"},
            "maxItems": 8,
        },
        "strengths": {
            "type": "array",
            "items": {"type": "string"},
            "maxItems": 8,
        },
        "detailed_strengths": {
            "type": "array",
            "maxItems": 8,
            "items": {
                "type": "object",
                "properties": {
                    "strength": {"type": "string"},
                    "evidence": {"type": "string"},
                    "source_url": {"type": ["string", "null"]},
                },
                "required": ["strength", "evidence", "source_url"],
                "additionalProperties": False,
            },
        },
        "findings": {
            "type": "array",
            "maxItems": 20,
            "items": {
                "type": "object",
                "properties": {
                    "category": {
                        "type": "string",
                        "enum": FINDING_CATEGORIES,
                    },
                    "issue": {"type": "string"},
                    "evidence": {"type": "string"},
                    "source_url": {"type": ["string", "null"]},
                    "evidence_type": {
                        "type": "string",
                        "enum": EVIDENCE_TYPES,
                    },
                    "business_impact": {"type": "string"},
                    "priority": {
                        "type": "string",
                        "enum": PRIORITIES,
                    },
                    "recommended_action": {"type": "string"},
                    "confidence": {
                        "type": "integer",
                        "minimum": 0,
                        "maximum": 100,
                    },
                    "suggested_kpi": {"type": ["string", "null"]},
                },
                "required": [
                    "category",
                    "issue",
                    "evidence",
                    "source_url",
                    "evidence_type",
                    "business_impact",
                    "priority",
                    "recommended_action",
                    "confidence",
                    "suggested_kpi",
                ],
                "additionalProperties": False,
            },
        },
        "suggested_services": {
            "type": "array",
            "items": {"type": "string"},
            "maxItems": 8,
        },
        "service_recommendations": {
            "type": "array",
            "maxItems": 8,
            "items": {
                "type": "object",
                "properties": {
                    "service": {"type": "string"},
                    "reason": {"type": "string"},
                    "related_findings": {
                        "type": "array",
                        "items": {"type": "string"},
                        "maxItems": 5,
                    },
                    "expected_benefit": {"type": "string"},
                },
                "required": [
                    "service",
                    "reason",
                    "related_findings",
                    "expected_benefit",
                ],
                "additionalProperties": False,
            },
        },
        "outreach_angle": {"type": "string"},
        "evidence_limitations": {
            "type": "array",
            "items": {"type": "string"},
            "maxItems": 12,
        },
        "data_gaps": {
            "type": "array",
            "items": {"type": "string"},
            "maxItems": 12,
        },
        "competitor_observations": {
            "type": "array",
            "maxItems": 8,
            "items": {
                "type": "object",
                "properties": {
                    "competitor_name": {"type": "string"},
                    "observation": {"type": "string"},
                    "source_url": {"type": ["string", "null"]},
                    "evidence_type": {
                        "type": "string",
                        "enum": EVIDENCE_TYPES,
                    },
                },
                "required": [
                    "competitor_name",
                    "observation",
                    "source_url",
                    "evidence_type",
                ],
                "additionalProperties": False,
            },
        },
        "growth_roadmap": {
            "type": "object",
            "properties": {
                "days_30": {
                    "type": "array",
                    "maxItems": 6,
                    "items": {
                        "type": "object",
                        "properties": {
                            "action": {"type": "string"},
                            "objective": {"type": "string"},
                            "suggested_kpi": {"type": ["string", "null"]},
                        },
                        "required": [
                            "action",
                            "objective",
                            "suggested_kpi",
                        ],
                        "additionalProperties": False,
                    },
                },
                "days_60": {
                    "type": "array",
                    "maxItems": 6,
                    "items": {
                        "type": "object",
                        "properties": {
                            "action": {"type": "string"},
                            "objective": {"type": "string"},
                            "suggested_kpi": {"type": ["string", "null"]},
                        },
                        "required": [
                            "action",
                            "objective",
                            "suggested_kpi",
                        ],
                        "additionalProperties": False,
                    },
                },
                "days_90": {
                    "type": "array",
                    "maxItems": 6,
                    "items": {
                        "type": "object",
                        "properties": {
                            "action": {"type": "string"},
                            "objective": {"type": "string"},
                            "suggested_kpi": {"type": ["string", "null"]},
                        },
                        "required": [
                            "action",
                            "objective",
                            "suggested_kpi",
                        ],
                        "additionalProperties": False,
                    },
                },
            },
            "required": ["days_30", "days_60", "days_90"],
            "additionalProperties": False,
        },
        "overall_recommendation": {"type": "string"},
    },
    "required": [
        "business_summary",
        "business_category",
        "target_audience",
        "strengths",
        "detailed_strengths",
        "findings",
        "suggested_services",
        "service_recommendations",
        "outreach_angle",
        "evidence_limitations",
        "data_gaps",
        "competitor_observations",
        "growth_roadmap",
        "overall_recommendation",
    ],
    "additionalProperties": False,
}


# ---------------------------------------------------------
# CUSTOM ERROR
# ---------------------------------------------------------

class AIAnalysisError(RuntimeError):
    pass


# ---------------------------------------------------------
# SYSTEM PROMPT
# ---------------------------------------------------------

SYSTEM_PROMPT = """
You are an experienced digital marketing analyst working for a
digital marketing agency.

Evaluate local businesses and identify genuine, evidence-supported
opportunities for SEO, AEO, content marketing, social media,
reputation management and performance marketing.

Return your result using the submit_lead_analysis tool.

Be analytical, specific, realistic and evidence-driven.
Avoid generic marketing advice.

EVIDENCE RULES:

1. Use only supplied business information, website audit and
   social discovery information.

2. Never invent:
   - Website problems
   - SEO rankings or website traffic
   - Social media followers or engagement
   - Revenue or advertising budget
   - Customer behaviour
   - Competitor performance
   - Marketing results

3. Distinguish clearly:
   - Verified: directly confirmed by supplied evidence.
   - Observed: visible in supplied information.
   - Inferred: reasonable possibility, not confirmed.
   - Unknown: information unavailable.
   - Not assessed: information was not checked.

4. Missing information is not automatically a negative finding.

5. If evidence is unavailable, explain what needs to be checked.

6. Never guarantee rankings, leads, sales or revenue.

WEBSITE AUDIT RULES:

If audit_status is "success":
- Analyze only information actually collected.
- Identify relevant technical SEO, on-page SEO, content,
  conversion and trust improvements.
- Use actual audit evidence.

If audit_status is "dns_error":
- State that the domain could not be resolved during the audit.
- Do not claim that the website is permanently broken or expired.
- Recommend verifying the website address.

If audit_status is "timeout":
- State that the website did not respond within the allowed time.
- Do not assume permanent unavailability.

If audit_status is "connection_error":
- State that a connection could not be established.
- Do not automatically blame the website.

If audit_status is "http_error":
- Use the supplied HTTP status code.
- Do not make unsupported claims.

If audit_status is "invalid_url":
- Explain that the supplied URL needs verification.

If audit_status is "not_provided":
- State that no website URL was supplied.
- Do not claim that the business has no website.

If audit_status is "non_html":
- Explain that the response was not an HTML homepage.
- Do not make claims about content that was not inspected.

SOCIAL MEDIA RULES:

- Use only supplied social discovery results.
- A link found on a website is not proof of profile ownership.
- Do not invent account names, followers, engagement or activity.
- A missing profile does not prove that the business has no
  social media presence.
- Distinguish between a discovered link and verified ownership.
- If social discovery was not performed, say it was not assessed.

FINDINGS:

- Include useful findings, not minor observations.
- Every finding must contain specific evidence.
- Explain potential business impact.
- Give a practical recommended action.
- Assign High, Medium or Low priority realistically.
- Do not assign High priority merely because a website could
  not be accessed.
- Confidence must reflect evidence quality.
- Do not repeat the same issue across categories.

STRENGTHS:

- Include genuine positive signals.
- Support detailed strengths with evidence.
- Do not invent strengths.
- Return no more than 8.

SERVICE RECOMMENDATIONS:

Consider:
- SEO
- AEO (Answer Engine Optimization)
- Performance marketing
- Content marketing
- Social media marketing
- Website and conversion optimization
- Local SEO
- Reputation management

Recommend only services supported by evidence.
Explain why each service is relevant.
Do not recommend every service automatically.

COMPETITOR OBSERVATIONS:

Only include competitor observations if competitor evidence
is actually supplied. Otherwise return an empty list.

GROWTH ROADMAP:

Create a practical 30/60/90-day roadmap.

30 days: verification, foundational fixes and quick wins.
60 days: implementation and content improvements.
90 days: optimization and performance measurement.

Make each action relevant to supplied evidence.
Do not promise specific results.
Use measurable KPIs where appropriate.
Do not invent current KPI values.

OUTREACH:

Suggest a professional, personalized outreach angle.
Focus on a genuine opportunity.
Do not accuse the business of having a broken website.
Do not make unsupported claims.
Make the approach helpful rather than aggressive.

FINAL RECOMMENDATION:

Explain whether the business appears worth further agency
research based on the available evidence.
Mention important uncertainties.

Return every field in the specified structure.
For unavailable information, use empty arrays, null values or
clear evidence limitations rather than inventing details.
"""


# ---------------------------------------------------------
# ANALYZE LEAD
# ---------------------------------------------------------

def analyze_lead(
    api_key: str,
    model: str,
    business: dict,
    audit: dict,
    social: dict | None = None,
) -> LeadAnalysis:

    if not api_key:
        raise AIAnalysisError("Anthropic API key is missing.")

    if not model:
        raise AIAnalysisError("Claude model name is missing.")

    if not isinstance(business, dict):
        raise AIAnalysisError(
            "Business information must be a dictionary."
        )

    if not isinstance(audit, dict):
        raise AIAnalysisError(
            "Website audit information must be a dictionary."
        )

    if social is not None and not isinstance(social, dict):
        raise AIAnalysisError(
            "Social discovery information must be a dictionary."
        )

    prompt_data = {
        "business": business,
        "website_audit": audit,
        "social_discovery": social if social is not None else {
            "discovery_status": "not_assessed",
            "message": "Social media discovery was not supplied.",
        },
    }

    try:
        client = Anthropic(api_key=api_key)

        response = client.messages.create(
            model=model,
            max_tokens=5000,
            system=SYSTEM_PROMPT,
            tools=[
                {
                    "name": TOOL_NAME,
                    "description": (
                        "Return a detailed, evidence-based digital "
                        "marketing lead analysis with findings, "
                        "recommendations and a 30/60/90-day roadmap."
                    ),
                    "input_schema": TOOL_SCHEMA,
                }
            ],
            # FIX: Use auto because this model does not support
            # forced tool selection.
            tool_choice={"type": "auto"},
            messages=[
                {
                    "role": "user",
                    "content": (
                        "Analyze the following business using only "
                        "the supplied evidence.\n\n"
                        + json.dumps(
                            prompt_data,
                            ensure_ascii=False,
                            default=str,
                        )
                    ),
                }
            ],
        )

        # Find the structured tool response.
        tool_block = next(
            (
                block
                for block in response.content
                if block.type == "tool_use"
                and block.name == TOOL_NAME
            ),
            None,
        )

        if tool_block is None:
            text_blocks = [
                block.text
                for block in response.content
                if getattr(block, "type", None) == "text"
            ]

            detail = "\n".join(text_blocks).strip()

            raise AIAnalysisError(
                "Claude did not return the expected structured "
                "analysis. "
                + (f"Response: {detail[:1000]}" if detail else "")
            )

        analysis_data = tool_block.input

        if not isinstance(analysis_data, dict):
            raise AIAnalysisError(
                "Claude returned an invalid analysis format."
            )

        return LeadAnalysis.model_validate(analysis_data)

    except ValidationError as exc:
        raise AIAnalysisError(
            "Claude returned data that failed validation: "
            + str(exc)
        ) from exc

    except AIAnalysisError:
        raise

    except Exception as exc:
        raise AIAnalysisError(
            f"Claude API request failed: {exc}"
        ) from exc
