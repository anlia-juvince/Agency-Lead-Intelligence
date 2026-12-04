import json
from anthropic import Anthropic
from pydantic import ValidationError
from models.analysis import LeadAnalysis


TOOL_NAME = "submit_lead_analysis"
TOOL_SCHEMA = {
    "type": "object",
    "properties": {
        "business_summary": {"type": "string"},
        "strengths": {"type": "array", "items": {"type": "string"}},
        "findings": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "category": {
                        "type": "string",
                        "enum": ["SEO", "Content", "Conversion", "Trust", "Technical", "Local visibility"],
                    },
                    "issue": {"type": "string"},
                    "evidence": {"type": "string"},
                    "priority": {"type": "string", "enum": ["High", "Medium", "Low"]},
                    "recommended_action": {"type": "string"},
                },
                "required": ["category", "issue", "evidence", "priority", "recommended_action"],
            },
        },
        "suggested_services": {"type": "array", "items": {"type": "string"}},
        "outreach_angle": {"type": "string"},
        "evidence_limitations": {"type": "array", "items": {"type": "string"}},
    },
    "required": [
        "business_summary", "strengths", "findings",
        "suggested_services", "outreach_angle", "evidence_limitations",
    ],
}


class AIAnalysisError(RuntimeError):
    pass


def analyze_lead(api_key: str, model: str, business: dict, audit: dict) -> LeadAnalysis:
    if not api_key:
        raise AIAnalysisError("Anthropic API key is missing.")

    client = Anthropic(api_key=api_key)
    prompt_data = {
        "business": business,
        "website_audit": audit,
    }

    system_prompt = """
You MUST call the submit_lead_analysis tool to return your analysis.
Return all required fields using the specified structure.

You are a careful digital-marketing website auditor helping an agency prioritize prospects.
Use ONLY the supplied business and audit data.
Do not invent website issues, traffic, rankings or revenue.
"""

    try:
        response = client.messages.create(
            model=model,
            max_tokens=1800,
            system=system_prompt,
            tools=[{
                "name": TOOL_NAME,
                "description": "Return the validated structured lead analysis.",
                "input_schema": TOOL_SCHEMA,
            }],
            tool_choice={"type": "auto"},
            messages=[{
                "role": "user",
                "content": "Analyze this lead using the supplied evidence:\n" +
                           json.dumps(prompt_data, ensure_ascii=False),
            }],
        )
        tool_block = next(
            (block for block in response.content if block.type == "tool_use"),
            None,
        )
        if tool_block is None:
            raise AIAnalysisError("Claude did not return the expected structured result.")
        return LeadAnalysis.model_validate(tool_block.input)
    except ValidationError as exc:
        raise AIAnalysisError(f"Claude returned data that failed validation: {exc}") from exc
    except AIAnalysisError:
        raise
    except Exception as exc:
        raise AIAnalysisError(f"Claude API request failed: {exc}") from exc
