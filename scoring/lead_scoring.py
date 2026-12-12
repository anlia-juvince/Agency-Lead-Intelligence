
def _clamp(value: float) -> int:
    """Keep scores between 0 and 100."""
    return max(0, min(100, round(value)))


def _get_findings(analysis: dict | None) -> list:
    """Support both dictionary and Pydantic analysis objects."""
    if not analysis:
        return []

    if hasattr(analysis, "model_dump"):
        analysis = analysis.model_dump()

    if not isinstance(analysis, dict):
        return []

    findings = analysis.get("findings", [])
    return findings if isinstance(findings, list) else []


def _get_social_profiles(social: dict | None) -> list:
    if not isinstance(social, dict):
        return []

    profiles = social.get("profiles", [])
    return profiles if isinstance(profiles, list) else []


def score_lead(
    business: dict,
    audit: dict,
    analysis: dict | None = None,
    social: dict | None = None,
) -> dict:
    """
    Evidence-based lead scoring.

    Marketing Opportunity:
        Measures verified marketing improvement opportunities.

    Commercial Fit:
        Measures observable business suitability signals.
        It does not estimate revenue or advertising budget.

    Evidence Confidence:
        Measures how much reliable information was collected.

    Scores are heuristic indicators, not predictions.
    """

    business = business if isinstance(business, dict) else {}
    audit = audit if isinstance(audit, dict) else {}

    findings = _get_findings(analysis)
    social_profiles = _get_social_profiles(social)

    # -------------------------------------------------
    # 1. MARKETING OPPORTUNITY SCORE
    # -------------------------------------------------

    opportunity = 0
    opportunity_reasons = []

    # Website and SEO: maximum 30 points
    if audit.get("fetch_success"):

        if not audit.get("title"):
            opportunity += 5
            opportunity_reasons.append("Missing page title")

        if not audit.get("meta_description"):
            opportunity += 5
            opportunity_reasons.append("Missing meta description")

        if audit.get("h1_count", 0) == 0:
            opportunity += 5
            opportunity_reasons.append("No H1 heading detected")

        if not audit.get("has_viewport_meta"):
            opportunity += 3
            opportunity_reasons.append("Viewport metadata not detected")

        if audit.get("images_without_alt", 0) > 0:
            opportunity += 4
            opportunity_reasons.append("Images missing alternative text")

        if audit.get("word_count", 0) < 150:
            opportunity += 4
            opportunity_reasons.append(
                "Limited homepage text detected"
            )

        if not audit.get("has_contact_form"):
            opportunity += 4
            opportunity_reasons.append(
                "No contact form detected on inspected page"
            )

    # Do not assign opportunity points when the website
    # could not be inspected. Its quality is unknown.

    # AI findings: maximum 30 points
    finding_points = {
        "High": 10,
        "Medium": 6,
        "Low": 3,
    }

    finding_score = 0

    for finding in findings:
        if not isinstance(finding, dict):
            continue

        # Only use evidence-backed findings.
        evidence_type = finding.get(
            "evidence_type", "Observed"
        )

        if evidence_type not in ("Verified", "Observed"):
            continue

        confidence = finding.get("confidence", 50)

        if not isinstance(confidence, (int, float)):
            confidence = 50

        if confidence < 50:
            continue

        priority = finding.get("priority", "Low")

        finding_score += finding_points.get(priority, 0)

    finding_score = min(30, finding_score)
    opportunity += finding_score

    # Social discovery: maximum 15 points
    # Only discovered profile links count as evidence.
    if social_profiles:
        opportunity += min(15, len(social_profiles) * 5)

    # Social profiles themselves are not proof of poor
    # performance. No profiles found means unknown.

    # Reputation and Google Business Profile: maximum 15
    rating = business.get("rating")
    reviews = business.get("user_rating_count", 0)

    if isinstance(rating, (int, float)) and rating < 3.5:
        opportunity += 8
        opportunity_reasons.append(
            "Public rating indicates a possible reputation opportunity"
        )

    if isinstance(reviews, (int, float)) and reviews >= 10:
        # No additional points: review volume is a positive
        # business signal, not evidence of a marketing weakness.
        pass

    # Conversion and paid media: maximum 10
    if audit.get("fetch_success"):
        if not audit.get("has_contact_form"):
            opportunity += 5

        if not audit.get("has_clear_call_to_action"):
            opportunity += 5

    # Keep the score within 100.
    marketing_opportunity = _clamp(opportunity)

    # -------------------------------------------------
    # 2. COMMERCIAL FIT SCORE
    # -------------------------------------------------

    commercial_fit = 0
    commercial_reasons = []

    # Business identity and presence: 20 points
    if business.get("name"):
        commercial_fit += 10
        commercial_reasons.append("Business name available")

    if business.get("address"):
        commercial_fit += 5

    if business.get("primary_type"):
        commercial_fit += 5

    # Reputation signals: 30 points
    if isinstance(rating, (int, float)):
        if rating >= 4.5:
            commercial_fit += 15
        elif rating >= 4.0:
            commercial_fit += 12
        elif rating >= 3.5:
            commercial_fit += 8
        else:
            commercial_fit += 3

    if isinstance(reviews, (int, float)):
        if reviews >= 100:
            commercial_fit += 15
        elif reviews >= 50:
            commercial_fit += 12
        elif reviews >= 10:
            commercial_fit += 8
        elif reviews > 0:
            commercial_fit += 4

    # Digital presence: 20 points
    if business.get("website"):
        commercial_fit += 10

    if business.get("phone"):
        commercial_fit += 5

    if social_profiles:
        commercial_fit += 5

    # Website accessibility: 10 points
    if audit.get("fetch_success"):
        commercial_fit += 10

    # This is a proxy for observable business signals,
    # not a measurement of ability or willingness to pay.

    commercial_fit = _clamp(commercial_fit)

    # -------------------------------------------------
    # 3. EVIDENCE CONFIDENCE SCORE
    # -------------------------------------------------

    evidence = 0

    # Business data: maximum 40
    if business.get("name"):
        evidence += 8

    if business.get("address"):
        evidence += 8

    if business.get("rating") is not None:
        evidence += 8

    if business.get("user_rating_count") is not None:
        evidence += 6

    if business.get("website"):
        evidence += 5

    if business.get("phone"):
        evidence += 5

    # Website audit: maximum 35
    if audit.get("fetch_success"):
        evidence += 35

    # Social discovery: maximum 15
    if isinstance(social, dict):
        status = social.get("discovery_status")

        if status in ("success", "completed"):
            evidence += 15
        elif status == "not_found":
            evidence += 8
        elif status == "not_assessed":
            evidence += 0

    # AI analysis: maximum 10
    if findings:
        evidence += 5

    if analysis:
        evidence += 5

    evidence_confidence = _clamp(evidence)

    # -------------------------------------------------
    # 4. SCORE EXPLANATIONS
    # -------------------------------------------------

    if marketing_opportunity >= 70:
        opportunity_label = "High opportunity"
    elif marketing_opportunity >= 40:
        opportunity_label = "Moderate opportunity"
    else:
        opportunity_label = "Limited verified opportunity"

    if commercial_fit >= 70:
        commercial_label = "Strong observable business signals"
    elif commercial_fit >= 40:
        commercial_label = "Moderate observable business signals"
    else:
        commercial_label = "Limited business information"

    if evidence_confidence >= 75:
        confidence_label = "High evidence coverage"
    elif evidence_confidence >= 45:
        confidence_label = "Moderate evidence coverage"
    else:
        confidence_label = "Limited evidence coverage"

    return {
        "marketing_opportunity": marketing_opportunity,
        "commercial_fit": commercial_fit,
        "evidence_confidence": evidence_confidence,

        "opportunity_label": opportunity_label,
        "commercial_label": commercial_label,
        "confidence_label": confidence_label,

        "opportunity_reasons": opportunity_reasons,
        "commercial_reasons": commercial_reasons,
    }
