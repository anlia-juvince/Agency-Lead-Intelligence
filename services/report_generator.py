from datetime import datetime
from html import escape


def _e(value) -> str:
    return escape(str(value if value is not None else "Not available"))


def _base_html(title: str, body: str) -> str:
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{_e(title)}</title>
<style>
body{{font-family:Arial,sans-serif;line-height:1.6;max-width:900px;margin:35px auto;padding:0 20px;color:#202938}}
h1,h2{{color:#163a5f}} .muted{{color:#64748b}} .card{{border:1px solid #dbe3ec;border-radius:10px;padding:16px;margin:14px 0}}
.tag{{display:inline-block;background:#eef4fb;border-radius:5px;padding:3px 8px;margin-right:6px}}
li{{margin:7px 0}} footer{{margin-top:30px;border-top:1px solid #ddd;padding-top:12px;font-size:12px;color:#64748b}}
</style></head><body>{body}
<footer>Generated {datetime.now().strftime("%Y-%m-%d %H:%M")} · Findings are based on a limited public-page review and should be verified.</footer>
</body></html>"""


def generate_internal_report(business: dict, audit: dict, analysis: dict, scores: dict) -> str:
    findings = "".join(
        f"<div class='card'><b>{_e(f.get('issue'))}</b> "
        f"<span class='tag'>{_e(f.get('priority'))}</span>"
        f"<p><b>Category:</b> {_e(f.get('category'))}</p>"
        f"<p><b>Evidence:</b> {_e(f.get('evidence'))}</p>"
        f"<p><b>Action:</b> {_e(f.get('recommended_action'))}</p></div>"
        for f in analysis.get("findings", [])
    ) or "<p>No specific findings returned.</p>"
    score_html = "".join(
        f"<li>{_e(k.replace('_', ' ').title())}: <b>{_e(v)}/100</b></li>"
        for k, v in scores.items()
    )
    body = f"""
<h1>Internal Lead Intelligence Report</h1>
<p class="muted">For agency research and prioritization · Not for direct client distribution</p>
<div class="card"><h2>{_e(business.get('name'))}</h2>
<p>{_e(business.get('address'))}</p>
<p>Rating: {_e(business.get('rating'))} · Reviews: {_e(business.get('user_rating_count'))}</p>
<p>Website: {_e(business.get('website'))}</p></div>
<h2>AI summary</h2><p>{_e(analysis.get('business_summary'))}</p>
<h2>Scores (internal)</h2><ul>{score_html}</ul>
<h2>Findings</h2>{findings}
<h2>Suggested services</h2><ul>{''.join(f'<li>{_e(x)}</li>' for x in analysis.get('suggested_services', []))}</ul>
<h2>Suggested outreach angle</h2><p>{_e(analysis.get('outreach_angle'))}</p>
<h2>Evidence limitations</h2><ul>{''.join(f'<li>{_e(x)}</li>' for x in analysis.get('evidence_limitations', []))}</ul>
<h2>Audit snapshot</h2><pre>{_e(audit)}</pre>
"""
    return _base_html("Internal Lead Report", body)


def generate_client_report(business: dict, analysis: dict) -> str:
    findings = "".join(
        f"<div class='card'><h3>{_e(f.get('issue'))}</h3>"
        f"<p>{_e(f.get('evidence'))}</p>"
        f"<p><b>Possible next step:</b> {_e(f.get('recommended_action'))}</p></div>"
        for f in analysis.get("findings", [])
    ) or "<p>Our limited review did not identify specific issues to report.</p>"
    strengths = "".join(f"<li>{_e(x)}</li>" for x in analysis.get("strengths", []))
    body = f"""
<h1>Website Review</h1>
<p>Prepared for <b>{_e(business.get('name'))}</b></p>
<p class="muted">A concise review of publicly visible website information.</p>
<h2>Overview</h2><p>{_e(analysis.get('business_summary'))}</p>
<h2>What is working well</h2><ul>{strengths or '<li>No strengths were supplied in the analysis.</li>'}</ul>
<h2>Opportunities to consider</h2>{findings}
<p class="muted">This review is based on a limited automated homepage check, not a full SEO, accessibility, analytics, or security audit. Please verify findings before making business decisions.</p>
"""
    return _base_html("Website Review", body)
