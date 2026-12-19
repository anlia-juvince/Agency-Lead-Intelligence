from collections.abc import Mapping
from math import isfinite
from typing import Any


# =========================================================
# 1. GENERAL HELPERS
# =========================================================

def _clamp(value: float) -> int:
    """Keep scores between 0 and 100."""
    return max(0, min(100, round(value)))


def _to_dict(data: Any) -> dict:
    """Convert dictionaries and Pydantic models safely."""
    if isinstance(data, Mapping):
        return dict(data)

    if hasattr(data, "model_dump"):
        try:
            result = data.model_dump(mode="json")
            return result if isinstance(result, dict) else {}
        except Exception:
            return {}

    if hasattr(data, "dict"):
        try:
            result = data.dict()
            return result if isinstance(result, dict) else {}
        except Exception:
            return {}

    return {}


def _number(value):
    """Return a finite number, excluding booleans."""
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return value if isfinite(value) else None
    return None


def _has_value(value):
    """Check whether a value is meaningfully available."""
    if value is None:
        return False
    if isinstance(value, str):
        return bool(value.strip())
    if isinstance(value, (list, tuple, set, dict)):
        return len(value) > 0
    return True


def _normalise(value):
    """Normalize text for comparisons."""
    return str(value or "").strip().lower().replace("_", " ")


def _unique_reasons(reasons):
    """Remove duplicate reasons while preserving order."""
    result = []
    seen = set()
    for reason in reasons:
        if not isinstance(reason, str):
            continue
        reason = reason.strip()
        if not reason:
            continue
        key = reason.lower()
        if key not in seen:
            seen.add(key)
            result.append(reason)
    return result


# =========================================================
# 2. DATA EXTRACTION
# =========================================================

def _get_findings(analysis):
    """Extract AI findings safely."""
    analysis = _to_dict(analysis)
    findings = analysis.get("findings", [])
    if not isinstance(findings, list):
        return []
    return [
        _to_dict(item)
        for item in findings
        if isinstance(item, Mapping)
        or hasattr(item, "model_dump")
        or hasattr(item, "dict")
    ]


def _get_industry_findings(analysis):
    """Extract industry audit findings safely."""
    analysis = _to_dict(analysis)
    industry_audit = _to_dict(analysis.get("industry_audit"))
    findings = industry_audit.get("findings", [])
    if not isinstance(findings, list):
        return []
    return [
        _to_dict(item)
        for item in findings
        if isinstance(item, Mapping)
        or hasattr(item, "model_dump")
        or hasattr(item, "dict")
    ]


def _get_social_profiles(social):
    """Extract discovered social profiles."""
    social = _to_dict(social)
    profiles = social.get("profiles", {})
    if isinstance(profiles, Mapping):
        profiles = list(profiles.values())
    if not isinstance(profiles, list):
        return []
    return [
        _to_dict(profile)
        for profile in profiles
        if isinstance(profile, Mapping)
        or hasattr(profile, "model_dump")
        or hasattr(profile, "dict")
    ]


# =========================================================
# 3. EVIDENCE VALIDATION
# =========================================================

def _has_evidence(finding):
    evidence = finding.get("evidence")
    if not isinstance(evidence, str) or len(evidence.strip()) < 3:
        return False
    evidence_type = _normalise(finding.get("evidence_type", ""))
    if evidence_type not in ("verified", "observed"):
        return False
    confidence = _number(finding.get("confidence"))
    if confidence is None:
        return False
    return 50 <= confidence <= 100


def _has_industry_evidence(finding):
    evidence = finding.get("evidence")
    if not isinstance(evidence, str) or len(evidence.strip()) < 3:
        return False
    evidence_type = _normalise(finding.get("evidence_type", ""))
    return evidence_type in ("verified", "observed")


def _priority_points(priority):
    return {
        "high": 10,
        "medium": 6,
        "low": 3,
    }.get(_normalise(priority), 0)


# =========================================================
# 4. AI FINDING SCORING
# =========================================================

def _finding_points(findings, categories):
    accepted_categories = {_normalise(c) for c in categories}
    total = 0
    for finding in findings:
        if not _has_evidence(finding):
            continue
        category = _normalise(finding.get("category"))
        if category not in accepted_categories:
            continue
        total += _priority_points(finding.get("priority"))
    return total


# =========================================================
# 5. INDUSTRY AUDIT SCORING
# =========================================================

def _industry_finding_points(findings, areas):
    area_aliases = {
        "google": ("google", "business profile", "local"),
        "business profile": ("google", "business profile", "local"),
        "local": ("google", "business profile", "local"),
        "website": ("website", "seo", "technical", "content", "mobile"),
        "seo": ("website", "seo", "technical", "content", "mobile"),
        "technical": ("website", "seo", "technical", "content", "mobile"),
        "content": ("website", "seo", "technical", "content", "mobile"),
        "mobile": ("website", "seo", "technical", "content", "mobile"),
        "social": ("social", "social media"),
        "social media": ("social", "social media"),
        "aeo": ("aeo", "answer engine", "structured data", "faq"),
        "answer engine": ("aeo", "answer engine", "structured data", "faq"),
        "structured data": ("aeo", "answer engine", "structured data", "faq"),
        "faq": ("aeo", "answer engine", "structured data", "faq"),
        "reputation": ("reputation", "review"),
        "review": ("reputation", "review"),
        "conversion": ("conversion", "contact", "enquiry", "inquiry"),
        "contact": ("conversion", "contact", "enquiry", "inquiry"),
        "enquiry": ("conversion", "contact", "enquiry", "inquiry"),
    }

    accepted_keywords = set()
    for area in areas:
        normalized = _normalise(area)
        accepted_keywords.update(area_aliases.get(normalized, (normalized,)))

    total = 0
    for finding in findings:
        if _normalise(finding.get("status")) != "needs improvement":
            continue
        if not _has_industry_evidence(finding):
            continue
        gap = _normalise(finding.get("gap"))
        if gap in ("", "none", "no gap", "not assessed", "not applicable", "unknown"):
            continue
        area = _normalise(finding.get("area"))
        if accepted_keywords and not any(k in area for k in accepted_keywords):
            continue
        total += _priority_points(finding.get("priority"))
    return total


# =========================================================
# 6. STATUS HELPERS
# =========================================================

def _is_completed(status):
    return _normalise(status) in (
        "success",
        "completed",
        "complete",
        "successfully completed",
    )


def _audit_succeeded(audit):
    return audit.get("fetch_success") is True


def _valid_positive_count(value):
    number = _number(value)
    return number is not None and number > 0


def _valid_rating(value):
    number = _number(value)
    return number is not None and 0 <= number <= 5


def _valid_review_count(value):
    number = _number(value)
    return number is not None and number >= 0


def _profile_is_discovered(profile):
    return (
        _has_value(profile.get("url"))
        and _normalise(profile.get("status"))
        in ("verified", "found but not verified", "discovered")
    )


# =========================================================
# 7. WEBSITE AUDIT EVIDENCE COVERAGE
# =========================================================

def _website_evidence_points(audit):
    if not _audit_succeeded(audit):
        return 0

    points = 5
    checks = (
        ("title", ("title",)),
        ("meta_description", ("meta_description",)),
        ("headings", ("h1_count", "h2_count", "h3_count")),
        ("viewport", ("has_viewport_meta",)),
        ("images", ("image_count", "images_without_alt")),
        ("links", ("internal_link_count", "external_link_count")),
        ("content", ("word_count", "main_content_word_count")),
        ("https", ("https",)),
        ("robots", ("robots_txt_status",)),
        ("sitemap", ("sitemap_status",)),
        ("structured_data", ("structured_data_count", "structured_data_types")),
        ("conversion", ("has_cta", "has_contact_form")),
        ("social", ("social_profiles", "social_links_count")),
        ("faq", ("has_faq_content", "has_faq_signals", "has_faq_schema")),
        ("security", ("security_headers_present", "security_headers_missing")),
    )

    for _, keys in checks:
        if any(key in audit and audit.get(key) is not None for key in keys):
            points += 2

    return min(35, points)


# =========================================================
# 8. MAIN LEAD SCORING FUNCTION
# =========================================================

def score_lead(
    business: dict,
    audit: dict,
    analysis: dict | None = None,
    social: dict | None = None,
) -> dict:
    business = _to_dict(business)
    audit = _to_dict(audit)
    analysis = _to_dict(analysis)
    social = _to_dict(social)

    findings = _get_findings(analysis)
    industry_findings = _get_industry_findings(analysis)
    social_profiles = _get_social_profiles(social)

    rating_value = business.get("rating")
    review_value = business.get("user_rating_count")

    rating = rating_value if _valid_rating(rating_value) else None
    reviews = review_value if _valid_review_count(review_value) else None

    website_url = business.get("website")
    phone = business.get("phone")
    address = business.get("address")
    business_name = business.get("name")

    fetch_success = _audit_succeeded(audit)

    social_status = _normalise(social.get("discovery_status"))
    social_assessed = _is_completed(social_status) or (
        (_number(social.get("pages_inspected_count")) or 0) > 0
    )

    # =====================================================
    # 9. MARKETING OPPORTUNITY SCORE
    # =====================================================

    opportunity_reasons = []
    not_assessed_factors = []

    opportunity_breakdown = {
        "google_business_profile": 0,
        "website_seo": 0,
        "social_media": 0,
        "aeo": 0,
        "reputation": 0,
        "conversion": 0,
    }

    # Weights out of 100
    weights = {
        "google_business_profile": 20,
        "website_seo": 20,
        "social_media": 15,
        "aeo": 15,
        "reputation": 15,
        "conversion": 15,
    }

    # --- Google Business Profile (20) ---
    gbp_points = _finding_points(findings, {"local visibility"})
    gbp_industry_points = _industry_finding_points(
        industry_findings, {"google", "business profile", "local"}
    )
    opportunity_breakdown["google_business_profile"] = min(
        20, (gbp_points + gbp_industry_points) * 2
    )
    if opportunity_breakdown["google_business_profile"] > 0:
        opportunity_reasons.append(
            "Evidence-backed Google Business Profile or local visibility gaps identified."
        )

    # --- Website SEO (20) ---
    website_points = _finding_points(findings, {"seo", "technical", "content"})
    website_industry_points = _industry_finding_points(
        industry_findings, {"website", "seo", "technical", "content", "mobile"}
    )
    direct_website_points = 0

    if fetch_success:
        if audit.get("title_missing") is True:
            direct_website_points += 4
            opportunity_reasons.append("Homepage title is missing.")
        if audit.get("meta_description_missing") is True:
            direct_website_points += 4
            opportunity_reasons.append("Homepage meta description is missing.")
        if _number(audit.get("h1_count")) == 0:
            direct_website_points += 3
            opportunity_reasons.append("No H1 heading detected on the inspected homepage.")
        if audit.get("has_viewport_meta") is False:
            direct_website_points += 2
            opportunity_reasons.append("Mobile viewport metadata was not detected.")
        if _valid_positive_count(audit.get("images_without_alt")):
            direct_website_points += 2
            opportunity_reasons.append("Homepage images without alt attributes were detected.")
        word_count = _number(audit.get("word_count"))
        if word_count is not None and word_count < 150:
            direct_website_points += 2
            opportunity_reasons.append("Limited homepage text was detected.")
        if audit.get("has_canonical") is False:
            direct_website_points += 1
            opportunity_reasons.append("Canonical URL was not detected.")
        sitemap_status = _normalise(audit.get("sitemap_status"))
        if sitemap_status in ("not found", "not_found", "missing"):
            direct_website_points += 2
            opportunity_reasons.append("Sitemap was not found during the website audit.")

        ai_website_points = min(20, (website_points + website_industry_points) * 2)
        opportunity_breakdown["website_seo"] = min(
            20, max(direct_website_points, ai_website_points)
        )
    else:
        # Website could not be fetched — do not pretend opportunity is 0.
        if website_url:
            opportunity_breakdown["website_seo"] = None
            not_assessed_factors.append("website_seo")
            opportunity_reasons.append(
                "Website could not be inspected (blocked/unreachable) — "
                "website & SEO factor excluded from score rather than scored as 0."
            )
        else:
            opportunity_breakdown["website_seo"] = None
            not_assessed_factors.append("website_seo")
            opportunity_reasons.append(
                "No website URL listed — website & SEO factor not assessed."
            )

    # --- Social Media (15) ---
    social_points = _finding_points(findings, {"social media"})
    social_industry_points = _industry_finding_points(
        industry_findings, {"social media"}
    )
    if social_assessed:
        opportunity_breakdown["social_media"] = min(
            15, (social_points + social_industry_points) * 2
        )
        if opportunity_breakdown["social_media"] > 0:
            opportunity_reasons.append(
                "Evidence-backed social media improvement opportunities identified."
            )
    else:
        opportunity_breakdown["social_media"] = None
        not_assessed_factors.append("social_media")
        opportunity_reasons.append(
            "Social discovery was not completed — social media factor excluded from score."
        )

    # --- AEO (15) ---
    aeo_points = _finding_points(findings, {"aeo"})
    aeo_industry_points = _industry_finding_points(industry_findings, {"aeo"})
    if fetch_success:
        opportunity_breakdown["aeo"] = min(
            15, (aeo_points + aeo_industry_points) * 2
        )
        if opportunity_breakdown["aeo"] > 0:
            opportunity_reasons.append(
                "Evidence-backed answer engine optimization opportunities identified."
            )
    else:
        opportunity_breakdown["aeo"] = None
        not_assessed_factors.append("aeo")
        opportunity_reasons.append(
            "Website not inspected — AEO / FAQ / structured data factor excluded from score."
        )

    # --- Reputation (15) ---
    reputation_points = _finding_points(findings, {"reputation"})
    reputation_industry_points = _industry_finding_points(
        industry_findings, {"reputation"}
    )
    reputation_points += reputation_industry_points
    if rating is not None and rating < 4.0:
        reputation_points += 5
        opportunity_reasons.append(
            "The public rating is below 4.0 and may warrant reputation review."
        )
    opportunity_breakdown["reputation"] = min(15, reputation_points)

    # --- Conversion (15) ---
    conversion_points = _finding_points(findings, {"conversion"})
    conversion_industry_points = _industry_finding_points(
        industry_findings, {"conversion"}
    )
    conversion_points += conversion_industry_points

    if fetch_success:
        if audit.get("has_cta") is False:
            conversion_points += 5
            opportunity_reasons.append(
                "A clear call to action was not detected on the inspected page."
            )
        if audit.get("has_contact_form") is False:
            conversion_points += 3
            opportunity_reasons.append(
                "A contact form was not detected on the inspected page."
            )
        if _number(audit.get("phone_link_count")) == 0:
            conversion_points += 2
            opportunity_reasons.append(
                "A clickable phone link was not detected on the inspected page."
            )
        if _number(audit.get("email_link_count")) == 0:
            conversion_points += 2
            opportunity_reasons.append(
                "A clickable email link was not detected on the inspected page."
            )
        opportunity_breakdown["conversion"] = min(15, conversion_points)
    else:
        opportunity_breakdown["conversion"] = None
        not_assessed_factors.append("conversion")
        opportunity_reasons.append(
            "Website not inspected — conversion factor excluded from score."
        )

    # --- Compute weighted score over ASSESSED factors only ---
    assessed_weight = 0
    earned_weighted = 0.0
    for factor, value in opportunity_breakdown.items():
        if value is None:
            continue
        w = weights[factor]
        assessed_weight += w
        earned_weighted += (value / w) * w  # value is already scaled to its weight

    if assessed_weight == 0:
        marketing_opportunity = None
        opportunity_label = "Not computed (insufficient evidence)"
    else:
        # Normalize to 100 based on assessed weight
        raw = (earned_weighted / assessed_weight) * 100
        marketing_opportunity = _clamp(raw)
        if not_assessed_factors:
            opportunity_label = "Partial assessment"
        elif marketing_opportunity >= 70:
            opportunity_label = "High opportunity"
        elif marketing_opportunity >= 40:
            opportunity_label = "Moderate opportunity"
        else:
            opportunity_label = "Limited verified opportunity"

    opportunity_reasons = _unique_reasons(opportunity_reasons)

    # =====================================================
    # 10. COMMERCIAL FIT SCORE
    # =====================================================

    commercial_reasons = []
    commercial_breakdown = {
        "business_identity": 0,
        "reputation": 0,
        "digital_presence": 0,
        "website_accessibility": 0,
    }

    if _has_value(business_name):
        commercial_breakdown["business_identity"] += 10
        commercial_reasons.append("Business name is available.")
    if _has_value(address):
        commercial_breakdown["business_identity"] += 8
        commercial_reasons.append("Business address is available.")
    if _has_value(business.get("primary_type")):
        commercial_breakdown["business_identity"] += 7
        commercial_reasons.append("Business category is available.")

    if rating is not None:
        commercial_breakdown["reputation"] += 15
        commercial_reasons.append("Public customer rating is available.")
    if reviews is not None:
        commercial_breakdown["reputation"] += 15
        commercial_reasons.append("Public review count is available.")

    if _has_value(website_url):
        commercial_breakdown["digital_presence"] += 12
        commercial_reasons.append("A website URL is listed in the business information.")
    if _has_value(phone):
        commercial_breakdown["digital_presence"] += 8
        commercial_reasons.append("A public contact number is available.")

    discovered_profiles = sum(
        1 for profile in social_profiles if _profile_is_discovered(profile)
    )
    verified_profiles = sum(
        1
        for profile in social_profiles
        if _profile_is_discovered(profile)
        and _normalise(profile.get("status")) == "verified"
    )

    if verified_profiles > 0:
        commercial_breakdown["digital_presence"] += 10
        commercial_reasons.append("One or more social profiles are marked as verified.")
    elif discovered_profiles > 0:
        commercial_breakdown["digital_presence"] += 5
        commercial_reasons.append(
            "Social profile links were discovered, but ownership is not confirmed."
        )

    if fetch_success:
        commercial_breakdown["website_accessibility"] = 15
        commercial_reasons.append("The listed website was successfully inspected.")
    elif _has_value(website_url):
        commercial_reasons.append(
            "Website listed but could not be accessed during automated inspection."
        )

    commercial_fit = _clamp(sum(commercial_breakdown.values()))
    commercial_reasons = _unique_reasons(commercial_reasons)

    # =====================================================
    # 11. EVIDENCE CONFIDENCE SCORE
    # =====================================================

    evidence_breakdown = {
        "business_data": 0,
        "website_audit": 0,
        "social_discovery": 0,
        "ai_analysis": 0,
    }

    if _has_value(business_name):
        evidence_breakdown["business_data"] += 8
    if _has_value(address):
        evidence_breakdown["business_data"] += 8
    if _has_value(business.get("primary_type")):
        evidence_breakdown["business_data"] += 5
    if rating is not None:
        evidence_breakdown["business_data"] += 6
    if reviews is not None:
        evidence_breakdown["business_data"] += 5
    if _has_value(phone):
        evidence_breakdown["business_data"] += 4
    if _has_value(website_url):
        evidence_breakdown["business_data"] += 4

    evidence_breakdown["website_audit"] = _website_evidence_points(audit)
    if (
        not fetch_success
        and _has_value(website_url)
        and (
            _has_value(audit.get("audit_status"))
            or audit.get("http_status") is not None
            or _has_value(audit.get("error_type"))
        )
    ):
        evidence_breakdown["website_audit"] = 5

    pages_inspected = max(0, _number(social.get("pages_inspected_count")) or 0)
    if _is_completed(social_status):
        evidence_breakdown["social_discovery"] = 10
    elif pages_inspected > 0:
        evidence_breakdown["social_discovery"] = 7
    if discovered_profiles > 0:
        evidence_breakdown["social_discovery"] += min(5, discovered_profiles)
    evidence_breakdown["social_discovery"] = min(
        15, evidence_breakdown["social_discovery"]
    )

    if _has_value(analysis.get("business_summary")):
        evidence_breakdown["ai_analysis"] += 5
    evidence_backed_findings = sum(
        1 for f in findings if _has_evidence(f)
    )
    evidence_backed_industry_findings = sum(
        1
        for f in industry_findings
        if _has_industry_evidence(f) and _has_value(f.get("area"))
    )
    if evidence_backed_findings > 0 or evidence_backed_industry_findings > 0:
        evidence_breakdown["ai_analysis"] += 5

    evidence_confidence = _clamp(sum(evidence_breakdown.values()))

    # =====================================================
    # 12. LABELS
    # =====================================================

    if commercial_fit >= 70:
        commercial_label = "Strong observable business signals"
    elif commercial_fit >= 40:
        commercial_label = "Moderate observable business signals"
    else:
        commercial_label = "Limited observable business signals"

    if evidence_confidence >= 75:
        confidence_label = "High evidence coverage"
    elif evidence_confidence >= 45:
        confidence_label = "Moderate evidence coverage"
    else:
        confidence_label = "Limited evidence coverage"

    # =====================================================
    # 13. EVIDENCE REASONS
    # =====================================================

    evidence_reasons = []
    if evidence_breakdown["business_data"] > 0:
        evidence_reasons.append("Public business information was available.")
    if evidence_breakdown["website_audit"] > 0:
        evidence_reasons.append("Website inspection evidence was collected.")
    elif _has_value(website_url):
        evidence_reasons.append(
            "A website URL was listed, but inspection evidence was limited."
        )
    if evidence_breakdown["social_discovery"] > 0:
        evidence_reasons.append("Social discovery research produced evidence.")
    if evidence_breakdown["ai_analysis"] > 0:
        evidence_reasons.append("AI analysis included evidence-backed findings.")

    evidence_reasons = _unique_reasons(evidence_reasons)

    scoring_note = (
        "Scores are heuristic prioritization indicators based on the public "
        "information and research available at the time of analysis. "
        "Marketing Opportunity measures evidence-backed improvement opportunities "
        "over assessed factors; unassessed factors (e.g. blocked website or social "
        "discovery) are excluded rather than scored as zero. Commercial Fit measures "
        "observable business information and digital presence signals; it does not "
        "predict budget or purchase intent. Evidence Confidence measures research "
        "coverage. Scores do not predict revenue or guarantee marketing results."
    )

    return {
        "marketing_opportunity": marketing_opportunity,
        "commercial_fit": commercial_fit,
        "evidence_confidence": evidence_confidence,

        "marketing_opportunity_score": marketing_opportunity,
        "commercial_fit_score": commercial_fit,
        "evidence_confidence_score": evidence_confidence,

        "opportunity_label": opportunity_label,
        "commercial_label": commercial_label,
        "confidence_label": confidence_label,

        "opportunity_reasons": opportunity_reasons,
        "commercial_reasons": commercial_reasons,
        "evidence_reasons": evidence_reasons,

        "marketing_opportunity_reasons": opportunity_reasons,
        "commercial_fit_reasons": commercial_reasons,
        "evidence_confidence_reasons": evidence_reasons,

        "opportunity_breakdown": opportunity_breakdown,
        "commercial_breakdown": commercial_breakdown,
        "evidence_breakdown": evidence_breakdown,

        "marketing_opportunity_breakdown": opportunity_breakdown,
        "commercial_fit_breakdown": commercial_breakdown,
        "evidence_confidence_breakdown": evidence_breakdown,

        "not_assessed_factors": not_assessed_factors,
        "partial_assessment": bool(not_assessed_factors),

        "social_profiles_discovered": discovered_profiles,
        "verified_ai_findings": evidence_backed_findings,
        "industry_audit_findings": len(industry_findings),

        "scoring_note": scoring_note,
    }