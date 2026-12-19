import json
from datetime import datetime, timezone
from html import escape
from urllib.parse import urlparse


# =========================================================
# 1. COLOR PALETTE & GENERAL HELPERS
# =========================================================

DARK_BG = "#22333B"
TEAL_ACCENT = "#5E8B7E"
SAND_ACCENT = "#C7A17A"
LIGHT_SURFACE = "#F4F7F6"
WHITE = "#FFFFFF"
TEXT_DARK = "#1B2A32"
TEXT_MUTED = "#6B7C85"


def _as_dict(data):
    if isinstance(data, dict):
        return data
    if hasattr(data, "model_dump"):
        try:
            r = data.model_dump(mode="json")
            return r if isinstance(r, dict) else {}
        except Exception:
            return {}
    if hasattr(data, "dict"):
        try:
            r = data.dict()
            return r if isinstance(r, dict) else {}
        except Exception:
            return {}
    return {}


def _e(value):
    if value is None or value == "":
        value = "Not available"
    if isinstance(value, bool):
        value = "Yes" if value else "No"
    elif isinstance(value, (dict, list, tuple)):
        value = json.dumps(value, ensure_ascii=False, default=str)
    return escape(str(value), quote=True)


def _items(value):
    if isinstance(value, list):
        return value
    if isinstance(value, tuple):
        return list(value)
    if isinstance(value, dict):
        return list(value.values())
    return []


def _first(data, *keys, default=None):
    data = _as_dict(data)
    for key in keys:
        value = data.get(key)
        if value is not None and value != "":
            return value
    return default


def _safe_url(value):
    if not isinstance(value, str):
        return None
    value = value.strip()
    if not value or any(ord(char) < 32 for char in value):
        return None
    try:
        parsed = urlparse(value)
        if (
            parsed.scheme.lower() not in ("http", "https")
            or not parsed.hostname
            or parsed.username
            or parsed.password
        ):
            return None
        _ = parsed.port
        return value
    except (ValueError, TypeError):
        return None


def _link(value, label=None):
    url = _safe_url(value)
    if not url:
        return _e(value)
    return (
        f'<a href="{escape(url, quote=True)}" target="_blank" rel="noopener noreferrer">'
        f"{_e(label or url)}</a>"
    )


def _list_text(value):
    if isinstance(value, dict):
        value = list(value.values())
    if not isinstance(value, (list, tuple)):
        return _e(value)
    cleaned = [str(item) for item in value if item is not None and str(item).strip()]
    return _e(", ".join(cleaned) if cleaned else "Not available")


def _priority(value):
    value = str(value or "Not specified").strip()
    css = value.lower()
    if css not in ("high", "medium", "low"):
        css = ""
    return f'<span class="tag {css}">{_e(value)}</span>'


def _status(value):
    css = ""
    lowered = str(value or "").lower()
    if "not assessed" in lowered or "unknown" in lowered:
        css = "medium"
    elif "needs improvement" in lowered:
        css = "high"
    elif "meets" in lowered:
        css = "low"
    return f'<span class="tag {css}">{_e(value)}</span>'


def _score(value):
    if value is None:
        return "Not computed"
    if isinstance(value, str) and value.strip().lower() in (
        "n/a", "not computed", "insufficient evidence",
    ):
        return "Not computed"
    try:
        number = float(value)
        if not 0 <= number <= 100:
            return "Not computed"
        return f"{int(number)}/100" if number.is_integer() else f"{number:.1f}/100"
    except (ValueError, TypeError):
        return "Not computed"


def _sufficiency_badge(value):
    raw = str(value or "unknown").lower()
    if raw == "sufficient":
        css, label = "low", "Sufficient evidence"
    elif raw == "partial":
        css, label = "medium", "Partial evidence"
    elif raw == "insufficient":
        css, label = "high", "Insufficient evidence"
    else:
        css, label = "medium", "Evidence not assessed"
    return f'<span class="tag {css}">{_e(label)}</span>'


def _format_hours(value):
    """Format Google Places opening hours dict into one line per day."""
    if not value:
        return "Not available"
    if isinstance(value, str):
        return _e(value)
    if isinstance(value, list):
        return "<br>".join(_e(v) for v in value)
    if isinstance(value, dict):
        descs = (
            value.get("weekdayDescriptions")
            or value.get("weekday_descriptions")
            or value.get("weekday_text")
            or value.get("weekdayText")
        )
        if isinstance(descs, list) and descs:
            return "<br>".join(_e(d) for d in descs)
    return _e(value)


# =========================================================
# 2. HTML TABLE HELPERS (FIXED WIDTH / WRAPPING)
# =========================================================

def _table(headers, rows, empty_message="No information available.", compact=False):
    rows = list(rows or [])
    if not rows:
        return f"<p class='muted'>{_e(empty_message)}</p>"

    header_html = "".join(f"<th>{_e(h)}</th>" for h in headers)
    body_html = []
    for row in rows:
        cells = "".join(
            f"<td>{c if c is not None else _e('Not available')}</td>"
            for c in row
        )
        body_html.append(f"<tr>{cells}</tr>")

    cls = "compact" if compact else "wide"
    return f"""
    <div class="table-wrap {cls}">
        <table>
            <thead><tr>{header_html}</tr></thead>
            <tbody>{''.join(body_html)}</tbody>
        </table>
    </div>
    """


def _key_value_table(data, fields):
    data = _as_dict(data)
    rows = []
    for label, keys, formatter in fields:
        value = _first(data, *keys)
        if value is None:
            continue
        rows.append([
            _e(label),
            formatter(value) if formatter else _e(value),
        ])
    return _table(["Information", "Details"], rows)


def _source_cell(value):
    return _link(value, "View source")


# =========================================================
# 3. BASE HTML LAYOUT (DARK #22333B + TEAL #5E8B7E + SAND #C7A17A)
# =========================================================

def _base_html(title, body):
    generated_at = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{_e(title)}</title>
<style>
* {{ box-sizing: border-box; }}
body {{
    font-family: "Inter", Arial, Helvetica, sans-serif;
    line-height: 1.6;
    max-width: 1240px;
    margin: 30px auto;
    padding: 28px 32px;
    color: {TEXT_DARK};
    background: {DARK_BG};
}}
.report-shell {{
    background: {WHITE};
    border-radius: 16px;
    padding: 32px 36px;
    box-shadow: 0 12px 32px rgba(0,0,0,0.28);
}}
h1, h2, h3 {{ color: {DARK_BG}; }}
h1 {{
    font-size: 28px;
    border-bottom: 3px solid {TEAL_ACCENT};
    padding-bottom: 12px;
    margin-top: 0;
}}
h2 {{
    font-size: 20px;
    margin-top: 34px;
    padding-bottom: 7px;
    border-bottom: 1px solid #D6E0DC;
}}
h3 {{ font-size: 16px; margin-top: 20px; }}
p {{ margin: 8px 0; overflow-wrap: anywhere; }}
.muted {{ color: {TEXT_MUTED}; font-size: 13px; }}
.card {{
    border: 1px solid #D6E0DC;
    border-left: 4px solid {TEAL_ACCENT};
    border-radius: 10px;
    padding: 18px 20px;
    margin: 14px 0;
    background: {LIGHT_SURFACE};
    overflow-wrap: anywhere;
}}
.tag {{
    display: inline-block;
    background: #E6EFEC;
    color: {DARK_BG};
    border-radius: 5px;
    padding: 3px 8px;
    margin: 2px 4px 2px 0;
    font-size: 12px;
    font-weight: 600;
    white-space: nowrap;
}}
.high {{ background: #FADAD7; color: #8A2118; }}
.medium {{ background: #FBEFD2; color: #7A5310; }}
.low {{ background: #DCEEE4; color: #1C5A3C; }}

.table-wrap {{
    width: 100%;
    overflow-x: auto;
    margin: 14px 0 22px;
    border: 1px solid #D6E0DC;
    border-radius: 10px;
    background: {WHITE};
}}
table {{
    width: 100%;
    border-collapse: collapse;
    margin: 0;
    table-layout: auto;
}}
.wide table {{ min-width: 760px; }}
.compact table {{ min-width: 520px; }}
th, td {{
    border-bottom: 1px solid #D6E0DC;
    padding: 12px 14px;
    text-align: left;
    vertical-align: top;
    overflow-wrap: break-word;
    word-break: normal;
}}
th {{
    background: {DARK_BG};
    color: {WHITE};
    font-size: 12.5px;
    letter-spacing: 0.03em;
    text-transform: uppercase;
    white-space: nowrap;
    position: sticky;
    top: 0;
}}
td {{ font-size: 13.5px; min-width: 120px; max-width: 380px; }}
tr:last-child td {{ border-bottom: none; }}
tr:nth-child(even) td {{ background: #FAFDFC; }}
a {{ color: {TEAL_ACCENT}; font-weight: 600; overflow-wrap: anywhere; }}

/* Multi-column tables get wider cells so text doesn't squish */
.table-wrap.wide td {{ min-width: 150px; max-width: 420px; }}
.table-wrap.compact td {{ min-width: 110px; max-width: 280px; }}

ul {{ padding-left: 24px; }}
li {{ margin-bottom: 7px; }}

.score-grid {{
    display: grid;
    grid-template-columns: repeat(3, 1fr);
    gap: 14px;
    margin: 18px 0;
}}
.score-card {{
    background: {DARK_BG};
    color: {WHITE};
    padding: 18px;
    border-radius: 12px;
    border-bottom: 4px solid {TEAL_ACCENT};
}}
.score-card .muted {{ color: #B8C9C3; }}
.score-value {{
    font-size: 26px;
    font-weight: 700;
    color: {SAND_ACCENT};
    margin: 4px 0;
}}

.section-note {{
    background: {LIGHT_SURFACE};
    border-left: 4px solid {SAND_ACCENT};
    padding: 14px 18px;
    margin: 14px 0;
    border-radius: 6px;
}}
.warning-note {{
    background: #FFF6EC;
    border-left: 4px solid {SAND_ACCENT};
    padding: 14px 18px;
    margin: 14px 0;
    border-radius: 6px;
}}
.completeness {{
    background: {DARK_BG};
    color: {WHITE};
    border-radius: 12px;
    padding: 18px 22px;
    margin: 14px 0 24px;
}}
.completeness h3 {{ color: {SAND_ACCENT}; margin-top: 0; }}
.completeness-row {{
    display: flex;
    justify-content: space-between;
    align-items: center;
    padding: 6px 0;
    font-size: 13.5px;
    border-bottom: 1px solid rgba(255,255,255,0.08);
}}
.completeness-row:last-child {{ border-bottom: none; }}
.completeness .tag {{ background: rgba(255,255,255,0.14); color: #fff; }}
.completeness .tag.low {{ background: #1F6B4A; color: #DFF5E9; }}
.completeness .tag.medium {{ background: #7A5310; color: #FBEFD2; }}
.completeness .tag.high {{ background: #8A2118; color: #FADAD7; }}

footer {{
    margin-top: 40px;
    border-top: 1px solid #D6E0DC;
    padding-top: 14px;
    font-size: 12px;
    color: {TEXT_MUTED};
}}

@media (max-width: 720px) {{
    body {{ margin: 0; padding: 12px; }}
    .report-shell {{ padding: 18px; }}
    .score-grid {{ grid-template-columns: 1fr; }}
    h1 {{ font-size: 22px; }}
}}
@media print {{
    body {{ background: #fff; margin: 0; padding: 0; }}
    .report-shell {{ box-shadow: none; padding: 0; }}
    table {{ min-width: 0; font-size: 10px; }}
    th, td {{ padding: 6px; }}
    .table-wrap {{ overflow: visible; border: none; }}
    a {{ color: {DARK_BG}; }}
}}
</style>
</head>
<body>
<div class="report-shell">
{body}
<footer>
Generated: {generated_at}<br>
This report is based on available public information and limited automated checks.
Findings should be verified before making business decisions.
</footer>
</div>
</body>
</html>"""


# =========================================================
# 4. RESEARCH COMPLETENESS BANNER
# =========================================================

def _completeness_banner(business, audit, social, analysis):
    business = _as_dict(business)
    audit = _as_dict(audit)
    social = _as_dict(social)
    analysis = _as_dict(analysis)

    if audit.get("fetch_success") is True:
        website_status = '<span class="tag low">Inspected successfully</span>'
    elif audit and audit.get("audit_status"):
        reason = audit.get("error_type") or audit.get("audit_status") or "not assessed"
        website_status = f'<span class="tag high">Blocked ({_e(reason)})</span>'
    elif business.get("website"):
        website_status = '<span class="tag medium">URL listed, not inspected</span>'
    else:
        website_status = '<span class="tag">No website URL</span>'

    social_status_raw = str(social.get("discovery_status", "")).lower()
    if social_status_raw in ("success", "completed"):
        found = social.get("profiles_found", 0)
        if found:
            social_status = f'<span class="tag low">{_e(found)} profile(s) discovered</span>'
        else:
            social_status = '<span class="tag medium">Inspected, none found</span>'
    elif social_status_raw in ("could_not_access", "error"):
        social_status = f'<span class="tag high">Not assessed ({_e(social_status_raw)})</span>'
    else:
        social_status = '<span class="tag medium">Not assessed</span>'

    gbp_fields = sum(
        1 for v in [
            business.get("rating"),
            business.get("user_rating_count"),
            business.get("phone"),
            business.get("website"),
            business.get("opening_hours"),
            business.get("amenities"),
            business.get("payment_options"),
            business.get("photos"),
            business.get("editorial_summary"),
        ] if v is not None and v != "" and v != []
    )
    gbp_cls = "low" if gbp_fields >= 5 else "medium"
    gbp_status = f'<span class="tag {gbp_cls}">{gbp_fields} of 9 fields returned</span>'

    sufficiency = analysis.get("evidence_sufficiency", "partial")
    suff_badge = _sufficiency_badge(sufficiency)

    return f"""
    <div class="completeness">
        <h3>Research Completeness</h3>
        <div class="completeness-row">
            <span><b>Google Business Profile</b></span>
            <span>{gbp_status}</span>
        </div>
        <div class="completeness-row">
            <span><b>Website inspection</b></span>
            <span>{website_status}</span>
        </div>
        <div class="completeness-row">
            <span><b>Social discovery</b></span>
            <span>{social_status}</span>
        </div>
        <div class="completeness-row">
            <span><b>AI analysis evidence sufficiency</b></span>
            <span>{suff_badge}</span>
        </div>
    </div>
    """


# =========================================================
# 5. BLOCKING GAPS SECTION
# =========================================================

def _blocking_gaps_html(analysis, internal=False):
    analysis = _as_dict(analysis)
    gaps = _items(analysis.get("blocking_gaps"))
    if not gaps:
        return ""
    title = "Blocking Gaps (Internal)" if internal else "What Could Not Be Assessed"
    rows = [[_e(i + 1), _e(g)] for i, g in enumerate(gaps)]
    return f"""
    <h2>{_e(title)}</h2>
    <p class="muted">The following evidence gaps limited this assessment. These items were not concluded as business problems.</p>
    {_table(["No.", "Gap"], rows, compact=True)}
    """


# =========================================================
# 6. BUSINESS OVERVIEW & GBP TABLES
# =========================================================

def _business_table(business):
    business = _as_dict(business)
    fields = [
        ("Business name", ("name",), None),
        ("Business category", ("primary_type_display_name", "primary_type"), None),
        ("Address", ("address",), None),
        ("Short address", ("short_address",), None),
        ("Phone", ("international_phone", "phone"), None),
        ("Website", ("website",), _source_cell),
        ("Google rating", ("rating",), None),
        ("Review count", ("user_rating_count",), None),
        ("Business status", ("business_status",), None),
        ("Price level", ("price_level",), None),
        ("Google Maps", ("google_maps_uri",), _source_cell),
        ("Directions", ("google_maps_directions_uri",), _source_cell),
        ("Data source", ("data_source",), None),
        ("Research status", ("research_status",), None),
    ]
    return _key_value_table(business, fields)


def _google_profile_table(business):
    business = _as_dict(business)
    fields = [
        ("Google rating", ("rating",), None),
        ("Number of reviews returned", ("user_rating_count",), None),
        ("Business category", ("primary_type_display_name", "primary_type"), None),
        ("Business types", ("business_types",), _list_text),
        ("Business status", ("business_status",), None),
        ("Google Maps listing", ("google_maps_uri",), _source_cell),
        ("Opening hours", ("opening_hours",), _format_hours),
        ("Current opening hours", ("current_opening_hours",), _format_hours),
        ("Price level", ("price_level",), None),
        ("Editorial summary", ("editorial_summary",), None),
        ("Photo records returned by API", ("photo_count",), None),
        ("Photo data status", ("photos_status",), None),
        ("Review data status", ("reviews_data_status",), None),
        ("Editorial summary status", ("editorial_summary_status",), None),
        ("General data status", ("data_status",), None),
    ]
    return _key_value_table(business, fields)


# =========================================================
# 7. FINDINGS / STRENGTHS / INDUSTRY AUDIT
# =========================================================

def _findings_table(findings, internal=False):
    rows = []
    for raw in _items(findings):
        item = _as_dict(raw)
        if not item:
            continue
        row = [
            _e(item.get("category")),
            _e(item.get("issue")),
            _e(item.get("evidence")),
            _priority(item.get("priority")),
            _e(item.get("recommended_action")),
        ]
        if internal:
            row.extend([
                _e(item.get("business_impact")),
                _e(item.get("evidence_type")),
                _e(item.get("confidence")),
                _e(item.get("agency_service")),
                _e(item.get("suggested_kpi")),
                _source_cell(item.get("source_url")),
            ])
        rows.append(row)

    headers = ["Category", "Finding", "Evidence", "Priority", "Recommended action"]
    if internal:
        headers.extend([
            "Business impact", "Evidence type", "Confidence",
            "Agency service", "Suggested KPI", "Source",
        ])
    return _table(headers, rows, "No specific findings were returned.", compact=not internal)


def _strengths_table(analysis, internal=False):
    analysis = _as_dict(analysis)
    detailed = _items(analysis.get("detailed_strengths"))
    if not detailed:
        detailed = _items(analysis.get("strengths"))

    rows = []
    for raw in detailed:
        item = _as_dict(raw)
        if item:
            row = [_e(item.get("strength")), _e(item.get("evidence"))]
            if internal:
                row.extend([
                    _e(item.get("evidence_type")),
                    _source_cell(item.get("source_url")),
                ])
            rows.append(row)
        elif raw:
            rows.append([_e(raw), _e("Evidence not separately supplied.")])

    headers = ["Strength", "Supporting evidence"]
    if internal:
        headers.extend(["Evidence type", "Source"])
    return _table(headers, rows, "No specific strengths were supplied.", compact=True)


def _industry_audit_html(analysis, internal=False):
    analysis = _as_dict(analysis)
    audit = _as_dict(analysis.get("industry_audit"))
    if not audit:
        return "<p class='muted'>Industry best-practice audit was not supplied.</p>"

    findings = _items(audit.get("findings"))
    rows = []
    for raw in findings:
        item = _as_dict(raw)
        if not item:
            continue
        row = [
            _e(item.get("area")),
            _e(item.get("best_practice")),
            _status(item.get("status", "Not assessed")),
            _e(item.get("actual_status")),
            _e(item.get("evidence")),
            _e(item.get("gap")),
            _priority(item.get("priority")),
            _e(item.get("impact")),
            _e(item.get("recommendation")),
        ]
        if internal:
            row.extend([
                _e(item.get("evidence_type")),
                _source_cell(item.get("source_url")),
            ])
        rows.append(row)

    headers = [
        "Audit area", "Industry best practice", "Status",
        "Actual status", "Evidence", "Identified gap",
        "Priority", "Business impact", "Recommendation",
    ]
    if internal:
        headers.extend(["Evidence type", "Source"])

    result = [
        f"""
        <p><b>Industry:</b> {_e(audit.get('industry'))}</p>
        <p><b>Overall audit status:</b> {_status(audit.get('audit_status'))}</p>
        """,
        _table(headers, rows, "No industry audit findings were available.", compact=False),
    ]
    limitations = _items(audit.get("limitations"))
    if limitations:
        result.append("<h3>Industry audit limitations</h3>")
        result.append(_table(
            ["No.", "Limitation"],
            [[_e(i + 1), _e(v)] for i, v in enumerate(limitations)],
            compact=True,
        ))
    return "".join(result)


# =========================================================
# 8. WEBSITE AUDIT & SOCIAL
# =========================================================

def _website_audit_html(audit, internal=False):
    audit = _as_dict(audit)
    if not audit:
        return (
            "<p class='muted'>Website audit was not supplied. "
            "Website performance was not assessed.</p>"
        )
    if audit.get("fetch_success") is not True:
        status = _first(audit, "audit_status", "website_status", default="Could not access")
        error_type = audit.get("error_type")
        message = _first(
            audit, "user_message", "error", "error_message",
            default="The website could not be inspected.",
        )
        return f"""
        <div class="warning-note">
            <p><b>Audit status:</b> {_e(status)}</p>
            <p><b>Error type:</b> {_e(error_type)}</p>
            <p><b>Message:</b> {_e(message)}</p>
            <p class="muted">
                The website could not be inspected successfully.
                This is a limitation of the automated check — it does NOT
                establish that the website has SEO, mobile, content,
                or conversion problems.
            </p>
        </div>
        """

    fields = [
        ("Website URL", ("url", "final_url"), _source_cell),
        ("Final URL", ("final_url",), _source_cell),
        ("HTTP status", ("http_status",), None),
        ("Page title", ("title",), None),
        ("Title length", ("title_length",), None),
        ("Meta description", ("meta_description",), None),
        ("Meta description length", ("meta_description_length",), None),
        ("Page language", ("page_language",), None),
        ("H1 count", ("h1_count",), None),
        ("H2 count", ("h2_count",), None),
        ("Homepage word count", ("word_count",), None),
        ("Total images", ("image_count",), None),
        ("Images without alt text", ("images_without_alt",), None),
        ("Mobile viewport", ("has_viewport_meta",), None),
        ("Character encoding", ("has_charset",), None),
        ("Canonical URL", ("has_canonical",), None),
        ("HTTPS", ("https", "is_https"), None),
        ("Robots.txt status", ("robots_txt_status", "robots_status"), None),
        ("Sitemap status", ("sitemap_status",), None),
        ("FAQ content detected", ("has_faq_content",), None),
        ("FAQ signals detected", ("has_faq_signals",), None),
        ("FAQ schema detected", ("has_faq_schema",), None),
        ("Internal links", ("internal_link_count",), None),
        ("External links", ("external_link_count",), None),
        ("Broken internal links", ("broken_internal_link_count",), None),
        ("HTML size in bytes", ("html_size_bytes",), None),
        ("Response time (seconds)", ("response_time_seconds",), None),
        ("Redirected", ("redirected",), None),
        ("Content truncated", ("content_truncated",), None),
    ]

    result = [
        "<p><b>Audit status:</b> Successfully accessed</p>",
        "<h3>Website and technical checks</h3>",
        _key_value_table(audit, fields),
    ]
    warnings = _items(audit.get("warnings"))
    if warnings and not internal:
        result.append("<h3>Audit warnings</h3>")
        result.append(_table(
            ["No.", "Warning"],
            [[_e(i + 1), _e(v)] for i, v in enumerate(warnings)],
            compact=True,
        ))
    return "".join(result)


def _social_html(social):
    social = _as_dict(social)
    if not social:
        return (
            "<p class='muted'>Social media discovery was not supplied. "
            "Social presence was not assessed.</p>"
        )
    profiles = social.get("profiles", {})
    rows = []
    if isinstance(profiles, dict):
        profile_items = list(profiles.items())
    else:
        profile_items = [
            (_as_dict(item).get("platform", "Social platform"), item)
            for item in _items(profiles)
        ]

    for platform, raw in profile_items:
        profile = _as_dict(raw)
        if isinstance(raw, str):
            profile = {"url": raw, "urls": [raw], "status": "found_but_not_verified"}
        urls = _items(profile.get("urls"))
        if not urls and profile.get("url"):
            urls = [profile.get("url")]
        url_html = "<br>".join(_link(u, u) for u in urls) if urls else _e("No profile URL found")
        rows.append([
            _e(str(platform).replace("_", " ").title()),
            url_html,
            _status(profile.get("status", "Not assessed")),
            _e(profile.get("verification")),
            _e(profile.get("source")),
            _e(profile.get("evidence")),
        ])

    result = [
        "<h3>Discovery summary</h3>",
        _key_value_table(
            social,
            [
                ("Discovery status", ("discovery_status",), None),
                ("Discovery method", ("discovery_method", "method"), None),
                ("Pages inspected", ("pages_inspected_count",), None),
                ("Profiles found", ("profiles_found",), None),
                ("Platforms checked", ("platforms_checked",), _list_text),
            ],
        ),
        "<h3>Platform-by-platform results</h3>",
        _table(
            ["Platform", "Profile URL", "Discovery status", "Verification", "Source", "Evidence"],
            rows,
            "No social profile information was supplied.",
            compact=False,
        ),
    ]
    warnings = _items(social.get("warnings"))
    if warnings:
        result.append("<h3>Discovery warnings</h3>")
        result.append(_table(
            ["No.", "Warning"],
            [[_e(i + 1), _e(v)] for i, v in enumerate(warnings)],
            compact=True,
        ))
    return "".join(result)


# =========================================================
# 9. SERVICES & SCORES
# =========================================================

def _services_table(analysis):
    analysis = _as_dict(analysis)
    recommendations = _items(analysis.get("service_recommendations"))
    if not recommendations:
        recommendations = _items(analysis.get("suggested_services"))
    rows = []
    for raw in recommendations:
        item = _as_dict(raw)
        if item:
            rows.append([
                _e(item.get("service") or item.get("name")),
                _e(item.get("reason") or item.get("description")),
                _e(item.get("expected_benefit")),
                _list_text(item.get("related_findings", [])),
            ])
        elif raw:
            rows.append([_e(raw), _e("Reason not separately supplied."), _e("Not available"), _e("Not available")])
    return _table(
        ["Recommended service", "Why it is relevant", "Expected benefit", "Related findings"],
        rows,
        "No specific agency services were recommended.",
        compact=True,
    )


def _score_breakdown_html(breakdown, title):
    breakdown = _as_dict(breakdown)
    if not breakdown:
        return f"<h3>{_e(title)}</h3><p class='muted'>Breakdown not available.</p>"
    rows = []
    for label, value in breakdown.items():
        display = "Not assessed (excluded from score)" if value is None else _e(value)
        rows.append([_e(str(label).replace("_", " ").title()), display])
    return f"<h3>{_e(title)}</h3>" + _table(["Scoring factor", "Result"], rows, compact=True)


def _score_reasons_table(reasons, title):
    values = _items(reasons)
    if not values:
        return f"<h3>{_e(title)}</h3><p class='muted'>No scoring reasons were supplied.</p>"
    rows = []
    for i, item in enumerate(values, start=1):
        if isinstance(item, dict):
            desc = (
                item.get("reason") or item.get("description") or item.get("name")
                or json.dumps(item, ensure_ascii=False, default=str)
            )
        else:
            desc = item
        rows.append([_e(i), _e(desc)])
    return f"<h3>{_e(title)}</h3>" + _table(["No.", "Reason"], rows, compact=True)


def _lead_scores_html(scores):
    scores = _as_dict(scores)
    score_fields = [
        ("Marketing Opportunity", ("marketing_opportunity_score", "marketing_opportunity"), "opportunity_label"),
        ("Commercial Fit", ("commercial_fit_score", "commercial_fit"), "commercial_label"),
        ("Evidence Confidence", ("evidence_confidence_score", "evidence_confidence"), "confidence_label"),
    ]
    cards = []
    for label, keys, label_key in score_fields:
        value = _first(scores, *keys)
        cards.append(f"""
        <div class="score-card">
            <p class="muted">{_e(label)}</p>
            <div class="score-value">{_e(_score(value))}</div>
            <p>{_e(scores.get(label_key))}</p>
        </div>
        """)
    result = ['<div class="score-grid">', "".join(cards), "</div>"]

    if scores.get("partial_assessment"):
        not_assessed = _items(scores.get("not_assessed_factors"))
        result.append(f"""
        <div class="section-note">
            <p><b>Partial assessment:</b> Marketing Opportunity was computed only
            over assessed factors. Excluded: {_e(', '.join(str(x) for x in not_assessed) or 'None')}.</p>
        </div>
        """)

    for title, keys in [
        ("Marketing Opportunity Breakdown", ("marketing_opportunity_breakdown", "opportunity_breakdown")),
        ("Commercial Fit Breakdown", ("commercial_fit_breakdown", "commercial_breakdown")),
        ("Evidence Confidence Breakdown", ("evidence_confidence_breakdown", "evidence_breakdown")),
    ]:
        result.append(_score_breakdown_html(_first(scores, *keys), title))

    for title, keys in [
        ("Marketing Opportunity Reasons", ("marketing_opportunity_reasons", "opportunity_reasons")),
        ("Commercial Fit Reasons", ("commercial_fit_reasons", "commercial_reasons")),
        ("Evidence Confidence Reasons", ("evidence_confidence_reasons", "evidence_reasons")),
    ]:
        result.append(_score_reasons_table(_first(scores, *keys), title))
    return "".join(result)


def _limitations_html(analysis):
    analysis = _as_dict(analysis)
    limitations = _items(analysis.get("evidence_limitations"))
    gaps = _items(analysis.get("data_gaps"))
    return (
        "<h3>Evidence limitations</h3>"
        + _table(
            ["No.", "Limitation"],
            [[_e(i + 1), _e(v)] for i, v in enumerate(limitations)],
            "No specific evidence limitations were supplied.",
            compact=True,
        )
        + "<h3>Data gaps</h3>"
        + _table(
            ["No.", "Data gap"],
            [[_e(i + 1), _e(v)] for i, v in enumerate(gaps)],
            "No specific data gaps were supplied.",
            compact=True,
        )
    )


# =========================================================
# 10. INTERNAL REPORT
# =========================================================

def generate_internal_report(
    business: dict,
    audit: dict,
    analysis: dict,
    scores: dict,
    social: dict | None = None,
    competitor_data: dict | list | None = None,
) -> str:
    business = _as_dict(business)
    audit = _as_dict(audit)
    analysis = _as_dict(analysis)
    scores = _as_dict(scores)
    social = _as_dict(social)

    body = f"""
    <h1>Internal Lead Intelligence Report</h1>
    <p class="muted">Agency research, business analysis and lead qualification. Confidential internal document.</p>

    {_completeness_banner(business, audit, social, analysis)}

    <h2>1. Business Overview</h2>
    {_business_table(business)}

    <h2>2. AI Business Analysis</h2>
    <div class="card">
        <p><b>Business summary</b></p>
        <p>{_e(analysis.get('business_summary'))}</p>
        <p><b>Evidence sufficiency:</b> {_sufficiency_badge(analysis.get('evidence_sufficiency'))}</p>
        <p><b>AI-assigned category:</b> {_e(analysis.get('business_category'))}</p>
        <p><b>Target audience:</b> {_list_text(analysis.get('target_audience'))}</p>
        <p><b>Overall recommendation:</b> {_e(analysis.get('overall_recommendation'))}</p>
    </div>

    {_blocking_gaps_html(analysis, internal=True)}

    <h2>3. Google Business Profile Audit</h2>
    <p class="muted">Information returned by Google Places data. Does not represent private Google Business Profile settings.</p>
    {_google_profile_table(business)}

    <h2>4. Website Audit</h2>
    {_website_audit_html(audit, internal=True)}

    <h2>5. Social Media Discovery</h2>
    {_social_html(social)}

    <h2>6. Industry Best-Practice Audit</h2>
    {_industry_audit_html(analysis, internal=True)}

    <h2>7. Business Strengths</h2>
    {_strengths_table(analysis, internal=True)}

    <h2>8. Detailed AI Findings</h2>
    {_findings_table(analysis.get('findings'), internal=True)}

    <h2>9. Internal Lead Scores</h2>
    {_lead_scores_html(scores)}

    <h2>10. Recommended Agency Services</h2>
    {_services_table(analysis)}

    <h2>11. Suggested Outreach Angle</h2>
    <div class="card">{_e(analysis.get('outreach_angle'))}</div>

    <h2>12. Evidence Limitations and Data Gaps</h2>
    {_limitations_html(analysis)}

    <h2>13. Website Audit Data Appendix</h2>
    {_table(
        ["Field", "Value"],
        [[_e(k.replace("_", " ").title()), _e(v)] for k, v in audit.items()],
        "No website audit data was available.",
        compact=True,
    )}
    """
    return _base_html("Internal Lead Intelligence Report", body)


# =========================================================
# 11. CLIENT REPORT
# =========================================================

def _client_findings_split(analysis):
    analysis = _as_dict(analysis)
    findings = _items(analysis.get("findings"))
    verified, not_assessed = [], []
    for raw in findings:
        item = _as_dict(raw)
        if not item:
            continue
        ev_type = str(item.get("evidence_type", "")).lower()
        if ev_type in ("verified", "observed", "inferred"):
            verified.append(item)
        else:
            not_assessed.append(item)

    industry_audit = _as_dict(analysis.get("industry_audit"))
    for raw in _items(industry_audit.get("findings")):
        item = _as_dict(raw)
        if not item:
            continue
        if "not assessed" in str(item.get("status", "")).lower():
            not_assessed.append({
                "category": item.get("area", "Audit area"),
                "issue": "This area was not assessed.",
                "evidence": item.get("evidence", "No evidence collected."),
                "priority": "Low",
                "recommended_action": item.get("recommendation", "Manual review required."),
            })
    return verified, not_assessed


def generate_client_report(
    business: dict,
    analysis: dict,
    audit: dict | None = None,
    competitor_data: dict | list | None = None,
    social: dict | None = None,
) -> str:
    business = _as_dict(business)
    analysis = _as_dict(analysis)
    audit = _as_dict(audit)
    social = _as_dict(social)

    verified_findings, not_assessed_findings = _client_findings_split(analysis)
    verified_html = _findings_table(verified_findings, internal=False) if verified_findings else (
        "<p class='muted'>No verified findings were returned. "
        "This typically means the automated checks could not access the evidence needed to make a finding.</p>"
    )
    not_assessed_html = ""
    if not_assessed_findings:
        not_assessed_html = f"""
        <h3>Not assessed — requires manual check</h3>
        <p class="muted">The following areas could not be assessed by automated checks. They are NOT confirmed business problems.</p>
        {_findings_table(not_assessed_findings, internal=False)}
        """

    body = f"""
    <h1>Website & Digital Presence Review</h1>
    <p>Prepared for <b>{_e(business.get('name'))}</b></p>
    <p class="muted">A review of publicly available business information, website observations and digital presence.</p>

    {_completeness_banner(business, audit, social, analysis)}

    <h2>1. Business Overview</h2>
    <div class="card"><p>{_e(analysis.get('business_summary'))}</p></div>
    {_business_table(business)}

    <h2>2. Current Google Business Information</h2>
    {_google_profile_table(business)}

    <h2>3. Website Review</h2>
    {_website_audit_html(audit, internal=False)}

    <h2>4. Social Media Presence</h2>
    {_social_html(social)}

    <h2>5. Industry Best-Practice Review</h2>
    {_industry_audit_html(analysis, internal=False)}

    <h2>6. Existing Strengths</h2>
    {_strengths_table(analysis, internal=False)}

    <h2>7. Verified Improvement Opportunities</h2>
    {verified_html}
    {not_assessed_html}

    {_blocking_gaps_html(analysis, internal=False)}

    <h2>8. Recommended Growth Services</h2>
    {_services_table(analysis)}

    <h2>9. Suggested Action Priorities</h2>
    {_table(
        ["Priority", "Suggested next step"],
        [
            [_priority("High"), _e("Review and address high-priority findings first.")],
            [_priority("Medium"), _e("Plan improvements that strengthen the digital presence.")],
            [_priority("Low"), _e("Consider lower-priority improvements as part of ongoing optimisation.")],
        ],
        compact=True,
    )}

    <h2>10. Overall Recommendation</h2>
    <div class="card"><p>{_e(analysis.get('overall_recommendation'))}</p></div>

    <h2>11. Review Limitations</h2>
    {_limitations_html(analysis)}

    <div class="section-note">
        <p>This review is based on limited publicly available information and automated checks. It is not a complete SEO, accessibility, analytics, security or advertising performance audit.</p>
        <p>Recommendations should be verified before implementation. An item marked Not assessed should not be interpreted as a confirmed problem.</p>
    </div>
    """
    return _base_html("Website and Digital Presence Review", body)