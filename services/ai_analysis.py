
import json

from anthropic import Anthropic
from pydantic import ValidationError

from models.analysis import LeadAnalysis


TOOL_NAME = "submit_lead_analysis"

TOOL_SCHEMA = {
    "type": "object",
    "properties": {
        "business_summary": {
            "type": "string"
        },
        "strengths": {
            "type": "array",
            "items": {"type": "string"},
            "maxItems": 8,
        },
        "findings": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "category": {
                        "type": "string",
                        "enum": [
                            "SEO",
                            "Content",
                            "Conversion",
                            "Trust",
                            "Technical",
                            "Local visibility",
                        ],
                    },
                    "issue": {"type": "string"},
                    "evidence": {"type": "string"},
                    "priority": {
                        "type": "string",
                        "enum": ["High", "Medium", "Low"],
                    },
                    "recommended_action": {"type": "string"},
                },
                "required": [
                    "category",
                    "issue",
                    "evidence",
                    "priority",
                    "recommended_action",
                ],
            },
        },
        "suggested_services": {
            "type": "array",
            "items": {"type": "string"},
        },
        "outreach_angle": {
            "type": "string"
        },
        "evidence_limitations": {
            "type": "array",
            "items": {"type": "string"},
        },
    },
    "required": [
        "business_summary",
        "strengths",
        "findings",
        "suggested_services",
        "outreach_angle",
        "evidence_limitations",
    ],
}


class AIAnalysisError(RuntimeError):
    pass


def analyze_lead(
    api_key: str,
    model: str,
    business: dict,
    audit: dict,
) -> LeadAnalysis:

    if not api_key:
        raise AIAnalysisError("Anthropic API key is missing.")

    client = Anthropic(api_key=api_key)

    prompt_data = {
        "business": business,
        "website_audit": audit,
    }

    system_prompt = """
You are a careful digital marketing analyst helping an agency
evaluate and prioritize potential business leads.

You MUST use the submit_lead_analysis tool to return your analysis.

IMPORTANT EVIDENCE RULES:

1. Use ONLY the business information and website audit evidence supplied.
2. Never invent website problems, SEO issues, traffic, rankings,
   revenue, customer behavior or business performance.
3. Clearly distinguish confirmed observations from possible issues.
4. Do not describe an unverified issue as a confirmed problem.
5. Do not assume that a business needs a new website simply because
   its existing website could not be accessed.

WEBSITE AUDIT STATUS RULES:

If audit_status is "success":
- Analyze only the website information actually collected.
- Identify possible SEO, content, conversion and technical improvements
  based on the available evidence.

If audit_status is "dns_error":
- State that the domain could not be resolved during the audit.
- Do NOT claim that the website is permanently broken.
- Do NOT claim that the domain is expired or unregistered.
- Do NOT recommend a new website as a confirmed necessity.
- Explain that the website link should be verified.
- Treat website-related marketing opportunities as unverified.

If audit_status is "timeout":
- State that the website did not respond within the allowed time.
- Do not assume that the website is permanently unavailable.

If audit_status is "connection_error":
- State that a connection could not be established.
- Do not assume that the website itself is defective.

If audit_status is "http_error":
- Use the supplied HTTP status code as evidence.
- Do not assume more than the status code establishes.

If audit_status is "invalid_url":
- State that the supplied URL needs verification.

If audit_status is "not_provided":
- State that no website URL was supplied.
- Do not pretend that a website audit was performed.

If audit_status is "non_html":
- Explain that the response was not an HTML homepage.
- Do not make claims about page content that was not inspected.

FINDINGS:

- Include only useful, evidence-supported findings.
- Every finding must explain the evidence behind it.
- Use cautious wording for possible issues.
- Do not create several findings that repeat the same observation.
- Do not automatically assign High priority to website access errors.
- When evidence is insufficient, explain that the issue could not
  be verified instead of presenting it as a confirmed weakness.

STRENGTHS:

- Identify genuine positive signals from the supplied data.
- Do not invent strengths.
- Return no more than 8 strengths.

SUGGESTED SERVICES:

- Recommend services only when supported by the available evidence.
- When website evidence is unavailable, suggest verification first
  rather than automatically recommending website development.

OUTREACH:

- Suggest a professional and helpful outreach angle.
- Do not accuse the business of having a broken website.
- Avoid making claims that have not been verified.

Return all required fields using the specified structure.
"""

    try:
        response = client.messages.create(
            model=model,
            max_tokens=1800,
            system=system_prompt,
            tools=[
                {
                    "name": TOOL_NAME,
                    "description": (
                        "Return the evidence-based structured "
                        "lead analysis."
                    ),
                    "input_schema": TOOL_SCHEMA,
                }
            ],
            tool_choice={"type": "auto"},
            messages=[
                {
                    "role": "user",
                    "content": (
                        "Analyze this business lead using only "
                        "the supplied evidence:\n"
                        + json.dumps(
                            prompt_data,
                            ensure_ascii=False,
                        )
                    ),
                }
            ],
        )

        # Find Claude's structured response.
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
            raise AIAnalysisError(
                "Claude did not return the expected structured result."
            )

        # Get Claude's response.
        analysis_data = tool_block.input

        if not isinstance(analysis_data, dict):
            raise AIAnalysisError(
                "Claude returned an invalid analysis format."
            )

        # Ensure strengths contain a maximum of 8 items.
        strengths = analysis_data.get("strengths", [])

        if isinstance(strengths, list):
            analysis_data["strengths"] = strengths[:8]

        # Validate the corrected response.
        return LeadAnalysis.model_validate(analysis_data)

    except ValidationError as exc:
        raise AIAnalysisError(
            f"Claude returned data that failed validation: {exc}"
        ) from exc

    except AIAnalysisError:
        raise

    except Exception as exc:
        raise AIAnalysisError(
            f"Claude API request failed: {exc}"
        ) from exc
