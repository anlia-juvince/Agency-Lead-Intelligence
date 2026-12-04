def _clamp(value: float) -> int:
    return max(0, min(100, round(value)))


def score_lead(business: dict, audit: dict, analysis: dict | None = None) -> dict:
    """
    Transparent heuristic scores, not predictions.
    Opportunity: measured gaps found on the site.
    Commercial fit: limited proxy using review volume/rating and website presence.
    Evidence confidence: completeness and success of collected data.
    """
    opportunity = 0
    if audit.get("fetch_success"):
        opportunity += 15 if not audit.get("title") else 0
        opportunity += 15 if not audit.get("meta_description") else 0
        opportunity += 15 if audit.get("h1_count", 0) == 0 else 0
        opportunity += 10 if not audit.get("has_viewport_meta") else 0
        opportunity += 10 if audit.get("images_without_alt", 0) > 0 else 0
        opportunity += 10 if audit.get("word_count", 0) < 150 else 0
        opportunity += 10 if not audit.get("has_contact_form") else 0
        if analysis:
            opportunity += min(15, sum(
                {"High": 5, "Medium": 3, "Low": 1}.get(f.get("priority"), 0)
                for f in analysis.get("findings", [])
            ))
    else:
        opportunity = 35  # Website could not be evaluated; not proof of poor quality.

    rating = business.get("rating") or 0
    reviews = business.get("user_rating_count") or 0
    commercial_fit = 35
    if rating >= 4.0:
        commercial_fit += 20
    elif rating >= 3.5:
        commercial_fit += 10
    if reviews >= 100:
        commercial_fit += 20
    elif reviews >= 25:
        commercial_fit += 12
    elif reviews >= 5:
        commercial_fit += 5
    if business.get("website"):
        commercial_fit += 10
    if business.get("phone"):
        commercial_fit += 5

    evidence = 0
    evidence += 25 if business.get("name") else 0
    evidence += 15 if business.get("address") else 0
    evidence += 10 if business.get("rating") is not None else 0
    evidence += 10 if business.get("website") else 0
    evidence += 10 if business.get("phone") else 0
    evidence += 30 if audit.get("fetch_success") else 0

    return {
        "marketing_opportunity": _clamp(opportunity),
        "commercial_fit": _clamp(commercial_fit),
        "evidence_confidence": _clamp(evidence),
    }
