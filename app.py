import os
from pathlib import Path

import streamlit as st
from dotenv import load_dotenv

from services.places_service import search_businesses, PlacesAPIError
from services.website_audit import audit_website
from services.ai_analysis import analyze_lead, AIAnalysisError
from services.report_generator import (
    generate_internal_report,
    generate_client_report,
)
from scoring.lead_scoring import score_lead
from database.db import init_db, save_lead, list_leads, get_lead


# --------------------------------------------------
# 1. LOAD ENVIRONMENT VARIABLES
# --------------------------------------------------

BASE_DIR = Path(__file__).resolve().parent
ENV_PATH = BASE_DIR / ".env"
load_dotenv(dotenv_path=ENV_PATH, override=True)


# --------------------------------------------------
# 2. STREAMLIT CONFIGURATION
# --------------------------------------------------

st.set_page_config(
    page_title="Agency Lead Intelligence",
    page_icon="🎯",
    layout="wide",
)

init_db()


# --------------------------------------------------
# 3. API CONFIGURATION
# --------------------------------------------------

ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY", "")
GOOGLE_MAPS_API_KEY = os.getenv("GOOGLE_MAPS_API_KEY", "")
CLAUDE_MODEL = "claude-sonnet-5-5"


# --------------------------------------------------
# 4. DISPLAY LEAD RESULT
# --------------------------------------------------

def show_lead_result(
    business: dict,
    audit: dict,
    analysis: dict,
    scores: dict,
    record_id=None,
):
    st.subheader(business.get("name", "Business"))
    st.write(business.get("address", ""))

    # Display lead scores
    c1, c2, c3 = st.columns(3)

    c1.metric(
        "Marketing opportunity",
        f"{scores['marketing_opportunity']}/100",
    )
    c2.metric(
        "Commercial fit",
        f"{scores['commercial_fit']}/100",
    )
    c3.metric(
        "Evidence confidence",
        f"{scores['evidence_confidence']}/100",
    )

    # AI summary
    st.markdown("### AI summary")
    st.write(analysis.get("business_summary", "No summary available."))

    # Findings
    st.markdown("### Findings")
    findings = analysis.get("findings", [])

    if not findings:
        st.info("No specific findings were returned.")

    for finding in findings:
        with st.expander(
            f"{finding.get('priority', 'N/A')} · "
            f"{finding.get('issue', 'Finding')}"
        ):
            st.write(f"**Category:** {finding.get('category', 'N/A')}")
            st.write(f"**Evidence:** {finding.get('evidence', 'N/A')}")
            st.write(
                f"**Recommended action:** "
                f"{finding.get('recommended_action', 'N/A')}"
            )

    # Website audit evidence
    st.markdown("### Website audit evidence")

    if not audit.get("url"):
        st.info(
            "No website is listed for this business. "
            "Website auditing was skipped. "
            "This may represent a website development opportunity."
        )
    elif not audit.get("fetch_success"):
        st.warning("A website URL was found, but it could not be audited.")
        if audit.get("error"):
            st.caption(f"Reason: {audit['error']}")
    else:
        st.success("Website audit completed successfully.")
        st.json(audit)

    # Generate reports OUTSIDE the if/elif/else block
    internal_html = generate_internal_report(
        business, audit, analysis, scores
    )
    client_html = generate_client_report(
        business, analysis
    )

    # Use the database record ID to create unique download button keys.
    # The fallback is used if this function is called without a record ID.
    business_id = (
        str(record_id)
        if record_id is not None
        else str(
            business.get("place_id")
            or business.get("name", "business").replace(" ", "_")
        )
    )

    # Download reports
    st.markdown("### Download reports")
    col1, col2 = st.columns(2)

    with col1:
        st.download_button(
            label="Download internal HTML report",
            data=internal_html,
            file_name="internal_report.html",
            mime="text/html",
            key=f"download_internal_{business_id}",
        )

    with col2:
        st.download_button(
            label="Download client-safe HTML report",
            data=client_html,
            file_name="client_report.html",
            mime="text/html",
            key=f"download_client_{business_id}",
        )


# --------------------------------------------------
# 5. MAIN APPLICATION TITLE
# --------------------------------------------------

st.title("🎯 Agency Lead Intelligence")
st.caption(
    "Discover local businesses, inspect public websites, "
    "and prioritize outreach with evidence."
)


# --------------------------------------------------
# 6. SIDEBAR
# --------------------------------------------------

# --------------------------------------------------
# 6. SIDEBAR - SAVED LEADS ONLY
# --------------------------------------------------

with st.sidebar:
    st.header("Saved leads")

    saved = list_leads()

    if saved:
        options = {
            f"{item['business_name']} · #{item['id']}": item["id"]
            for item in saved
        }

        selected_label = st.selectbox(
            "Open a saved lead",
            list(options.keys()),
        )

        if st.button("Load saved lead", use_container_width=True):
            st.session_state["loaded_lead_id"] = options[selected_label]
            st.session_state.pop("latest_result", None)

    else:
        st.caption("No saved leads yet.")


# --------------------------------------------------
# 7. CHECK API KEYS
# --------------------------------------------------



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
        st.error("Enter a business category and location.")

    elif not GOOGLE_MAPS_API_KEY:
        st.error("Google Maps API key is missing.")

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

            # Clear previous results when a new search is performed.
            st.session_state.pop("latest_result", None)
            st.session_state.pop("loaded_lead_id", None)

            if not businesses:
                st.info("No matching businesses were returned.")

        except PlacesAPIError as exc:
            st.error(str(exc))


# --------------------------------------------------
# 10. DISPLAY DISCOVERED BUSINESSES
# --------------------------------------------------

business_results = st.session_state.get("business_results", [])

if business_results:
    st.subheader("Discovered businesses")

    for index, business in enumerate(business_results):
        with st.container(border=True):
            col1, col2 = st.columns([4, 1])

            with col1:
                st.markdown(f"**{business['name']}**")
                st.caption(business.get("address", ""))

                st.write(
                    f"Rating: {business.get('rating') or 'N/A'} "
                    f"· Reviews: {business.get('user_rating_count') or 0}"
                )

                st.write(
                    business.get("website") or "No website listed"
                )

            with col2:
                if st.button(
                    "Analyze",
                    key=f"analyze_{index}",
                    type="primary",
                ):
                    if not ANTHROPIC_API_KEY:
                        st.error("Anthropic API key is missing.")

                    else:
                        with st.spinner(
                            f"Auditing and analyzing {business['name']}..."
                        ):
                            audit = audit_website(
                                business.get("website") or ""
                            )

                            try:
                                analysis_model = analyze_lead(
                                    ANTHROPIC_API_KEY,
                                    CLAUDE_MODEL,
                                    business,
                                    audit,
                                )

                                analysis = analysis_model.model_dump()

                                scores = score_lead(
                                    business,
                                    audit,
                                    analysis,
                                )

                                lead_id = save_lead(
                                    business,
                                    audit,
                                    analysis,
                                    scores,
                                )

                                st.session_state["latest_result"] = {
                                    "business": business,
                                    "audit": audit,
                                    "analysis": analysis,
                                    "scores": scores,
                                    "lead_id": lead_id,
                                }

                                # Clear a previously loaded saved record.
                                st.session_state.pop(
                                    "loaded_lead_id", None
                                )

                            except AIAnalysisError as exc:
                                st.error(str(exc))


# --------------------------------------------------
# 11. DISPLAY LATEST ANALYZED LEAD
# --------------------------------------------------

latest = st.session_state.get("latest_result")

if latest:
    st.divider()
    st.success(
        f"Lead saved to database (record #{latest['lead_id']})."
    )

    show_lead_result(
        latest["business"],
        latest["audit"],
        latest["analysis"],
        latest["scores"],
        record_id=latest["lead_id"],
    )


# --------------------------------------------------
# 12. DISPLAY SAVED LEAD
# --------------------------------------------------

loaded_id = st.session_state.get("loaded_lead_id")

if loaded_id:
    saved_lead = get_lead(loaded_id)

    if saved_lead:
        st.divider()
        st.subheader(f"Saved lead: {saved_lead['business_name']}")

        show_lead_result(
            saved_lead["business"],
            saved_lead["audit"],
            saved_lead["analysis"],
            saved_lead["scores"],
            record_id=loaded_id,
        )
    else:
        st.error("The selected saved lead could not be found.")


# --------------------------------------------------
# 13. FOOTER
# --------------------------------------------------

st.divider()
st.caption(
    "Use the scores as prioritization hints only. "
    "Review evidence before contacting a business."
)
