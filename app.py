
import os
from pathlib import Path

import streamlit as st
from dotenv import load_dotenv

from services.places_service import (
    search_businesses,
    PlacesAPIError,
)

from services.website_audit import audit_website

from services.social_discovery import discover_social_profiles

from services.ai_analysis import (
    analyze_lead,
    AIAnalysisError,
)

from services.report_generator import (
    generate_internal_report,
    generate_client_report,
)

from scoring.lead_scoring import score_lead

from database.db import (
    init_db,
    save_lead,
    list_leads,
    get_lead,
)


# --------------------------------------------------
# 1. LOAD ENVIRONMENT VARIABLES
# --------------------------------------------------

BASE_DIR = Path(__file__).resolve().parent
ENV_PATH = BASE_DIR / ".env"

load_dotenv(
    dotenv_path=ENV_PATH,
    override=True,
)


# --------------------------------------------------
# 2. STREAMLIT CONFIGURATION
# --------------------------------------------------

st.set_page_config(
    page_title="Lead Intelligence",
    page_icon="🎯",
    layout="wide",
)

init_db()


# --------------------------------------------------
# 3. API CONFIGURATION
# --------------------------------------------------

ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY", "")
GOOGLE_MAPS_API_KEY = os.getenv("GOOGLE_MAPS_API_KEY", "")

CLAUDE_MODEL = os.getenv(
    "CLAUDE_MODEL",
    "claude-sonnet-5-5",
)


# --------------------------------------------------
# 4. HELPER FUNCTIONS
# --------------------------------------------------

def get_roadmap_items(analysis, period):
    """Safely retrieve roadmap items."""

    roadmap = analysis.get("growth_roadmap", {})

    if not isinstance(roadmap, dict):
        return []

    items = roadmap.get(period, [])

    return items if isinstance(items, list) else []


def show_social_profiles(social):
    """Display discovered social media profiles."""

    if not isinstance(social, dict):
        st.info("Social media discovery was not performed.")
        return

    st.write(
        "**Discovery status:**",
        social.get("discovery_status", "Not assessed"),
    )

    profiles = social.get("profiles", [])

    if not profiles:
        st.info(
            "No social profile links were returned. "
            "This does not prove that the business has no social accounts."
        )
        return

    for profile in profiles:

        if not isinstance(profile, dict):
            continue

        platform = profile.get("platform", "Social platform")
        url = profile.get("url")

        st.markdown(f"**{platform}**")

        if url:
            st.markdown(f"[Open profile]({url})")

        st.caption(
            f"Verification status: "
            f"{profile.get('verification_status', 'Not verified')}"
        )


def show_roadmap(analysis):
    """Display the AI-generated growth roadmap."""

    roadmap_periods = [
        ("First 30 Days", "days_30"),
        ("Next 60 Days", "days_60"),
        ("Next 90 Days", "days_90"),
    ]

    for title, key in roadmap_periods:

        items = get_roadmap_items(analysis, key)

        with st.expander(title, expanded=True):

            if not items:
                st.info("No roadmap actions were returned.")
                continue

            for index, item in enumerate(items, start=1):

                if not isinstance(item, dict):
                    continue

                st.markdown(
                    f"**{index}. {item.get('action', 'Action')}**"
                )

                st.write(
                    f"Objective: {item.get('objective', 'Not specified')}"
                )

                if item.get("suggested_kpi"):
                    st.caption(
                        f"Suggested KPI: {item['suggested_kpi']}"
                    )


# --------------------------------------------------
# 5. DISPLAY LEAD RESULT
# --------------------------------------------------

def show_lead_result(
    business: dict,
    audit: dict,
    analysis: dict,
    scores: dict,
    social: dict | None = None,
    record_id=None,
):

    st.subheader(
        business.get("name", "Business")
    )

    st.caption(
        business.get("address", "")
    )

    # ----------------------------------------------
    # LEAD SCORES
    # ----------------------------------------------

    st.markdown("### Lead scores")

    c1, c2, c3 = st.columns(3)

    c1.metric(
        "Marketing opportunity",
        f"{scores.get('marketing_opportunity', 0)}/100",
        help=scores.get("opportunity_label", ""),
    )

    c2.metric(
        "Commercial fit",
        f"{scores.get('commercial_fit', 0)}/100",
        help=scores.get("commercial_label", ""),
    )

    c3.metric(
        "Evidence confidence",
        f"{scores.get('evidence_confidence', 0)}/100",
        help=scores.get("confidence_label", ""),
    )

    st.caption(
        "These are heuristic prioritization scores, not predictions "
        "of revenue, marketing performance or willingness to pay."
    )

    # ----------------------------------------------
    # AI BUSINESS SUMMARY
    # ----------------------------------------------

    st.markdown("### AI business analysis")

    st.write(
        analysis.get(
            "business_summary",
            "No summary available.",
        )
    )

    if analysis.get("business_category"):
        st.write(
            f"**Business category:** "
            f"{analysis['business_category']}"
        )

    target_audience = analysis.get("target_audience", [])

    if target_audience:
        st.write("**Potential target audience:**")
        st.write(", ".join(target_audience))

    if analysis.get("overall_recommendation"):
        st.info(
            analysis["overall_recommendation"]
        )

    # ----------------------------------------------
    # BUSINESS STRENGTHS
    # ----------------------------------------------

    st.markdown("### Business strengths")

    detailed_strengths = analysis.get(
        "detailed_strengths",
        [],
    )

    if detailed_strengths:

        for strength in detailed_strengths:

            if not isinstance(strength, dict):
                continue

            with st.expander(
                strength.get("strength", "Strength")
            ):

                st.write(
                    f"**Evidence:** "
                    f"{strength.get('evidence', 'Not available')}"
                )

                if strength.get("source_url"):
                    st.markdown(
                        f"[View source]({strength['source_url']})"
                    )

    else:

        strengths = analysis.get("strengths", [])

        if strengths:
            for strength in strengths:
                st.write(f"✓ {strength}")
        else:
            st.info("No specific strengths were returned.")

    # ----------------------------------------------
    # FINDINGS
    # ----------------------------------------------

    st.markdown("### Marketing findings")

    findings = analysis.get("findings", [])

    if not findings:
        st.info("No specific findings were returned.")

    for index, finding in enumerate(findings):

        if not isinstance(finding, dict):
            continue

        priority = finding.get("priority", "N/A")
        issue = finding.get("issue", "Finding")

        with st.expander(
            f"{priority} · {issue}",
            expanded=False,
        ):

            st.write(
                f"**Category:** "
                f"{finding.get('category', 'N/A')}"
            )

            st.write(
                f"**Evidence:** "
                f"{finding.get('evidence', 'N/A')}"
            )

            st.write(
                f"**Evidence type:** "
                f"{finding.get('evidence_type', 'Not specified')}"
            )

            st.write(
                f"**Business impact:** "
                f"{finding.get('business_impact', 'Not specified')}"
            )

            st.write(
                f"**Recommended action:** "
                f"{finding.get('recommended_action', 'N/A')}"
            )

            st.write(
                f"**Confidence:** "
                f"{finding.get('confidence', 'N/A')}/100"
            )

            if finding.get("suggested_kpi"):
                st.write(
                    f"**Suggested KPI:** "
                    f"{finding['suggested_kpi']}"
                )

            if finding.get("source_url"):
                st.markdown(
                    f"[View evidence source]({finding['source_url']})"
                )

    # ----------------------------------------------
    # RECOMMENDED SERVICES
    # ----------------------------------------------

    st.markdown("### Recommended agency services")

    recommendations = analysis.get(
        "service_recommendations",
        [],
    )

    if recommendations:

        for recommendation in recommendations:

            if not isinstance(recommendation, dict):
                continue

            with st.expander(
                recommendation.get("service", "Service")
            ):

                st.write(
                    f"**Reason:** "
                    f"{recommendation.get('reason', 'Not available')}"
                )

                st.write(
                    f"**Expected benefit:** "
                    f"{recommendation.get('expected_benefit', 'Not specified')}"
                )

                related = recommendation.get(
                    "related_findings",
                    [],
                )

                if related:
                    st.write(
                        "**Related findings:**",
                        ", ".join(related),
                    )

    else:

        services = analysis.get("suggested_services", [])

        if services:
            for service in services:
                st.write(f"• {service}")
        else:
            st.info("No specific services were recommended.")

    # ----------------------------------------------
    # WEBSITE AUDIT
    # ----------------------------------------------

    st.markdown("### Website audit")

    audit_status = audit.get(
        "audit_status",
        "unknown",
    )

    if audit_status == "success" or audit.get("fetch_success"):

        st.success("Website audit completed successfully.")

        with st.expander("View collected website evidence"):

            st.json(audit)

    elif audit_status == "not_provided":

        st.info(
            "No website URL was supplied by the business discovery "
            "source. A website audit could not be performed. "
            "This does not confirm that the business has no website."
        )

    else:

        st.warning(
            "The supplied website could not be fully audited."
        )

        if audit.get("error"):
            st.caption(f"Reason: {audit['error']}")

        with st.expander("View audit details"):
            st.json(audit)

    # ----------------------------------------------
    # SOCIAL MEDIA DISCOVERY
    # ----------------------------------------------

    st.markdown("### Social media discovery")

    show_social_profiles(social)

    # ----------------------------------------------
    # GROWTH ROADMAP
    # ----------------------------------------------

    st.markdown("### 30/60/90-day growth roadmap")

    show_roadmap(analysis)

    # ----------------------------------------------
    # OUTREACH ANGLE
    # ----------------------------------------------

    st.markdown("### Suggested outreach angle")

    st.write(
        analysis.get(
            "outreach_angle",
            "No outreach angle was returned.",
        )
    )

    # ----------------------------------------------
    # EVIDENCE LIMITATIONS
    # ----------------------------------------------

    with st.expander("Evidence limitations and data gaps"):

        st.markdown("**Evidence limitations**")

        limitations = analysis.get(
            "evidence_limitations",
            [],
        )

        if limitations:
            for item in limitations:
                st.write(f"• {item}")
        else:
            st.write("No limitations supplied.")

        st.markdown("**Data gaps**")

        gaps = analysis.get("data_gaps", [])

        if gaps:
            for item in gaps:
                st.write(f"• {item}")
        else:
            st.write("No data gaps supplied.")

    # ----------------------------------------------
    # REPORT GENERATION
    # ----------------------------------------------

    internal_html = generate_internal_report(
        business,
        audit,
        analysis,
        scores,
        social,
    )

    client_html = generate_client_report(
        business,
        analysis,
    )

    business_id = (
        str(record_id)
        if record_id is not None
        else str(
            business.get("place_id")
            or business.get("name", "business").replace(" ", "_")
        )
    )

    st.markdown("### Download reports")

    col1, col2 = st.columns(2)

    with col1:

        st.download_button(
            label="Download internal report",
            data=internal_html,
            file_name="internal_lead_report.html",
            mime="text/html",
            key=f"download_internal_{business_id}",
            use_container_width=True,
        )

    with col2:

        st.download_button(
            label="Download client-safe report",
            data=client_html,
            file_name="client_website_review.html",
            mime="text/html",
            key=f"download_client_{business_id}",
            use_container_width=True,
        )


# --------------------------------------------------
# 6. MAIN APPLICATION TITLE
# --------------------------------------------------

st.title("🎯 Agency Lead Intelligence")

st.caption(
    "Discover local businesses, inspect public websites, "
    "analyze digital presence and prioritize agency outreach "
    "with evidence."
)


# --------------------------------------------------
# 7. SIDEBAR - SAVED LEADS
# --------------------------------------------------

with st.sidebar:

    st.header("Saved leads")

    try:
        saved = list_leads()

        if saved:

            options = {
                f"{item['business_name']} · #{item['id']}": item["id"]
                for item in saved
            }

            selected_label = st.selectbox(
                "Open a saved lead",
                list(options.keys()),
                key="saved_lead_select",
            )

            if st.button(
                "Load saved lead",
                use_container_width=True,
            ):

                st.session_state["loaded_lead_id"] = (
                    options[selected_label]
                )

                st.session_state.pop(
                    "latest_result",
                    None,
                )

        else:
            st.caption("No saved leads yet.")

    except Exception as exc:
        st.error(f"Could not load saved leads: {exc}")


# --------------------------------------------------
# 8. BUSINESS SEARCH FORM
# --------------------------------------------------

with st.form("search_form"):

    query = st.text_input(
        "Business category and location",
        placeholder="e.g. gyms in Coimbatore",
    )

    max_results = st.slider(
        "Number of businesses",
        min_value=1,
        max_value=20,
        value=5,
    )

    submitted = st.form_submit_button(
        "Find businesses",
        type="primary",
    )


# --------------------------------------------------
# 9. SEARCH GOOGLE PLACES
# --------------------------------------------------

if submitted:

    if not query.strip():

        st.error(
            "Enter a business category and location."
        )

    elif not GOOGLE_MAPS_API_KEY:

        st.error(
            "Google Maps API key is missing. "
            "Check your .env file."
        )

    else:

        try:

            with st.spinner("Searching Google Places..."):

                businesses = search_businesses(
                    GOOGLE_MAPS_API_KEY,
                    query,
                    max_results,
                )

            st.session_state["business_results"] = [
                business.model_dump()
                for business in businesses
            ]

            st.session_state.pop(
                "latest_result",
                None,
            )

            st.session_state.pop(
                "loaded_lead_id",
                None,
            )

            if not businesses:
                st.info(
                    "No matching businesses were returned."
                )

        except PlacesAPIError as exc:

            st.error(str(exc))


# --------------------------------------------------
# 10. DISPLAY DISCOVERED BUSINESSES
# --------------------------------------------------

business_results = st.session_state.get(
    "business_results",
    [],
)

if business_results:

    st.subheader("Discovered businesses")

    for index, business in enumerate(business_results):

        with st.container(border=True):

            col1, col2 = st.columns([4, 1])

            with col1:

                st.markdown(
                    f"**{business.get('name', 'Business')}**"
                )

                st.caption(
                    business.get("address", "")
                )

                rating = business.get("rating")
                reviews = business.get("user_rating_count")

                st.write(
                    f"Rating: {rating if rating is not None else 'N/A'} "
                    f"· Reviews: {reviews if reviews is not None else 'N/A'}"
                )

                website = business.get("website")

                if website:
                    st.markdown(
                        f"[Visit website]({website})"
                    )
                else:
                    st.caption("No website URL listed by Google Places.")

            with col2:

                if st.button(
                    "Analyze",
                    key=f"analyze_{business.get('place_id', index)}",
                    type="primary",
                    use_container_width=True,
                ):

                    if not ANTHROPIC_API_KEY:

                        st.error(
                            "Anthropic API key is missing. "
                            "Check your .env file."
                        )

                    else:

                        with st.spinner(
                            f"Analyzing {business.get('name', 'business')}..."
                        ):

                            # --------------------------
                            # WEBSITE AUDIT
                            # --------------------------

                            try:

                                audit = audit_website(
                                    business.get("website") or ""
                                )

                            except Exception as exc:

                                audit = {
                                    "url": business.get("website"),
                                    "audit_status": (
                                        "connection_error"
                                        if business.get("website")
                                        else "not_provided"
                                    ),
                                    "fetch_success": False,
                                    "error": str(exc),
                                }

                            # --------------------------
                            # SOCIAL DISCOVERY
                            # --------------------------

                            try:

                                social = discover_social_profiles(
                                    business_name=business.get("name", ""),
                                    location=business.get("address", ""),
                                    website_url=business.get("website"),
                                )

                            except Exception as exc:

                                social = {
                                    "business": business.get("name"),
                                    "location": business.get("address"),
                                    "discovery_status": "not_assessed",
                                    "method": "Discovery failed",
                                    "profiles": [],
                                    "profiles_found": 0,
                                    "warnings": [str(exc)],
                                }

                            # --------------------------
                            # AI ANALYSIS
                            # --------------------------

                            try:

                                analysis_model = analyze_lead(
                                    ANTHROPIC_API_KEY,
                                    CLAUDE_MODEL,
                                    business,
                                    audit,
                                    social,
                                )

                                analysis = analysis_model.model_dump(
                                    mode="json"
                                )

                                # ----------------------
                                # LEAD SCORING
                                # ----------------------

                                scores = score_lead(
                                    business,
                                    audit,
                                    analysis,
                                    social,
                                )

                                # ----------------------
                                # SAVE TO DATABASE
                                # ----------------------

                                lead_id = save_lead(
                                    business,
                                    audit,
                                    analysis,
                                    scores,
                                    social,
                                )

                                st.session_state["latest_result"] = {
                                    "business": business,
                                    "audit": audit,
                                    "analysis": analysis,
                                    "scores": scores,
                                    "social": social,
                                    "lead_id": lead_id,
                                }

                                st.session_state.pop(
                                    "loaded_lead_id",
                                    None,
                                )

                            except AIAnalysisError as exc:

                                st.error(
                                    f"AI analysis failed: {exc}"
                                )

                            except Exception as exc:

                                st.error(
                                    f"Could not complete or save the analysis: {exc}"
                                )


# --------------------------------------------------
# 11. DISPLAY LATEST ANALYZED LEAD
# --------------------------------------------------

latest = st.session_state.get(
    "latest_result"
)

if latest:

    st.divider()

    st.success(
        f"Lead saved to database "
        f"(record #{latest['lead_id']})."
    )

    show_lead_result(
        latest["business"],
        latest["audit"],
        latest["analysis"],
        latest["scores"],
        latest.get("social"),
        record_id=latest["lead_id"],
    )


# --------------------------------------------------
# 12. DISPLAY SAVED LEAD
# --------------------------------------------------

loaded_id = st.session_state.get(
    "loaded_lead_id"
)

if loaded_id:

    saved_lead = get_lead(loaded_id)

    if saved_lead:

        st.divider()

        st.subheader(
            f"Saved lead: {saved_lead['business_name']}"
        )

        show_lead_result(
            saved_lead["business"],
            saved_lead["audit"],
            saved_lead["analysis"],
            saved_lead["scores"],
            saved_lead.get("social", {}),
            record_id=loaded_id,
        )

    else:

        st.error(
            "The selected saved lead could not be found."
        )


# --------------------------------------------------
# 13. FOOTER
# --------------------------------------------------

st.divider()

st.caption(
    "Agency Lead Intelligence · "
    "Use scores as prioritization hints only. "
    "Verify public evidence before contacting a business."
)
