
import json

from datetime import datetime
from html import escape


# ---------------------------------------------------------
# DATA HELPERS
# ---------------------------------------------------------

def _as_dict(data) -> dict:
    """Convert Pydantic models or dictionaries into dictionaries."""

    if hasattr(data, "model_dump"):
        data = data.model_dump(mode="json")

    return data if isinstance(data, dict) else {}


def _e(value) -> str:
    """Safely escape values before inserting them into HTML."""

    if value is None or value == "":
        value = "Not available"

    return escape(str(value))


def _items(value) -> list:
    """Return a safe list."""

    return value if isinstance(value, list) else []


def _section_list(items, empty_message="No information available."):
    """Generate an HTML list."""

    items = _items(items)

    if not items:
        return f"<p class='muted'>{_e(empty_message)}</p>"

    return "<ul>" + "".join(
        f"<li>{_e(item)}</li>"
        for item in items
    ) + "</ul>"


def _base_html(title: str, body: str) -> str:
    """Create the common HTML report layout."""

    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{_e(title)}</title>

<style>
* {{
    box-sizing: border-box;
}}

body {{
    font-family: Arial, sans-serif;
    line-height: 1.65;
    max-width: 950px;
    margin: 35px auto;
    padding: 0 22px;
    color: #202938;
    background: #ffffff;
}}

h1, h2, h3 {{
    color: #163a5f;
}}

h1 {{
    border-bottom: 3px solid #dbeafe;
    padding-bottom: 12px;
}}

h2 {{
    margin-top: 30px;
    font-size: 21px;
}}

h3 {{
    margin-bottom: 8px;
}}

p {{
    margin: 8px 0;
}}

.muted {{
    color: #64748b;
    font-size: 13px;
}}

.card {{
    border: 1px solid #dbe3ec;
    border-radius: 10px;
    padding: 17px;
    margin: 14px 0;
    background: #ffffff;
}}

.score-grid {{
    display: grid;
    grid-template-columns: repeat(3, 1fr);
    gap: 12px;
    margin: 16px 0;
}}

.score-card {{
    background: #f1f5f9;
    padding: 15px;
    border-radius: 9px;
}}

.score-value {{
    font-size: 25px;
    font-weight: bold;
    color: #163a5f;
}}

.tag {{
    display: inline-block;
    background: #eef4fb;
    border-radius: 5px;
    padding: 3px 8px;
    margin: 3px 5px 3px 0;
    font-size: 12px;
}}

.high {{
    background: #fee2e2;
}}

.medium {{
    background: #fef3c7;
}}

.low {{
    background: #dcfce7;
}}

.roadmap {{
    border-left: 3px solid #bfdbfe;
    padding: 5px 15px;
    margin: 15px 0;
}}

pre {{
    white-space: pre-wrap;
    overflow-wrap: anywhere;
    background: #f8fafc;
    padding: 14px;
    border-radius: 8px;
    font-size: 12px;
}}

a {{
    color: #2563eb;
    overflow-wrap: anywhere;
}}

footer {{
    margin-top: 35px;
    border-top: 1px solid #ddd;
    padding-top: 12px;
    font-size: 12px;
    color: #64748b;
}}

@media (max-width: 600px) {{
    .score-grid {{
        grid-template-columns: 1fr;
    }}

    body {{
        margin: 18px auto;
    }}
}}
</style>
</head>

<body>
{body}

<footer>
Generated {datetime.now().strftime("%Y-%m-%d %H:%M")}
<br>
Findings are based on the supplied public information and
limited automated checks. Verify findings before making decisions.
</footer>

</body>
</html>"""


# ---------------------------------------------------------
# FINDING CARDS
# ---------------------------------------------------------

def _finding_cards(findings: list, internal: bool = False) -> str:
    """Generate finding cards for internal or client reports."""

    findings = _items(findings)

    if not findings:
        return "<p class='muted'>No specific findings were returned.</p>"

    cards = []

    for finding in findings:

        if not isinstance(finding, dict):
            continue

        priority = finding.get("priority", "Not specified")
        priority_class = str(priority).lower()

        card = f"""
        <div class="card">
            <h3>{_e(finding.get('issue'))}</h3>

            <span class="tag">{_e(finding.get('category'))}</span>
            <span class="tag {priority_class}">
                {_e(priority)} priority
            </span>

            <p><b>Evidence:</b> {_e(finding.get('evidence'))}</p>

            <p><b>Recommended action:</b>
                {_e(finding.get('recommended_action'))}
            </p>
        """

        if internal:
            card += f"""
            <p><b>Evidence type:</b>
                {_e(finding.get('evidence_type'))}
            </p>

            <p><b>Confidence:</b>
                {_e(finding.get('confidence'))}/100
            </p>

            <p><b>Business impact:</b>
                {_e(finding.get('business_impact'))}
            </p>

            <p><b>Suggested KPI:</b>
                {_e(finding.get('suggested_kpi'))}
            </p>

            <p><b>Source:</b>
                {_e(finding.get('source_url'))}
            </p>
            """

        cards.append(card + "</div>")

    return "".join(cards) or (
        "<p class='muted'>No valid findings were available.</p>"
    )


# ---------------------------------------------------------
# ROADMAP
# ---------------------------------------------------------

def _roadmap_html(roadmap, internal: bool = False) -> str:
    """Generate a 30/60/90-day growth roadmap."""

    roadmap = _as_dict(roadmap)

    periods = [
        ("First 30 Days", "days_30"),
        ("Next 60 Days", "days_60"),
        ("Next 90 Days", "days_90"),
    ]

    result = []

    for title, key in periods:

        items = _items(roadmap.get(key))

        result.append(f"<div class='roadmap'><h3>{title}</h3>")

        if not items:
            result.append(
                "<p class='muted'>No roadmap actions supplied.</p>"
            )
        else:
            for item in items:

                if not isinstance(item, dict):
                    continue

                result.append(f"""
                <div class="card">
                    <p><b>Action:</b> {_e(item.get('action'))}</p>
                    <p><b>Objective:</b> {_e(item.get('objective'))}</p>
                """)

                if item.get("suggested_kpi"):
                    result.append(
                        f"<p><b>Suggested KPI:</b> "
                        f"{_e(item.get('suggested_kpi'))}</p>"
                    )

                result.append("</div>")

        result.append("</div>")

    return "".join(result)


# ---------------------------------------------------------
# SERVICE RECOMMENDATIONS
# ---------------------------------------------------------

def _service_recommendations_html(analysis: dict) -> str:

    recommendations = _items(
        analysis.get("service_recommendations")
    )

    if not recommendations:
        return _section_list(
            analysis.get("suggested_services"),
            "No specific services were recommended."
        )

    result = []

    for item in recommendations:

        if not isinstance(item, dict):
            continue

        result.append(f"""
        <div class="card">
            <h3>{_e(item.get('service'))}</h3>
            <p><b>Why it is relevant:</b>
                {_e(item.get('reason'))}
            </p>
            <p><b>Expected benefit:</b>
                {_e(item.get('expected_benefit'))}
            </p>
            <p><b>Related findings:</b>
                {_e(", ".join(item.get('related_findings', [])))}
            </p>
        </div>
        """)

    return "".join(result)


# ---------------------------------------------------------
# INTERNAL REPORT
# ---------------------------------------------------------

def generate_internal_report(
    business: dict,
    audit: dict,
    analysis: dict,
    scores: dict,
    social: dict | None = None,
) -> str:
    """
    Generate a detailed internal agency report.

    Includes internal lead scores, evidence, social discovery,
    recommendations and roadmap.
    """

    business = _as_dict(business)
    audit = _as_dict(audit)
    analysis = _as_dict(analysis)
    scores = _as_dict(scores)
    social = _as_dict(social)

    # Internal score cards.
    score_items = [
        (
            "Marketing Opportunity",
            scores.get("marketing_opportunity"),
        ),
        (
            "Commercial Fit",
            scores.get("commercial_fit"),
        ),
        (
            "Evidence Confidence",
            scores.get("evidence_confidence"),
        ),
    ]

    score_html = ""

    for label, value in score_items:

        display_value = (
            f"{_e(value)}/100"
            if value is not None
            else "Not available"
        )

        score_html += f"""
        <div class="score-card">
            <p class="muted">{_e(label)}</p>
            <div class="score-value">{display_value}</div>
        </div>
        """

    # Detailed strengths.
    detailed_strengths = _items(
        analysis.get("detailed_strengths")
    )

    if detailed_strengths:
        strengths_html = ""

        for item in detailed_strengths:

            if not isinstance(item, dict):
                continue

            strengths_html += f"""
            <div class="card">
                <h3>{_e(item.get('strength'))}</h3>
                <p><b>Evidence:</b> {_e(item.get('evidence'))}</p>
                <p><b>Source:</b> {_e(item.get('source_url'))}</p>
            </div>
            """
    else:
        strengths_html = _section_list(
            analysis.get("strengths"),
            "No strengths supplied."
        )

    # Social discovery information.
    social_profiles = _items(social.get("profiles"))

    social_html = f"""
    <p><b>Discovery status:</b>
        {_e(social.get('discovery_status'))}
    </p>
    <p><b>Discovery method:</b>
        {_e(social.get('method'))}
    </p>
    """

    if social_profiles:
        social_html += "<ul>"

        for profile in social_profiles:

            if isinstance(profile, dict):
                platform = profile.get("platform", "Social platform")
                url = profile.get("url", "Not available")
                status = profile.get(
                    "verification_status",
                    "Not verified",
                )

                social_html += f"""
                <li>
                    <b>{_e(platform)}</b>:
                    {_e(url)}
                    <br>
                    <span class="muted">
                        {_e(status)}
                    </span>
                </li>
                """

        social_html += "</ul>"
    else:
        social_html += (
            "<p class='muted'>No social profile links were supplied.</p>"
        )

    body = f"""
    <h1>Internal Lead Intelligence Report</h1>

    <p class="muted">
        Agency research and prioritization ·
        Confidential internal document · Not for direct client distribution
    </p>

    <div class="card">
        <h2>{_e(business.get('name'))}</h2>

        <p>{_e(business.get('address'))}</p>

        <p>
            <b>Rating:</b> {_e(business.get('rating'))}
            ·
            <b>Reviews:</b> {_e(business.get('user_rating_count'))}
        </p>

        <p><b>Website:</b> {_e(business.get('website'))}</p>
        <p><b>Phone:</b> {_e(business.get('phone'))}</p>
        <p><b>Business category:</b>
            {_e(business.get('primary_type'))}
        </p>

        <p><b>Google Maps:</b>
            {_e(business.get('google_maps_uri'))}
        </p>
    </div>

    <h2>AI Business Analysis</h2>

    <div class="card">
        <p>{_e(analysis.get('business_summary'))}</p>
        <p><b>Business category:</b>
            {_e(analysis.get('business_category'))}
        </p>
        <p><b>Target audience:</b>
            {_e(", ".join(analysis.get('target_audience', [])))}
        </p>
        <p><b>Overall recommendation:</b>
            {_e(analysis.get('overall_recommendation'))}
        </p>
    </div>

    <h2>Internal Lead Scores</h2>

    <div class="score-grid">
        {score_html}
    </div>

    <p><b>Opportunity assessment:</b>
        {_e(scores.get('opportunity_label'))}
    </p>

    <p><b>Commercial assessment:</b>
        {_e(scores.get('commercial_label'))}
    </p>

    <p><b>Evidence assessment:</b>
        {_e(scores.get('confidence_label'))}
    </p>

    <h2>Marketing Opportunity Reasons</h2>
    {_section_list(scores.get('opportunity_reasons'))}

    <h2>Business Strengths</h2>
    {strengths_html}

    <h2>Detailed Findings</h2>
    {_finding_cards(analysis.get('findings', []), internal=True)}

    <h2>Suggested Agency Services</h2>
    {_service_recommendations_html(analysis)}

    <h2>Social Media Discovery</h2>
    <div class="card">
        {social_html}
    </div>

    <h2>30/60/90-Day Growth Roadmap</h2>
    {_roadmap_html(analysis.get('growth_roadmap'), internal=True)}

    <h2>Suggested Outreach Angle</h2>
    <div class="card">
        {_e(analysis.get('outreach_angle'))}
    </div>

    <h2>Competitor Observations</h2>
    {_competitor_html(analysis.get('competitor_observations'))}

    <h2>Evidence Limitations</h2>
    {_section_list(analysis.get('evidence_limitations'))}

    <h2>Data Gaps</h2>
    {_section_list(analysis.get('data_gaps'))}

    <h2>Website Audit Snapshot</h2>
    <pre>{_e(json.dumps(audit, indent=2, ensure_ascii=False, default=str))}</pre>
    """

    return _base_html("Internal Lead Intelligence Report", body)


# ---------------------------------------------------------
# COMPETITOR OBSERVATIONS
# ---------------------------------------------------------

def _competitor_html(observations) -> str:

    observations = _items(observations)

    if not observations:
        return (
            "<p class='muted'>No competitor evidence was supplied. "
            "Competitor analysis was not performed.</p>"
        )

    result = []

    for item in observations:

        if not isinstance(item, dict):
            continue

        result.append(f"""
        <div class="card">
            <h3>{_e(item.get('competitor_name'))}</h3>
            <p>{_e(item.get('observation'))}</p>
            <p><b>Evidence type:</b>
                {_e(item.get('evidence_type'))}
            </p>
            <p><b>Source:</b>
                {_e(item.get('source_url'))}
            </p>
        </div>
        """)

    return "".join(result)


# ---------------------------------------------------------
# CLIENT REPORT
# ---------------------------------------------------------

def generate_client_report(
    business: dict,
    analysis: dict,
) -> str:
    """
    Generate a client-facing website and marketing review.

    IMPORTANT:
    Never expose internal lead scores, commercial fit,
    evidence confidence scores or internal agency notes.
    """

    business = _as_dict(business)
    analysis = _as_dict(analysis)

    # Client-friendly strengths.
    strengths = analysis.get("strengths", [])

    detailed_strengths = _items(
        analysis.get("detailed_strengths")
    )

    if detailed_strengths:
        strengths_html = ""

        for item in detailed_strengths:

            if not isinstance(item, dict):
                continue

            strengths_html += f"""
            <div class="card">
                <h3>{_e(item.get('strength'))}</h3>
                <p>{_e(item.get('evidence'))}</p>
            </div>
            """
    else:
        strengths_html = _section_list(
            strengths,
            "No specific strengths were supplied in this review."
        )

    # Client-friendly service recommendations.
    recommendations = _items(
        analysis.get("service_recommendations")
    )

    if recommendations:
        service_html = _service_recommendations_html(analysis)
    else:
        service_html = _section_list(
            analysis.get("suggested_services"),
            "No specific service recommendations were supplied."
        )

    body = f"""
    <h1>Website & Digital Presence Review</h1>

    <p>
        Prepared for <b>{_e(business.get('name'))}</b>
    </p>

    <p class="muted">
        A review of publicly available business and website information.
    </p>

    <div class="card">
        <h2>Business Overview</h2>

        <p>{_e(analysis.get('business_summary'))}</p>

        <p><b>Business location:</b>
            {_e(business.get('address'))}
        </p>

        <p><b>Website:</b>
            {_e(business.get('website'))}
        </p>
    </div>

    <h2>What Is Working Well</h2>
    {strengths_html}

    <h2>Opportunities to Consider</h2>
    {_finding_cards(analysis.get('findings', []), internal=False)}

    <h2>Recommended Growth Areas</h2>
    {service_html}

    <h2>Suggested Growth Roadmap</h2>
    {_roadmap_html(analysis.get('growth_roadmap'))}

    <div class="card">
        <h2>Our Recommendation</h2>
        <p>{_e(analysis.get('overall_recommendation'))}</p>
    </div>

    <p class="muted">
        This review is based on limited publicly available information
        and automated checks. It is not a complete SEO, accessibility,
        analytics, security or advertising performance audit.
        Recommendations should be reviewed and verified before
        implementation.
    </p>
    """

    return _base_html("Website and Digital Presence Review", body)
