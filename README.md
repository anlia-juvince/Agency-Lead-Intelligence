# Agency Lead Intelligence

A Streamlit research assistant that discovers local businesses through Google Places API (New), audits publicly accessible business websites, asks Claude to summarize evidence-based opportunities, scores leads, stores results in SQLite, and creates downloadable HTML reports.

## 1. Requirements
- Python 3.10+
- Anthropic API key
- Google Maps Platform API key with Places API (New) enabled and billing configured

## 2. Install
```bash
python -m venv .venv
# Windows PowerShell:
.venv\Scripts\Activate.ps1
# macOS/Linux:
source .venv/bin/activate

pip install -r requirements.txt
```

## 3. Configure secrets
Copy `.env.example` to `.env`, then replace the placeholder values:
```env
ANTHROPIC_API_KEY=...
GOOGLE_MAPS_API_KEY=...
CLAUDE_MODEL=claude-3-5-sonnet-latest
```
Use a current Claude model available to your Anthropic account. Restrict your Google key to Places API (New), and never commit `.env`.

## 4. Run
```bash
streamlit run app.py
```

## 5. How it works
1. Google Places Text Search discovers matching businesses.
2. Website auditor fetches public pages and checks basic technical/content signals.
3. Claude analyzes only the collected evidence and returns a validated Pydantic structure.
4. Python calculates opportunity, commercial-fit and evidence-confidence scores.
5. SQLite stores the lead and its analysis.
6. The app provides internal and client-facing HTML reports.

## Notes and responsible use
- Google Places API usage can incur charges. Review current Google Maps Platform pricing and terms.
- Do not scrape sites that prohibit automated access. This basic auditor requests only the homepage, uses a timeout and a descriptive user agent, and does not bypass logins, paywalls, CAPTCHAs or access controls.
- SEO checks are lightweight indicators, not proof of ranking or traffic. A missing tag does not prove why a site ranks poorly.
- Claude output is advisory. Review it before contacting a business or sharing a report.
- The commercial-fit score is a rough prioritization heuristic, not a claim about a company's finances.
- The client report intentionally excludes internal scores and sales notes.
