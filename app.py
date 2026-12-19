import os
import re
import json
from pathlib import Path
from datetime import datetime
from urllib.parse import urlparse

import streamlit as st
from dotenv import load_dotenv

from services.places_service import (
    search_businesses,
    get_business_details,
    PlacesAPIError,
)
from services.social_discovery import discover_social_profiles
from services.website_audit import audit_website
from services.ai_analysis import analyze_lead, AIAnalysisError
from services.report_generator import (
    generate_internal_report,
    generate_client_report,
)
from scoring.lead_scoring import score_lead
from database.db import (
    init_db,
    save_lead,
    list_leads,
    search_saved_leads,
    record_discoveries,
    get_lead,
)


# =========================================================
# 1. CONFIGURATION
# =========================================================

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env", override=True)

st.set_page_config(
    page_title="Agency Lead Intelligence",
    page_icon="🎯",
    layout="wide",
    initial_sidebar_state="expanded",
)

init_db()

ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY", "").strip()
GOOGLE_MAPS_API_KEY = os.getenv("GOOGLE_MAPS_API_KEY", "").strip()

CLAUDE_MODEL = os.getenv(
    "CLAUDE_MODEL",
    "claude-sonnet-5-5",
)

ANALYSIS_STEPS = [
    "Business Overview",
    "Industry Best-Practice Comparison",
    "Google Business Profile Audit",
    "Website & Social Media Analysis",
    "AI Findings & Recommendations",
    "Lead Scores",
    "Reports",
]

DEFAULT_STATE = {
    "business_results": [],
    "last_search_query": "",
    "latest_result": None,
    "analysis_step": 0,
}

for key, value in DEFAULT_STATE.items():
    if key not in st.session_state:
        st.session_state[key] = value


# =========================================================
# 2. GENERAL HELPERS
# =========================================================

def safe_dict(value):
    return value if isinstance(value, dict) else {}


def safe_list(value):
    return value if isinstance(value, list) else []


def to_dict(value):
    if isinstance(value, dict):
        return value
    if isinstance(value, str):
        try:
            parsed = json.loads(value)
            return parsed if isinstance(parsed, dict) else {}
        except (ValueError, TypeError):
            return {}
    if value is None:
        return {}
    if hasattr(value, "model_dump"):
        try:
            return value.model_dump(mode="json")
        except Exception:
            pass
    if hasattr(value, "dict"):
        try:
            return value.dict()
        except Exception:
            pass
    if hasattr(value, "__dict__"):
        try:
            return {
                key: item
                for key, item in vars(value).items()
                if not key.startswith("_")
            }
        except Exception:
            pass
    return {}


def has_value(value):
    return value is not None and value != "" and value != [] and value != {}


def format_value(value):
    if value is None or value == "":
        return "Not returned by data source"
    if isinstance(value, bool):
        return "Yes" if value else "No"
    if isinstance(value, dict):
        parts = []
        for key, item in value.items():
            if has_value(item):
                parts.append(
                    f"{str(key).replace('_', ' ').title()}: {format_value(item)}"
                )
        return "; ".join(parts) if parts else "Not returned by data source"
    if isinstance(value, list):
        formatted = [format_value(item) for item in value if has_value(item)]
        return ", ".join(formatted) if formatted else "Not returned by data source"
    return str(value)


def safe_url(value):
    if not isinstance(value, str):
        return None
    value = value.strip()
    if not value or any(ord(char) < 32 for char in value):
        return None
    try:
        parsed = urlparse(value)
        if parsed.scheme.lower() not in ("http", "https"):
            return None
        if not parsed.hostname:
            return None
        if parsed.username or parsed.password:
            return None
        _ = parsed.port
        return value
    except (ValueError, TypeError):
        return None


def display_link(label, url):
    valid_url = safe_url(url)
    if valid_url:
        st.link_button(label, valid_url)


def safe_filename(value):
    value = str(value or "business")
    value = re.sub(r"[^A-Za-z0-9_-]+", "_", value)
    return value[:80].strip("_") or "business"


def show_status(label, value):
    st.write(f"**{label}:** {format_value(value)}")


def show_items(items, empty_message):
    if isinstance(items, str):
        items = [items]
    items = safe_list(items)
    if not items:
        st.info(empty_message)
        return
    for item in items:
        if isinstance(item, dict):
            text = (
                item.get("action")
                or item.get("recommendation")
                or item.get("observation")
                or item.get("issue")
                or item.get("strength")
                or format_value(item)
            )
            st.write(f"• {text}")
        else:
            st.write(f"• {item}")


def format_opening_hours(value):
    if not has_value(value):
        return "Not returned by Google Places"
    if isinstance(value, str):
        return value
    if isinstance(value, list):
        return "\n".join(str(item) for item in value)
    if isinstance(value, dict):
        descriptions = (
            value.get("weekdayDescriptions")
            or value.get("weekday_descriptions")
            or value.get("weekday_text")
            or value.get("weekdayText")
        )
        if isinstance(descriptions, list) and descriptions:
            return "\n".join(str(item) for item in descriptions)
    return format_value(value)


def format_rating(business):
    rating = business.get("rating")
    count = business.get("user_rating_count")
    if rating is None and count is None:
        return "Not returned by Google Places"
    if rating is None:
        return f"{count} ratings"
    if count is None:
        return f"{rating}/5"
    return f"{rating}/5 ({count} ratings)"


def get_business_name(record):
    record = to_dict(record)
    business = to_dict(record.get("business"))
    return (
        record.get("business_name")
        or business.get("name")
        or record.get("name")
        or "Business"
    )


def merge_business_data(existing, refreshed):
    existing = dict(to_dict(existing))
    refreshed = to_dict(refreshed)
    for key, value in refreshed.items():
        if has_value(value):
            existing[key] = value
    return existing


def get_saved_business(record):
    record = to_dict(record)
    business = to_dict(record.get("business") or record.get("business_json"))
    column_mapping = {
        "place_id": ("place_id",),
        "name": ("business_name", "name"),
        "address": ("address",),
        "website": ("website",),
        "rating": ("rating",),
        "user_rating_count": ("user_rating_count", "review_count"),
        "phone": ("phone",),
        "google_maps_uri": ("google_maps_uri",),
        "primary_type": ("primary_type",),
    }
    for business_key, possible_columns in column_mapping.items():
        if has_value(business.get(business_key)):
            continue
        for column in possible_columns:
            if has_value(record.get(column)):
                business[business_key] = record[column]
                break
    return business


def normalize_saved_record(record):
    record = to_dict(record)
    if not record:
        return {}
    return {
        "business": get_saved_business(record),
        "audit": to_dict(record.get("audit") or record.get("audit_json")),
        "analysis": to_dict(record.get("analysis") or record.get("analysis_json")),
        "scores": to_dict(record.get("scores") or record.get("scores_json")),
        "social": to_dict(record.get("social") or record.get("social_json")),
        "competitor_data": {},
        "website_research": to_dict(
            record.get("website_research") or record.get("website_research_json")
        ),
        "lead_id": record.get("id") or record.get("lead_id"),
        "created_at": (
            record.get("created_at")
            or record.get("updated_at")
            or record.get("last_analyzed_at")
        ),
        "analysed_at": (
            record.get("last_analyzed_at") or record.get("created_at")
        ),
        "source": "saved",
    }


def clear_active_result():
    st.session_state["latest_result"] = None
    st.session_state["analysis_step"] = 0
    st.session_state.pop("loaded_lead_id", None)


def get_active_result():
    return st.session_state.get("latest_result")


def normalize_social_profiles(profiles):
    if isinstance(profiles, dict):
        return profiles
    if isinstance(profiles, list):
        normalized = {}
        for profile in profiles:
            if not isinstance(profile, dict):
                continue
            platform = str(profile.get("platform", "")).lower()
            if platform:
                normalized[platform] = profile
        return normalized
    return {}


def get_analysis_timestamp(result):
    return (
        result.get("analysed_at")
        or result.get("created_at")
        or result.get("analysis_timestamp")
    )


# =========================================================
# 3. PENDING DATA
# =========================================================

def make_pending_website_research(business):
    website = safe_url(business.get("website"))
    if website:
        return {
            "verification_status": "Needs Review",
            "url": website,
            "source": "Google Places",
            "evidence": (
                "The URL was supplied by Google Places. "
                "Business ownership has not been independently verified."
            ),
        }
    return {
        "verification_status": "Not Found",
        "url": None,
        "source": "Google Places",
        "evidence": (
            "Google Places did not return a website URL. "
            "This does not prove that the business has no website."
        ),
    }


def make_pending_website_audit(website_research):
    return {
        "audit_status": "not_assessed",
        "fetch_success": False,
        "url": website_research.get("url"),
        "error": (
            "Website inspection was not completed. "
            "No technical audit results are available."
        ),
    }


# =========================================================
# 4. SAVED BUSINESS RECORDS
# =========================================================

def open_lead(lead_id):
    try:
        selected_record = get_lead(lead_id)
        if not selected_record:
            st.warning("The requested saved business was not found.")
            return False
        result = normalize_saved_record(selected_record)
        business = to_dict(result.get("business"))
        place_id = business.get("place_id")
        if place_id and GOOGLE_MAPS_API_KEY:
            try:
                refreshed = get_business_details(GOOGLE_MAPS_API_KEY, place_id)
                business = merge_business_data(business, refreshed)
                result["business"] = business
            except Exception as exc:
                st.warning(
                    "Google Places refresh was unavailable. "
                    "Previously saved business information will be shown. "
                    f"Reason: {exc}"
                )
        if not business:
            st.warning(
                "This saved record does not contain business information. "
                "The database record may need recovery."
            )
            return False
        if not result.get("analysis"):
            st.warning(
                "This saved record does not contain an AI analysis. "
                "Only the available saved information can be displayed."
            )
        st.session_state["latest_result"] = result
        st.session_state["analysis_step"] = 0
        st.session_state["loaded_lead_id"] = lead_id
        return True
    except Exception as exc:
        st.error(f"Could not open saved business: {exc}")
        return False


# =========================================================
# 5. STYLING (PALETTE: #22333B, #5E8B7E, #C7A17A)
# =========================================================

st.markdown(
    """
    <style>
    :root {
        --bg: #22333B;
        --surface: #2A3E47;
        --surface-2: #324952;
        --border: #3F5A65;
        --text: #F4F7F6;
        --muted: #A8BAB4;
        --accent: #5E8B7E;
        --accent-warm: #C7A17A;
        --accent-soft: rgba(94, 139, 126, 0.20);
    }
    html, body, [class*="css"] {
        font-family: "Inter", "Segoe UI", system-ui, -apple-system, sans-serif;
        color: var(--text);
    }
    .stApp {
        background: var(--bg);
    }
    .block-container {
        padding-top: 1.8rem;
        padding-bottom: 3rem;
        max-width: 1500px;
    }
    .hero {
        background: linear-gradient(120deg, #1B2A31 0%, #22333B 35%, #5E8B7E 100%);
        padding: 2.2rem 2.4rem;
        border-radius: 18px;
        color: #ffffff;
        margin-bottom: 2rem;
        box-shadow: 0 10px 30px rgba(0,0,0,0.35);
        border: 1px solid var(--border);
        border-bottom: 4px solid var(--accent-warm);
        position: relative;
        overflow: hidden;
    }
    .hero::after {
        content: "";
        position: absolute;
        right: -50px;
        top: -50px;
        width: 200px;
        height: 200px;
        border-radius: 50%;
        background: rgba(199, 161, 122, 0.18);
    }
    .hero-eyebrow {
        font-size: 11px;
        letter-spacing: 0.14em;
        text-transform: uppercase;
        color: #C7A17A;
        font-weight: 700;
        margin-bottom: 6px;
    }
    .hero h1 {
        color: #ffffff;
        font-size: 2rem;
        font-weight: 700;
        margin: 0 0 8px 0;
        line-height: 1.2;
        position: relative;
        z-index: 1;
    }
    .hero p {
        color: #DDE8E4;
        font-size: 0.95rem;
        margin: 0;
        max-width: 640px;
        line-height: 1.55;
        position: relative;
        z-index: 1;
    }
    h2, h3 {
        color: var(--text) !important;
        font-weight: 650 !important;
    }
    h2 {
        font-size: 1.55rem !important;
        margin-top: 0.4rem !important;
    }
    .section-title {
        font-size: 1.55rem;
        font-weight: 650;
        color: var(--text);
        margin: 0 0 4px 0;
    }
    .section-sub {
        font-size: 0.9rem;
        color: var(--muted);
        margin: 0 0 18px 0;
    }
    div[data-testid="stForm"] {
        background: var(--surface);
        border: 1px solid var(--border);
        border-radius: 14px;
        padding: 1.4rem 1.4rem 0.6rem 1.4rem;
        box-shadow: 0 4px 16px rgba(0, 0, 0, 0.25);
    }
    div[data-testid="stForm"] label {
        font-size: 0.85rem !important;
        font-weight: 600 !important;
        color: var(--text) !important;
    }
    div[data-testid="stForm"] input {
        background: var(--surface-2) !important;
        border: 1px solid var(--border) !important;
        border-radius: 10px !important;
        padding: 0.7rem 0.9rem !important;
        font-size: 0.9rem !important;
        color: var(--text) !important;
    }
    div[data-testid="stForm"] input::placeholder {
        color: #8FA5A0 !important;
        font-size: 0.82rem;
    }
    div[data-testid="stForm"] input:focus {
        border-color: var(--accent) !important;
        box-shadow: 0 0 0 3px var(--accent-soft) !important;
    }
    div[data-testid="stSlider"] [data-baseweb="slider"] div[role="slider"] {
        background: var(--accent) !important;
        border: 2px solid #ffffff !important;
        box-shadow: 0 0 0 4px var(--accent-soft) !important;
    }
    button[kind="primary"] {
        background: linear-gradient(90deg, #4E7A6E, #5E8B7E) !important;
        color: #0E1A1F !important;
        font-weight: 700 !important;
        font-size: 0.95rem !important;
        border: none !important;
        border-radius: 10px !important;
        padding: 0.75rem 1.2rem !important;
        box-shadow: 0 6px 18px rgba(94, 139, 126, 0.30);
        transition: transform 0.12s ease, box-shadow 0.12s ease;
    }
    button[kind="primary"]:hover {
        transform: translateY(-1px);
        box-shadow: 0 10px 24px rgba(94, 139, 126, 0.42);
    }
    div[data-testid="stMetric"] {
        background: var(--surface);
        border: 1px solid var(--border);
        border-top: 3px solid var(--accent);
        padding: 0.9rem 1rem;
        border-radius: 12px;
    }
    div[data-testid="stMetric"] label {
        color: var(--muted) !important;
        font-size: 0.78rem !important;
    }
    section[data-testid="stSidebar"] {
        background: #1B2A31;
        border-right: 1px solid var(--border);
    }
    section[data-testid="stSidebar"] hr {
        border-color: var(--border);
        margin: 0.9rem 0;
    }
    section[data-testid="stSidebar"] input {
        background: var(--surface-2) !important;
        border: 1px solid var(--border) !important;
        border-radius: 8px !important;
        font-size: 0.82rem !important;
        color: var(--text) !important;
    }
    section[data-testid="stSidebar"] input::placeholder {
        color: #8FA5A0 !important;
        font-size: 0.78rem !important;
    }
    section[data-testid="stSidebar"] .stButton > button {
        width: 100%;
        text-align: left;
        background: var(--surface) !important;
        border: 1px solid var(--border) !important;
        border-radius: 10px !important;
        color: var(--text) !important;
        font-size: 0.82rem !important;
        font-weight: 500 !important;
        padding: 0.6rem 0.75rem !important;
        margin-bottom: 0.35rem !important;
    }
    section[data-testid="stSidebar"] .stButton > button:hover {
        border-color: var(--accent-warm) !important;
        background: var(--accent-soft) !important;
        color: #ffffff !important;
    }
    .app-footer {
        margin-top: 3rem;
        padding-top: 1.2rem;
        border-top: 1px solid var(--border);
        font-size: 0.78rem;
        color: var(--muted);
        line-height: 1.6;
    }

    /* ---------- WRAPPED HTML TABLES (readable in browser) ---------- */
    .wrap-table {
        width: 100%;
        overflow-x: auto;
        margin: 12px 0 20px;
        border: 1px solid var(--border);
        border-radius: 10px;
        background: var(--surface);
    }
    .wrap-table table {
        width: 100%;
        border-collapse: collapse;
        margin: 0;
        table-layout: auto;
    }
    .wrap-table th {
        background: #1B2A31;
        color: #C7A17A;
        font-size: 0.75rem;
        font-weight: 700;
        letter-spacing: 0.04em;
        text-transform: uppercase;
        padding: 10px 12px;
        text-align: left;
        border-bottom: 2px solid var(--accent);
        white-space: normal;
        vertical-align: top;
    }
    .wrap-table td {
        font-size: 0.83rem;
        color: var(--text);
        padding: 10px 12px;
        border-bottom: 1px solid var(--border);
        vertical-align: top;
        white-space: normal;
        overflow-wrap: anywhere;
        word-break: break-word;
        line-height: 1.45;
    }
    .wrap-table tr:nth-child(even) td {
        background: rgba(94, 139, 126, 0.05);
    }
    .wrap-table tr:last-child td {
        border-bottom: none;
    }
    .wrap-table a {
        color: #C7A17A;
        text-decoration: underline;
    }
    .wrap-table.compact td { font-size: 0.78rem; padding: 8px 10px; }
    .wrap-table.tight th { font-size: 0.7rem; padding: 8px 10px; }
    </style>
    """,
    unsafe_allow_html=True,
)


# =========================================================
# 5B. WRAPPED HTML TABLE RENDERER  (replaces st.dataframe)
# =========================================================

def render_table(rows, columns=None, compact=False, max_col_chars=None):
    """
    Render a list of dicts (or list of lists) as a wrapped HTML table.
    Long text wraps inside the cell instead of being truncated.
    """
    rows = safe_list(rows)
    if not rows:
        st.info("No data available for this table.")
        return

    # Detect structure
    first = rows[0]
    is_dict = isinstance(first, dict)

    if is_dict:
        if columns is None:
            columns = list(first.keys())
        header_html = "".join(f"<th>{escape_html(str(c))}</th>" for c in columns)
        body_rows = []
        for row in rows:
            cells = []
            for c in columns:
                val = row.get(c, "")
                val = escape_html(format_value(val))
                if max_col_chars and len(val) > max_col_chars:
                    val = val[: max_col_chars] + "…"
                cells.append(f"<td>{val}</td>")
            body_rows.append(f"<tr>{''.join(cells)}</tr>")
    else:
        # list of lists — headers supplied separately
        header_html = "".join(f"<th>{escape_html(str(c))}</th>" for c in (columns or []))
        body_rows = []
        for row in rows:
            cells = []
            for v in row:
                val = escape_html(format_value(v))
                if max_col_chars and len(val) > max_col_chars:
                    val = val[: max_col_chars] + "…"
                cells.append(f"<td>{val}</td>")
            body_rows.append(f"<tr>{''.join(cells)}</tr>")

    cls = "wrap-table compact" if compact else "wrap-table"
    st.markdown(
        f'<div class="{cls}"><table><thead><tr>{header_html}</tr></thead>'
        f'<tbody>{"".join(body_rows)}</tbody></table></div>',
        unsafe_allow_html=True,
    )


def escape_html(value):
    import html
    if value is None:
        return "Not returned"
    return html.escape(str(value), quote=True)


# =========================================================
# 6. SIDEBAR
# =========================================================

def show_sidebar():
    with st.sidebar:
        st.markdown(
            """
            <div style="padding: 0.3rem 0 0.9rem 0;">
                <h2 style="margin-bottom:2px; font-size:1.15rem; color:#F4F7F6;">
                    🎯 Agency Lead
                </h2>
                <p style="font-size:0.75rem; color:#A8BAB4; margin:0;">
                    Intelligence Platform
                </p>
            </div>
            """,
            unsafe_allow_html=True,
        )

        st.divider()

        with st.expander("📌 Previously Analysed Businesses", expanded=True):
            saved_search = st.text_input(
                "Search analysed businesses",
                placeholder="Search analysed businesses…",
                key="sidebar_saved_search",
                label_visibility="collapsed",
            )
            try:
                if saved_search.strip():
                    saved_businesses = search_saved_leads(saved_search.strip(), limit=100)
                else:
                    saved_businesses = list_leads()
                saved_businesses = safe_list(saved_businesses)
                if not saved_businesses:
                    st.info("No analysed businesses yet.")
                for lead in saved_businesses:
                    lead = to_dict(lead)
                    lead_id = lead.get("id") or lead.get("lead_id")
                    if lead_id is None:
                        continue
                    business_name = get_business_name(lead)
                    if st.button(
                        f"🏢 {business_name}",
                        key=f"sidebar_lead_{lead_id}",
                        width="stretch",
                    ):
                        if open_lead(lead_id):
                            st.rerun()
            except Exception as exc:
                st.warning(f"Could not load saved businesses: {exc}")

        latest = safe_dict(st.session_state.get("latest_result"))
        if latest:
            latest_business = safe_dict(latest.get("business"))
            st.divider()
            st.markdown("**Currently selected**")
            st.caption(latest_business.get("name", "Business"))
            if st.button("Open Current Analysis", width="stretch"):
                st.session_state["analysis_step"] = 0
                st.rerun()


# =========================================================
# 7. BUSINESS OVERVIEW
# =========================================================

def build_business_overview_rows(business):
    business = safe_dict(business)
    primary_type = (
        business.get("primary_type_display_name") or business.get("primary_type")
    )
    primary_normalized = str(primary_type or "").lower().replace(" ", "_")
    categories = []
    for category in safe_list(business.get("business_types")):
        category = str(category)
        if category.lower() == primary_normalized:
            continue
        categories.append(category.replace("_", " ").title())
    photos = safe_list(business.get("photos"))
    photo_information = (
        f"{len(photos)} photo reference(s) returned by Google Places"
        if photos
        else "No photo references returned by Google Places"
    )
    rows = [
        ("Business Name", business.get("name")),
        ("Primary Category", primary_type),
        ("Other Categories", ", ".join(categories) if categories else None),
        ("Rating & Reviews", format_rating(business)),
        ("Full Address", business.get("address")),
        ("Short Address", business.get("short_address")),
        ("Phone Number", business.get("phone")),
        ("International Phone", business.get("international_phone")),
        ("Website", business.get("website")),
        ("Business Description", business.get("editorial_summary")),
        ("Price Level", business.get("price_level")),
        ("Business Status", business.get("business_status")),
        ("Regular Opening Hours", format_opening_hours(business.get("opening_hours"))),
        ("Current Opening Hours", format_opening_hours(business.get("current_opening_hours"))),
        ("Payment Options", business.get("payment_options")),
        ("Parking Options", business.get("parking_options")),
        ("Accessibility Options", business.get("accessibility_options")),
        ("Amenities / Business Attributes", business.get("amenities")),
        ("Photos", photo_information),
        ("Google Maps", business.get("google_maps_uri")),
        ("Google Maps Directions", business.get("google_maps_directions_uri")),
        ("Latitude", business.get("latitude")),
        ("Longitude", business.get("longitude")),
        ("Data Source", business.get("data_source")),
    ]
    return [
        {"Listing Attribute": label, "Business Information": format_value(value)}
        for label, value in rows
    ]


def show_business_overview(business):
    business = safe_dict(business)
    st.markdown("### Business Overview")
    st.caption("Single-business listing information collected from Google Places.")

    rows = build_business_overview_rows(business)
    render_table(rows, columns=["Listing Attribute", "Business Information"])

    website = safe_url(business.get("website"))
    if website:
        display_link("Open Listed Website", website)
        st.caption(
            "The URL was supplied by Google Places. "
            "Business ownership has not been independently verified."
        )
    display_link("View Google Maps Listing", business.get("google_maps_uri"))
    display_link("Get Directions", business.get("google_maps_directions_uri"))

    photos = safe_list(business.get("photos"))
    if photos:
        with st.expander("Google Places Photo Information"):
            st.write(f"Google Places returned {len(photos)} photo reference(s).")
            for index, photo in enumerate(photos, start=1):
                photo = safe_dict(photo)
                st.write(
                    f"Photo {index}: "
                    f"{photo.get('widthPx', 'Width not supplied')} × "
                    f"{photo.get('heightPx', 'Height not supplied')}"
                )
                attributions = safe_list(photo.get("authorAttributions"))
                if attributions:
                    st.write("Photo attribution:")
                    show_items(attributions, "No attribution information returned.")


# =========================================================
# 8. GOOGLE BUSINESS PROFILE AUDIT
# =========================================================

def show_google_profile_audit(business):
    business = safe_dict(business)
    st.markdown("### Google Business Profile Audit")
    st.write(
        "This assessment examines the business information returned "
        "by Google Places. It does not claim access to private "
        "Google Business Profile settings."
    )

    sections = [
        ("Identity", [
            ("Business Name", business.get("name")),
            ("Primary Category", business.get("primary_type_display_name") or business.get("primary_type")),
            ("Other Categories", business.get("business_types")),
            ("Business Address", business.get("address")),
            ("Business Status", business.get("business_status")),
        ]),
        ("Contact", [
            ("Phone Number", business.get("phone")),
            ("Website", business.get("website")),
            ("Google Maps Listing", business.get("google_maps_uri")),
            ("Directions Link", business.get("google_maps_directions_uri")),
        ]),
        ("Reputation", [
            ("Rating", business.get("rating")),
            ("Rating Count", business.get("user_rating_count")),
            ("Review Data", business.get("reviews")),
            ("Business Description", business.get("editorial_summary")),
            ("Photos", business.get("photos")),
        ]),
        ("Business Information", [
            ("Regular Opening Hours", format_opening_hours(business.get("opening_hours"))),
            ("Current Opening Hours", format_opening_hours(business.get("current_opening_hours"))),
            ("Price Level", business.get("price_level")),
            ("Payment Options", business.get("payment_options")),
        ]),
        ("Facilities", [
            ("Parking Options", business.get("parking_options")),
            ("Accessibility Options", business.get("accessibility_options")),
            ("Amenities / Business Attributes", business.get("amenities")),
        ]),
    ]

    all_checks = [(s, l, v) for s, checks in sections for l, v in checks]
    available_count = sum(1 for _, _, v in all_checks if has_value(v))
    total_count = len(all_checks)

    col1, col2, col3 = st.columns(3)
    col1.metric("Information Areas", total_count)
    col2.metric("Information Returned", available_count)
    col3.metric("Not Returned", total_count - available_count)

    st.caption(
        "These counts describe data availability in this API response. "
        "They are not a Google ranking score or a measure of listing quality."
    )

    table_rows = []
    for section, checks in sections:
        for label, value in checks:
            table_rows.append({
                "Section": section,
                "Listing Element": label,
                "Observed Information": format_value(value),
                "Data Status": "Information returned" if has_value(value) else "Not returned",
                "Interpretation": (
                    "Available in Google Places response"
                    if has_value(value)
                    else "Cannot assess from available API response"
                ),
            })

    st.markdown("#### Google Listing Information Assessment")
    render_table(
        table_rows,
        columns=["Section", "Listing Element", "Observed Information", "Data Status", "Interpretation"],
        compact=True,
    )

    for section, checks in sections:
        with st.expander(f"{section} — Detailed Assessment"):
            rows = [
                {
                    "Element": label,
                    "Current Data": format_value(value),
                    "Availability": "Returned" if has_value(value) else "Not returned",
                }
                for label, value in checks
            ]
            render_table(rows, columns=["Element", "Current Data", "Availability"], compact=True)

    st.markdown("#### Audit Scope and Limitations")
    st.info(
        "Google Places API data is used for this assessment. "
        "A missing field does not prove that the information "
        "is absent from the live Google Business Profile."
    )
    show_items(
        [
            "This API response does not expose every Google Business Profile setting.",
            "It does not confirm whether the owner has claimed or verified the listing.",
            "It does not establish the completeness of every category or service.",
            "It does not independently verify business ownership of the website.",
            "It does not measure local search rankings or Google Maps ranking position.",
            "It does not establish whether the business responds to every customer review.",
            "It does not establish whether all customer-facing information is currently accurate.",
        ],
        "No limitations available.",
    )


# =========================================================
# 9. INDUSTRY BEST-PRACTICE COMPARISON
# =========================================================

def show_industry_audit(analysis):
    st.markdown("### Industry Best-Practice Comparison")
    industry_audit = safe_dict(safe_dict(analysis).get("industry_audit"))
    if not industry_audit:
        st.info("Industry audit has not been generated.")
        return

    findings = safe_list(industry_audit.get("findings"))
    show_status("Industry", industry_audit.get("industry"))
    show_status("Audit Status", industry_audit.get("audit_status"))
    if not findings:
        st.info("No industry audit findings were returned.")
        return

    table_rows = []
    for finding in findings:
        finding = safe_dict(finding)
        if not finding:
            continue
        table_rows.append({
            "Audit Area": format_value(finding.get("area")),
            "Industry Best Practice": format_value(finding.get("best_practice")),
            "Assessment": format_value(finding.get("status")),
            "Actual Status": format_value(finding.get("actual_status")),
            "Evidence": format_value(finding.get("evidence")),
            "Gap": format_value(finding.get("gap")),
            "Priority": format_value(finding.get("priority")),
            "Recommendation": format_value(finding.get("recommendation")),
        })

    st.markdown("#### Industry Audit Comparison Table")
    render_table(
        table_rows,
        columns=[
            "Audit Area",
            "Industry Best Practice",
            "Assessment",
            "Actual Status",
            "Evidence",
            "Gap",
            "Priority",
            "Recommendation",
        ],
        compact=True,
    )

    st.markdown("#### Detailed Audit Findings")
    for finding in findings:
        finding = safe_dict(finding)
        if not finding:
            continue
        area = finding.get("area", "Audit area")
        priority = finding.get("priority", "Not specified")
        with st.expander(f"{priority} · {area}"):
            show_status("Industry Best Practice", finding.get("best_practice"))
            show_status("Actual Business Condition", finding.get("actual_status"))
            show_status("Assessment", finding.get("status"))
            show_status("Evidence", finding.get("evidence"))
            show_status("Evidence Type", finding.get("evidence_type"))
            show_status("Identified Gap", finding.get("gap"))
            show_status("Business Impact", finding.get("impact"))
            show_status("Recommended Solution", finding.get("recommendation"))
            display_link("View Evidence Source", finding.get("source_url"))

    limitations = safe_list(industry_audit.get("limitations"))
    if limitations:
        with st.expander("Industry Audit Limitations"):
            show_items(limitations, "No limitations supplied.")


# =========================================================
# 10. WEBSITE AUDIT
# =========================================================

def show_audit_table(audit, fields, first_column):
    rows = []
    for label, key in fields:
        value = audit.get(key)
        if value is not None:
            rows.append({first_column: label, "Observed Result": format_value(value)})
    if rows:
        render_table(rows, columns=[first_column, "Observed Result"], compact=True)
    else:
        st.info("No data was returned for these checks.")


def show_website_audit(audit, website_research):
    st.markdown("### Website Analysis")
    audit = safe_dict(audit)
    website_research = safe_dict(website_research)
    website_url = website_research.get("url") or audit.get("url")

    st.markdown("**Website Discovery**")
    show_status("Website URL", website_url)
    show_status("Discovery Source", website_research.get("source"))
    show_status("Verification Status", website_research.get("verification_status"))
    show_status("Verification Evidence", website_research.get("evidence"))

    valid_website = safe_url(website_url)
    if valid_website:
        display_link("Open Listed Website", valid_website)

    st.divider()

    if not valid_website:
        st.info(
            "No usable website URL was returned by Google Places. "
            "No technical website audit has been performed. "
            "This does not prove that the business has no website."
        )
        return

    if not audit:
        st.info("No website audit result is available.")
        return

    if audit.get("fetch_success") is not True:
        st.warning(
            "The website could not be successfully inspected. "
            "This does not prove that the website is broken or has poor SEO."
        )
        show_status("Audit Status", audit.get("audit_status"))
        show_status("Error Type", audit.get("error_type"))
        show_status("Inspection Result", audit.get("user_message") or audit.get("error"))
        if audit.get("http_status") is not None:
            show_status("HTTP Status", audit.get("http_status"))
        st.info(
            "Technical metrics are hidden because the page "
            "was not successfully inspected."
        )
        return

    st.success("The supplied website URL was successfully accessed and inspected.")
    if website_research.get("verification_status") != "Verified":
        st.warning(
            "The inspected URL has not been independently verified "
            "as an official business-owned website."
        )
    st.caption(
        "This is an automated homepage-only inspection. "
        "It does not represent a complete website crawl "
        "or a Google ranking assessment."
    )

    st.markdown("#### Technical Overview")
    overview_fields = [
        ("HTTP Status", "http_status"),
        ("Response Time", "response_time_seconds"),
        ("HTTPS", "https"),
        ("Page Title", "title"),
        ("Word Count", "word_count"),
        ("Image Count", "image_count"),
    ]
    metrics = [(l, audit.get(k)) for l, k in overview_fields if audit.get(k) is not None]
    if metrics:
        columns = st.columns(min(3, len(metrics)))
        for index, (label, value) in enumerate(metrics):
            columns[index % len(columns)].metric(label, format_value(value))

    st.divider()

    st.markdown("#### SEO and Content Analysis")
    show_audit_table(
        audit,
        [
            ("Page Title", "title"),
            ("Title Length", "title_length"),
            ("Title Missing", "title_missing"),
            ("Meta Description", "meta_description"),
            ("Meta Description Length", "meta_description_length"),
            ("Meta Description Missing", "meta_description_missing"),
            ("H1 Count", "h1_count"),
            ("H1 Headings", "h1_text"),
            ("H2 Count", "h2_count"),
            ("H2 Headings", "h2_text"),
            ("H3 Count", "h3_count"),
            ("H3 Headings", "h3_text"),
            ("Single H1 Detected", "has_single_h1"),
            ("Heading Structure", "heading_structure"),
            ("Viewport Meta Tag", "has_viewport_meta"),
            ("Page Language", "page_language"),
            ("Charset Detected", "has_charset"),
            ("Canonical URL", "canonical_url"),
            ("Robots Meta Tag", "has_robots_meta"),
            ("Robots Directives", "robots_directives"),
            ("Visible Word Count", "word_count"),
            ("Main Content Word Count", "main_content_word_count"),
            ("Business Name Mentioned", "business_name_mentioned"),
            ("Location Mentions", "location_mentions"),
            ("Open Graph Metadata", "has_open_graph"),
            ("Twitter Card Metadata", "has_twitter_card"),
        ],
        "SEO Element",
    )

    st.divider()

    st.markdown("#### Image Analysis")
    show_audit_table(
        audit,
        [
            ("Total Images", "image_count"),
            ("Images With Alt Text", "images_with_alt"),
            ("Images Without Alt Attribute", "images_without_alt"),
            ("Alt Text Coverage", "image_alt_coverage"),
            ("Lazy Loaded Images", "lazy_loaded_images"),
            ("Images Without Dimensions", "images_without_dimensions"),
            ("Modern Image Formats", "modern_image_formats"),
        ],
        "Image Element",
    )

    st.divider()

    st.markdown("#### Link and Navigation Analysis")
    show_audit_table(
        audit,
        [
            ("Internal Link Count", "internal_link_count"),
            ("External Link Count", "external_link_count"),
            ("Navigation Detected", "has_navigation"),
            ("Phone Links", "phone_link_count"),
            ("Email Links", "email_link_count"),
            ("WhatsApp Links", "whatsapp_link_count"),
            ("Contact Page Link", "has_contact_page_link"),
            ("CTA Detected", "has_cta"),
            ("CTA Texts", "cta_texts"),
            ("Booking Signals", "has_booking_signals"),
            ("Booking Links", "booking_links"),
            ("Social Links Count", "social_links_count"),
        ],
        "Link Element",
    )

    with st.expander("View Discovered Social Links"):
        profiles = normalize_social_profiles(audit.get("social_profiles"))
        if not profiles:
            st.info("No social profile links were detected on the inspected homepage.")
        else:
            for platform, urls in profiles.items():
                st.markdown(f"**{platform.title()}**")
                if isinstance(urls, str):
                    urls = [urls]
                for url in safe_list(urls):
                    display_link(str(url), url)

    with st.expander("View Internal and External Links"):
        st.markdown("**Internal Links**")
        show_items(audit.get("internal_links"), "No internal links were detected.")
        st.markdown("**External Links**")
        show_items(audit.get("external_links"), "No external links were detected.")

    st.divider()

    st.markdown("#### Contact and Conversion Analysis")
    show_audit_table(
        audit,
        [
            ("Contact Form Detected", "has_contact_form"),
            ("Contact Form Count", "contact_form_count"),
            ("Contact Page Link", "has_contact_page_link"),
            ("Call-to-Action Detected", "has_cta"),
            ("Booking Signals", "has_booking_signals"),
            ("Booking Links", "booking_links"),
            ("Phone Links", "phone_link_count"),
            ("Email Links", "email_link_count"),
            ("WhatsApp Links", "whatsapp_link_count"),
            ("Address Signals", "has_address_signals"),
            ("Phone Signals", "has_phone_signals"),
        ],
        "Conversion Element",
    )

    st.divider()

    st.markdown("#### Structured Data and FAQ Analysis")
    show_audit_table(
        audit,
        [
            ("Structured Data Count", "structured_data_count"),
            ("Structured Data Types", "structured_data_types"),
            ("Local Business Schema", "has_local_business_schema"),
            ("FAQ Content", "has_faq_content"),
            ("FAQ Signals", "has_faq_signals"),
            ("FAQ Structured Data", "has_faq_schema"),
        ],
        "Element",
    )

    st.divider()

    st.markdown("#### Technical SEO and Security")
    show_audit_table(
        audit,
        [
            ("robots.txt Status", "robots_txt_status"),
            ("robots.txt URL", "robots_txt_url"),
            ("Sitemap Status", "sitemap_status"),
            ("Sitemap URLs Checked", "sitemap_urls"),
            ("HTTPS", "https"),
            ("Security Headers Present", "security_headers_present"),
            ("Security Headers Missing", "security_headers_missing"),
            ("Broken Internal Link Count", "broken_internal_link_count"),
            ("Internal Links Checked", "links_checked"),
        ],
        "Technical Element",
    )

    if audit.get("broken_internal_links"):
        with st.expander("View Sampled Internal Link Errors"):
            broken = audit.get("broken_internal_links")
            if isinstance(broken, list) and broken:
                render_table(broken, compact=True)
            else:
                show_items(broken, "No sampled link errors.")

    st.divider()

    st.markdown("#### Audit Warnings")
    warnings = safe_list(audit.get("audit_warnings")) or safe_list(audit.get("warnings"))
    if warnings:
        show_items(warnings, "No audit warnings were returned.")
    else:
        st.success("No automated audit warnings were returned for the inspected checks.")

    with st.expander("Additional Technical Details"):
        technical_details = [
            ("Audit Scope", "audit_scope"),
            ("Audit Method", "audit_method"),
            ("Audit Status", "audit_status"),
            ("Original URL", "url"),
            ("Final URL", "final_url"),
            ("Redirected", "redirected"),
            ("HTTP Status", "http_status"),
            ("Content Type", "content_type"),
            ("HTML Size (Bytes)", "html_size_bytes"),
            ("Content Truncated", "content_truncated"),
            ("Response Time (Seconds)", "response_time_seconds"),
            ("Audit Timestamp", "audit_timestamp"),
            ("Evidence Based", "evidence_based"),
            ("User Message", "user_message"),
        ]
        for label, key in technical_details:
            if audit.get(key) is not None:
                show_status(label, audit.get(key))
        st.markdown("**Visible Text Preview**")
        preview = audit.get("visible_text_preview", "")
        if preview:
            st.text(preview)
        else:
            st.info("No visible text preview was returned.")


# =========================================================
# 11. SOCIAL MEDIA ANALYSIS
# =========================================================

PLATFORM_LABELS = {
    "instagram": "Instagram",
    "facebook": "Facebook",
    "youtube": "YouTube",
    "linkedin": "LinkedIn",
    "tiktok": "TikTok",
    "x": "X",
}

SOCIAL_STATUS_LABELS = {
    "verified": "Verified official profile",
    "found_but_not_verified": "Discovered, not verified",
    "not_found": "Not found on inspected sources",
    "could_not_access": "Could not access inspected source",
    "not_assessed": "Not assessed",
}


def show_social_profiles(social):
    st.markdown("### Social Media Analysis")
    social = safe_dict(social)
    if not social:
        st.info("Social media discovery was not performed.")
        return

    show_status("Discovery Status", social.get("discovery_status"))
    show_status(
        "Discovery Method",
        social.get("discovery_method") or social.get("method"),
    )
    show_status("Pages Inspected", social.get("pages_inspected_count"))

    st.caption(
        "Website link inspection can identify social links placed "
        "on the inspected website. It does not independently search "
        "all social platforms or prove that no profile exists."
    )

    profiles = normalize_social_profiles(social.get("profiles"))

    for key, label in PLATFORM_LABELS.items():
        profile = safe_dict(profiles.get(key))
        with st.container(border=True):
            st.markdown(f"**{label}**")
            raw_status = str(profile.get("status", "not_assessed")).lower()
            show_status(
                "Status",
                SOCIAL_STATUS_LABELS.get(raw_status, raw_status.replace("_", " ").title()),
            )
            urls = profile.get("urls", [])
            if isinstance(urls, str):
                urls = [urls]
            urls = safe_list(urls)
            if not urls and profile.get("url"):
                urls = [profile.get("url")]
            valid_urls = []
            for url in urls:
                valid_url = safe_url(url)
                if valid_url and valid_url not in valid_urls:
                    valid_urls.append(valid_url)
            if valid_urls:
                for index, url in enumerate(valid_urls, start=1):
                    display_link(f"Open {label} Profile {index}", url)
            else:
                st.caption("No profile URL was found in the inspected sources.")
            show_status("Discovery Source", profile.get("source"))
            show_status("Verification Details", profile.get("verification"))
            show_status("Accessibility", profile.get("accessibility_status"))
            if profile.get("activity") is not None:
                show_status("Public Activity", profile.get("activity"))

    for warning in safe_list(social.get("warnings")):
        st.warning(str(warning))

    limitations = safe_list(social.get("discovery_limitations"))
    if limitations:
        with st.expander("Social Discovery Limitations"):
            show_items(limitations, "No limitations supplied.")


def show_website_and_social(audit, website_research, social):
    show_website_audit(audit, website_research)
    st.divider()
    show_social_profiles(social)


# =========================================================
# 12. AI FINDINGS AND RECOMMENDATIONS
# =========================================================

def show_ai_analysis(analysis):
    st.markdown("### AI Findings & Recommendations")
    analysis = safe_dict(analysis)

    st.markdown("#### Business Summary")
    st.write(analysis.get("business_summary", "No business summary was returned."))

    if analysis.get("overall_recommendation"):
        st.info(analysis["overall_recommendation"])

    if analysis.get("evidence_sufficiency"):
        st.markdown(f"**Evidence sufficiency:** `{analysis.get('evidence_sufficiency')}`")

    blocking_gaps = safe_list(analysis.get("blocking_gaps"))
    if blocking_gaps:
        st.markdown("#### Blocking Gaps")
        show_items(blocking_gaps, "No blocking gaps reported.")

    st.divider()

    st.markdown("#### What Is Working Well")
    show_items(
        analysis.get("detailed_strengths") or analysis.get("strengths"),
        "No specific strengths were returned.",
    )

    st.divider()

    st.markdown("#### What Needs Improvement")
    findings = safe_list(analysis.get("findings"))
    if not findings:
        st.info("No findings were returned.")

    priority_order = {"high": 0, "medium": 1, "low": 2}
    findings = sorted(
        findings,
        key=lambda item: priority_order.get(
            str(safe_dict(item).get("priority", "")).lower(), 3
        ),
    )

    for finding in findings:
        finding = safe_dict(finding)
        if not finding:
            continue
        priority = finding.get("priority", "Not specified")
        issue = finding.get("issue", "Finding")
        with st.expander(f"{priority} · {issue}"):
            show_status("Category", finding.get("category"))
            show_status("Evidence", finding.get("evidence"))
            show_status("Evidence Type", finding.get("evidence_type"))
            show_status("Business Impact", finding.get("business_impact"))
            show_status("Recommended Action", finding.get("recommended_action"))
            show_status("Confidence", finding.get("confidence"))
            show_status("Suggested KPI", finding.get("suggested_kpi"))
            display_link("View Evidence", finding.get("source_url"))

    st.divider()

    st.markdown("#### Recommended Agency Services")
    recommendations = safe_list(analysis.get("service_recommendations"))
    if recommendations:
        for recommendation in recommendations:
            recommendation = safe_dict(recommendation)
            if not recommendation:
                continue
            service = recommendation.get("service", "Recommended Service")
            with st.expander(service):
                show_status("Reason for Recommendation", recommendation.get("reason"))
                show_status("Expected Benefit", recommendation.get("expected_benefit"))
                show_items(
                    recommendation.get("related_findings"),
                    "No related findings supplied.",
                )
    else:
        show_items(
            analysis.get("suggested_services"),
            "No agency services were recommended.",
        )

    if analysis.get("outreach_angle"):
        st.divider()
        st.markdown("#### Suggested Agency Outreach Angle")
        st.write(analysis["outreach_angle"])

    with st.expander("Evidence Limitations and Data Gaps"):
        st.markdown("**Evidence Limitations**")
        show_items(analysis.get("evidence_limitations"), "No limitations supplied.")
        st.markdown("**Data Gaps**")
        show_items(analysis.get("data_gaps"), "No data gaps supplied.")


# =========================================================
# 13. LEAD SCORES
# =========================================================

def show_lead_scores(scores):
    st.markdown("### Lead Scores")
    scores = safe_dict(scores)

    score_fields = [
        ("Marketing Opportunity", "marketing_opportunity_score", "marketing_opportunity"),
        ("Commercial Fit", "commercial_fit_score", "commercial_fit"),
        ("Evidence Confidence", "evidence_confidence_score", "evidence_confidence"),
    ]

    columns = st.columns(3)
    for column, (label, primary_key, fallback_key) in zip(columns, score_fields):
        value = scores.get(primary_key)
        if value is None:
            value = scores.get(fallback_key)
        display_value = (
            f"{value}/100"
            if isinstance(value, (int, float)) and not isinstance(value, bool)
            else "N/A"
        )
        column.metric(label, display_value)

    st.caption(
        "Marketing Opportunity estimates observable improvement "
        "potential. Commercial Fit estimates agency suitability. "
        "Evidence Confidence reflects evidence reliability and "
        "completeness. These scores do not prove buying intent "
        "or available marketing budget."
    )

    if scores.get("partial_assessment"):
        st.warning(
            "Partial assessment: Marketing Opportunity was computed only over "
            "assessed factors. Excluded factors: "
            + ", ".join(str(x) for x in safe_list(scores.get("not_assessed_factors")))
        )

    st.divider()

    st.markdown("#### Score Explanations")
    for label, key in [
        ("Marketing Opportunity", "marketing_opportunity_reasons"),
        ("Commercial Fit", "commercial_fit_reasons"),
        ("Evidence Confidence", "evidence_confidence_reasons"),
    ]:
        st.markdown(f"**{label}**")
        reasons = scores.get(key)
        if reasons:
            show_items(reasons, "No score explanation was returned.")
        else:
            st.info("The scoring module did not return an explanation for this score.")

    st.divider()

    st.markdown("#### Score Breakdown")
    breakdown_keys = [
        ("Marketing Opportunity", "marketing_opportunity_breakdown"),
        ("Commercial Fit", "commercial_fit_breakdown"),
        ("Evidence Confidence", "evidence_confidence_breakdown"),
    ]

    found_breakdown = False
    for label, key in breakdown_keys:
        breakdown = scores.get(key)
        if not has_value(breakdown):
            continue
        found_breakdown = True
        st.markdown(f"**{label}**")
        if isinstance(breakdown, dict):
            rows = [
                {
                    "Factor": str(name).replace("_", " ").title(),
                    "Contribution / Result": (
                        "Not assessed (excluded)"
                        if value is None
                        else format_value(value)
                    ),
                }
                for name, value in breakdown.items()
            ]
            render_table(rows, columns=["Factor", "Contribution / Result"], compact=True)
        else:
            show_items(breakdown, "No breakdown details supplied.")

    if not found_breakdown:
        st.info("The scoring module did not return a score breakdown.")

    if scores.get("scoring_note"):
        st.caption(scores["scoring_note"])


# =========================================================
# 14. REPORTS
# =========================================================

def show_reports(business, audit, analysis, scores, social, record_id):
    st.markdown("### Download Reports")
    business = safe_dict(business)
    audit = safe_dict(audit)
    analysis = safe_dict(analysis)
    scores = safe_dict(scores)
    social = safe_dict(social)

    if not analysis:
        st.warning("There is no saved AI analysis available to generate reports.")
        return

    try:
        internal_html = generate_internal_report(
            business, audit, analysis, scores, social=social, competitor_data={}
        )
        client_html = generate_client_report(
            business, analysis, audit=audit, competitor_data={}, social=social
        )
        if not isinstance(internal_html, str) or not internal_html.strip():
            raise ValueError("Internal report generator returned empty content.")
        if not isinstance(client_html, str) or not client_html.strip():
            raise ValueError("Client report generator returned empty content.")
    except Exception as exc:
        st.error(f"Report generation failed: {exc}")
        return

    business_id = safe_filename(record_id or business.get("place_id") or business.get("name"))
    col1, col2 = st.columns(2)

    with col1:
        st.markdown("**Internal Agency Report**")
        st.write(
            "Internal research, business information, audit findings, "
            "scores, evidence and recommendations."
        )
        st.download_button(
            "Download Internal Report",
            data=internal_html,
            file_name=f"internal_report_{business_id}.html",
            mime="text/html",
            key=f"internal_{business_id}",
            width="stretch",
        )

    with col2:
        st.markdown("**Client Report**")
        st.write(
            "Business findings and improvement recommendations "
            "prepared for client presentation."
        )
        st.download_button(
            "Download Client Report",
            data=client_html,
            file_name=f"client_report_{business_id}.html",
            mime="text/html",
            key=f"client_{business_id}",
            width="stretch",
        )


# =========================================================
# 15. ANALYSIS PAGE
# =========================================================

def show_analysis_step(active):
    active = safe_dict(active)
    business = safe_dict(active.get("business"))
    audit = safe_dict(active.get("audit"))
    analysis = safe_dict(active.get("analysis"))
    scores = safe_dict(active.get("scores"))
    social = safe_dict(active.get("social"))
    website_research = safe_dict(active.get("website_research"))
    lead_id = active.get("lead_id")
    current_step = st.session_state.get("analysis_step", 0)
    current_step = max(0, min(current_step, len(ANALYSIS_STEPS) - 1))
    st.session_state["analysis_step"] = current_step

    st.markdown(f"## {business.get('name', 'Selected Business')}")
    st.caption(business.get("address", "Address not available"))
    if lead_id:
        st.caption(f"Research ID: {lead_id}")
    timestamp = get_analysis_timestamp(active)
    if timestamp:
        st.caption(f"Analysis date: {timestamp}")
    if active.get("save_error"):
        st.warning(
            "This analysis could not be saved to the database. "
            "It is still available in the current session. "
            f"Details: {active['save_error']}"
        )

    st.divider()
    st.progress((current_step + 1) / len(ANALYSIS_STEPS))
    st.caption(f"STEP {current_step + 1} OF {len(ANALYSIS_STEPS)}")
    st.markdown(f"## {ANALYSIS_STEPS[current_step]}")
    st.divider()

    if current_step == 0:
        show_business_overview(business)
    elif current_step == 1:
        show_industry_audit(analysis)
    elif current_step == 2:
        show_google_profile_audit(business)
    elif current_step == 3:
        show_website_and_social(audit, website_research, social)
    elif current_step == 4:
        show_ai_analysis(analysis)
    elif current_step == 5:
        show_lead_scores(scores)
    elif current_step == 6:
        show_reports(business, audit, analysis, scores, social, lead_id)

    st.divider()
    previous_col, middle_col, next_col = st.columns([1, 2, 1])

    with previous_col:
        if current_step > 0:
            if st.button("← Previous", width="stretch"):
                st.session_state["analysis_step"] -= 1
                st.rerun()
    with middle_col:
        st.caption(f"{current_step + 1} / {len(ANALYSIS_STEPS)} sections")
    with next_col:
        if current_step < len(ANALYSIS_STEPS) - 1:
            if st.button("Next →", type="primary", width="stretch"):
                st.session_state["analysis_step"] += 1
                st.rerun()
        else:
            st.success("You have reached the end of this analysis.")

    st.divider()
    col1, col2 = st.columns(2)
    with col1:
        if st.button("← Back to Search Results", width="stretch"):
            clear_active_result()
            st.rerun()
    with col2:
        if st.button("Start a New Search", width="stretch"):
            clear_active_result()
            st.session_state["business_results"] = []
            st.session_state["last_search_query"] = ""
            st.rerun()


# =========================================================
# 16. BUSINESS DISCOVERY
# =========================================================

def show_discover_page():
    st.markdown('<p class="section-title">Search Businesses</p>', unsafe_allow_html=True)
    st.markdown(
        '<p class="section-sub">Search for businesses by name, industry, '
        'category, city, PIN code, address or keywords.</p>',
        unsafe_allow_html=True,
    )

    with st.form("business_discovery_form"):
        query = st.text_input(
            "What business are you looking for?"
        )
        max_results = st.slider(
            "Maximum number of businesses",
            min_value=1,
            max_value=20,
            value=10,
        )
        st.write("")
        submitted = st.form_submit_button(
            "Search Businesses", type="primary", width="stretch"
        )

    if submitted:
        if not query.strip():
            st.error("Please enter a business search query.")
        elif not GOOGLE_MAPS_API_KEY:
            st.error("Google Maps API key is missing.")
        else:
            try:
                with st.spinner("Discovering businesses from Google Places..."):
                    businesses = search_businesses(
                        GOOGLE_MAPS_API_KEY, query.strip(), max_results
                    )
                results = [to_dict(business) for business in businesses]
                results = [business for business in results if business]
                st.session_state["business_results"] = results
                st.session_state["last_search_query"] = query.strip()
                clear_active_result()
                try:
                    record_discoveries(results, query.strip())
                except Exception as exc:
                    st.warning(f"Search history could not be saved: {exc}")
                if not results:
                    st.info(
                        "No matching businesses were returned. "
                        "Try a different search query."
                    )
            except PlacesAPIError as exc:
                st.error(str(exc))
            except Exception as exc:
                st.error(f"Business discovery failed: {exc}")

    results = safe_list(st.session_state.get("business_results"))
    if not results:
        return

    st.divider()
    st.markdown("## Search Results")
    total_results = len(results)
    with_website = sum(
        1 for business in results if safe_url(safe_dict(business).get("website"))
    )
    without_website = total_results - with_website

    col1, col2, col3 = st.columns(3)
    col1.metric("Businesses Found", total_results)
    col2.metric("Website Listed", with_website)
    col3.metric("No Website URL Listed", without_website)

    st.caption(
        "No Website URL Listed means Google Places did not return "
        "a website URL. It does not prove that the business has no website."
    )

    st.divider()
    st.markdown("### Select a Business to Analyse")

    for index, business in enumerate(results):
        business = safe_dict(business)
        place_id = business.get("place_id") or f"business_{index}"

        with st.container(border=True):
            col1, col2 = st.columns([4, 1])
            with col1:
                st.markdown(f"### {business.get('name', 'Business')}")
                show_status(
                    "Category",
                    business.get("primary_type_display_name")
                    or business.get("primary_type"),
                )
                show_status("Address", business.get("address"))
                st.write(f"⭐ {format_rating(business)}")
                show_status("Phone", business.get("phone"))
                if business.get("website"):
                    display_link("Open Listed Website", business.get("website"))
                else:
                    st.caption("No website URL listed by Google Places.")
                display_link("View on Google Maps", business.get("google_maps_uri"))
            with col2:
                if st.button(
                    "Analyse Business",
                    key=f"analyse_{place_id}",
                    type="primary",
                    width="stretch",
                ):
                    run_business_analysis(business)


# =========================================================
# 17. BUSINESS ANALYSIS WORKFLOW
# =========================================================

def run_business_analysis(business):
    business = safe_dict(business)
    if not ANTHROPIC_API_KEY:
        st.error("Anthropic API key is missing.")
        return
    if not business:
        st.error("Business information is unavailable.")
        return

    business_name = business.get("name", "Business")
    progress = st.progress(0)
    status = st.empty()

    try:
        status.info("Step 1/6 · Collecting full Google Places details")
        place_id = business.get("place_id")
        if place_id and GOOGLE_MAPS_API_KEY:
            try:
                detailed_business = get_business_details(GOOGLE_MAPS_API_KEY, place_id)
                business = merge_business_data(business, detailed_business)
            except PlacesAPIError as exc:
                st.warning(
                    "Full Place Details could not be retrieved. "
                    "Continuing with available search information. "
                    f"Reason: {exc}"
                )
        progress.progress(15)

        status.info("Step 2/6 · Collecting website information")
        website_research = make_pending_website_research(business)
        progress.progress(25)

        status.info("Step 3/6 · Inspecting the listed website")
        if website_research.get("url"):
            try:
                audit_result = audit_website(
                    website_research["url"],
                    business_name=business_name,
                    location=business.get("address", ""),
                )
                audit = to_dict(audit_result)
                if not audit:
                    audit = make_pending_website_audit(website_research)
                    audit["error"] = "Website audit returned no usable results."
            except Exception as exc:
                audit = make_pending_website_audit(website_research)
                audit["error"] = f"Website inspection failed: {exc}"
        else:
            audit = make_pending_website_audit(website_research)
        progress.progress(45)

        status.info("Step 4/6 · Checking available social profile links")
        try:
            social_result = discover_social_profiles(
                business_name=business_name,
                location=business.get("address", ""),
                website_url=website_research.get("url"),
            )
            social = to_dict(social_result)
            if not social:
                social = {
                    "business": business_name,
                    "discovery_status": "not_assessed",
                    "profiles": {},
                    "warnings": ["Social discovery returned no usable data."],
                }
        except Exception as exc:
            social = {
                "business": business_name,
                "discovery_status": "error",
                "profiles": {},
                "warnings": [f"Social media discovery failed: {exc}"],
            }
        progress.progress(60)

        status.info("Step 5/6 · Generating business and industry analysis")
        competitor_data = {}
        analysis_model = analyze_lead(
            ANTHROPIC_API_KEY,
            CLAUDE_MODEL,
            business,
            audit,
            social=social,
            competitor_data=competitor_data,
            website_research=website_research,
        )
        analysis = to_dict(analysis_model)
        if not analysis:
            raise AIAnalysisError("AI analysis returned no usable result.")
        progress.progress(80)

        status.info("Step 6/6 · Calculating lead scores")
        scores_result = score_lead(business, audit, analysis, social)
        scores = to_dict(scores_result)
        progress.progress(90)

        analysed_at = datetime.now().astimezone().isoformat(timespec="seconds")
        result = {
            "business": business,
            "audit": audit,
            "analysis": analysis,
            "scores": scores,
            "social": social,
            "competitor_data": {},
            "website_research": website_research,
            "lead_id": None,
            "analysed_at": analysed_at,
            "source": "new",
        }
        st.session_state["latest_result"] = result
        st.session_state["analysis_step"] = 0
        st.session_state.pop("loaded_lead_id", None)

        status.info("Saving research results")
        try:
            lead_id = save_lead(
                business=business,
                audit=audit,
                analysis=analysis,
                scores=scores,
                social=social,
                competitor_data={},
                search_query=st.session_state.get("last_search_query", ""),
                website_research=website_research,
            )
            result["lead_id"] = lead_id
            result["save_error"] = None
            st.session_state["latest_result"] = result
        except Exception as exc:
            result["save_error"] = str(exc)
            st.session_state["latest_result"] = result
            st.warning(
                "Analysis completed, but the database could not save it. "
                "The result is still available in this session. "
                f"Database error: {exc}"
            )

        progress.progress(100)
        status.success(f"Analysis completed for {business_name}.")
        st.rerun()

    except AIAnalysisError as exc:
        status.error(f"AI analysis failed: {exc}")
    except Exception as exc:
        status.error(f"Business analysis failed: {exc}")


# =========================================================
# 18. MAIN HEADER
# =========================================================

st.markdown(
    """
    <div class="hero">
        <div class="hero-eyebrow">AI-Powered Agency · Lead Intelligence</div>
        <h1>Agency Lead Intelligence</h1>
        <p>
            Discover real businesses, analyse their digital presence,
            identify marketing opportunities and qualify potential leads.
        </p>
    </div>
    """,
    unsafe_allow_html=True,
)


# =========================================================
# 19. SIDEBAR AND MAIN FLOW
# =========================================================

show_sidebar()
active = get_active_result()
if active:
    show_analysis_step(active)
else:
    show_discover_page()


# =========================================================
# 20. FOOTER
# =========================================================

st.markdown(
    """
    <div class="app-footer">
        <div><strong>Agency Lead Intelligence</strong> · AI-powered business research
        and digital growth opportunity discovery.</div>
        <div style="margin-top:6px;">
            Findings depend on the information returned by Google Places and the
            public sources successfully inspected. Unknown, unavailable or unverified
            information is not a confirmed business problem.
        </div>
    </div>
    """,
    unsafe_allow_html=True,
)