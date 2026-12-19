import json
import os
from collections.abc import Mapping
from datetime import datetime, timezone
from pathlib import Path

from dotenv import load_dotenv
from supabase import create_client, Client

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env", override=True)

# Normalize SUPABASE_URL so accidental /rest/v1 or trailing slash
# cannot cause PGRST125 (Invalid path specified in request URL).
SUPABASE_URL = (
    os.getenv("SUPABASE_URL", "")
    .strip()
    .rstrip("/")
    .removesuffix("/rest/v1")
    .rstrip("/")
)
SUPABASE_KEY = os.getenv("SUPABASE_KEY", "").strip()

_client: Client | None = None


def _get_client() -> Client:
    global _client
    if _client is None:
        if not SUPABASE_URL or not SUPABASE_KEY:
            raise RuntimeError(
                "SUPABASE_URL and SUPABASE_KEY must be set in environment."
            )
        _client = create_client(SUPABASE_URL, SUPABASE_KEY)
    return _client


# =========================================================
# SERIALIZATION HELPERS
# =========================================================

def _prepare_json(data):
    """Convert supported objects into JSON-compatible values."""
    if hasattr(data, "model_dump"):
        data = data.model_dump(mode="json")
    elif hasattr(data, "dict") and callable(data.dict):
        data = data.dict()

    if isinstance(data, Mapping):
        return {str(key): _prepare_json(value) for key, value in data.items()}
    if isinstance(data, (list, tuple)):
        return [_prepare_json(item) for item in data]
    if isinstance(data, (str, int, float, bool)) or data is None:
        return data
    return str(data)


def _normalize_data(data, field_name):
    """Accept dictionaries and Pydantic v1/v2 models."""
    if isinstance(data, Mapping):
        return dict(data)

    if hasattr(data, "model_dump"):
        try:
            result = data.model_dump(mode="json")
            if isinstance(result, dict):
                return result
        except Exception as exc:
            raise ValueError(
                f"Could not serialize {field_name}: {exc}"
            ) from exc

    if hasattr(data, "dict") and callable(data.dict):
        try:
            result = data.dict()
            if isinstance(result, dict):
                return result
        except Exception as exc:
            raise ValueError(
                f"Could not serialize {field_name}: {exc}"
            ) from exc

    if data is None:
        return {}

    raise ValueError(
        f"{field_name} must be a dictionary or Pydantic model."
    )


def _get_timestamp():
    return datetime.now(timezone.utc).isoformat()


def _safe_limit(limit, default=100):
    try:
        return max(1, min(int(limit), 1000))
    except (TypeError, ValueError):
        return default


def _safe_id(value):
    try:
        value = int(value)
        if value <= 0:
            return None
        return value
    except (TypeError, ValueError):
        return None


def _restore_business_data(result):
    """Restore missing business fields from top-level columns."""
    if not isinstance(result, dict):
        return result

    business = result.get("business")
    if not isinstance(business, dict):
        business = {}

    fallback_fields = {
        "place_id": result.get("place_id"),
        "name": result.get("business_name"),
        "address": result.get("address"),
        "website": result.get("website"),
        "rating": result.get("rating"),
        "user_rating_count": result.get("user_rating_count"),
    }

    for key, value in fallback_fields.items():
        if business.get(key) in (None, "") and value is not None:
            business[key] = value

    result["business"] = business
    return result


def _normalize_row(row):
    """Rename *_json columns to plain names for app.py compatibility."""
    if not isinstance(row, dict):
        return {}

    item = dict(row)
    json_fields = [
        "business_json",
        "audit_json",
        "analysis_json",
        "scores_json",
        "social_json",
        "competitor_json",
        "website_research_json",
    ]

    for key in json_fields:
        if key in item:
            value = item.pop(key)
            if isinstance(value, str):
                try:
                    item[key.replace("_json", "")] = json.loads(value)
                except Exception:
                    item[key.replace("_json", "")] = {}
            else:
                item[key.replace("_json", "")] = value or {}

    return _restore_business_data(item)


# =========================================================
# INITIALIZE DATABASE
# =========================================================

def init_db():
    """No-op: Supabase tables are created via SQL Editor."""
    _ = _get_client()


# =========================================================
# SAVE LEAD (UPSERT: insert if new, update if exists)
# =========================================================

def save_lead(
    business: dict,
    audit: dict,
    analysis,
    scores: dict,
    social: dict | None = None,
    competitor_data: dict | list | None = None,
    search_query: str = "",
    website_research: dict | None = None,
) -> int:

    business = _normalize_data(business, "Business information")
    audit = _normalize_data(audit, "Website audit information")
    analysis = _normalize_data(analysis, "AI analysis")
    scores = _normalize_data(scores, "Lead scores")
    social = _normalize_data(social, "Social discovery information")
    website_research = _normalize_data(website_research, "Website research information")

    if competitor_data is None:
        competitor_data = {}
    if not isinstance(competitor_data, (dict, list)):
        competitor_data = _normalize_data(competitor_data, "Competitor information")

    place_id = business.get("place_id")
    business_name = business.get("name")

    if not isinstance(place_id, str) or not place_id.strip():
        raise ValueError("Business Place ID is required to save a lead.")
    if not isinstance(business_name, str) or not business_name.strip():
        raise ValueError("Business name is required.")

    search_query = str(search_query or "").strip()
    timestamp = _get_timestamp()

    business_j = _prepare_json(business)
    audit_j = _prepare_json(audit)
    analysis_j = _prepare_json(analysis)
    scores_j = _prepare_json(scores)
    social_j = _prepare_json(social)
    competitor_j = _prepare_json(competitor_data)
    website_research_j = _prepare_json(website_research)

    client = _get_client()

    row_payload = {
        "place_id": place_id.strip(),
        "business_name": business_name.strip(),
        "address": business.get("address"),
        "website": business.get("website"),
        "rating": business.get("rating"),
        "user_rating_count": business.get("user_rating_count"),
        "business_json": business_j,
        "audit_json": audit_j,
        "analysis_json": analysis_j,
        "scores_json": scores_j,
        "social_json": social_j,
        "competitor_json": competitor_j,
        "website_research_json": website_research_j,
        "last_analyzed_at": timestamp,
    }

    # UPSERT on place_id: add if not present, update if already present
    result = (
        client.table("leads")
        .upsert(row_payload, on_conflict="place_id")
        .execute()
    )

    if not result.data:
        raise RuntimeError("Could not save lead to Supabase.")

    lead_row = (
        client.table("leads")
        .select("id")
        .eq("place_id", place_id.strip())
        .single()
        .execute()
    )

    if not lead_row.data:
        raise RuntimeError("Could not retrieve saved lead id.")

    lead_id = int(lead_row.data["id"])

    # Append a new research run for history
    run_payload = {
        "lead_id": lead_id,
        "business_json": business_j,
        "audit_json": audit_j,
        "analysis_json": analysis_j,
        "scores_json": scores_j,
        "social_json": social_j,
        "competitor_json": competitor_j,
        "website_research_json": website_research_j,
        "search_query": search_query,
        "researched_at": timestamp,
    }
    client.table("research_runs").insert(run_payload).execute()

    return lead_id


# =========================================================
# SAVE SEARCH HISTORY
# =========================================================

def save_search_history(search_query: str, result_count: int = 0) -> int:
    if not isinstance(search_query, str) or not search_query.strip():
        raise ValueError("Search query cannot be empty.")

    try:
        result_count = max(0, int(result_count))
    except (TypeError, ValueError):
        result_count = 0

    client = _get_client()
    res = (
        client.table("search_history")
        .insert({
            "search_query": search_query.strip(),
            "result_count": result_count,
            "searched_at": _get_timestamp(),
        })
        .execute()
    )
    return int(res.data[0]["id"]) if res.data else 0


def list_search_history(limit: int = 50) -> list[dict]:
    limit = _safe_limit(limit, 50)
    client = _get_client()
    res = (
        client.table("search_history")
        .select("*")
        .order("searched_at", desc=True)
        .order("id", desc=True)
        .limit(limit)
        .execute()
    )
    return res.data or []


# =========================================================
# LIST SAVED LEADS
# =========================================================

def list_leads(limit: int = 100) -> list[dict]:
    limit = _safe_limit(limit)
    client = _get_client()
    res = (
        client.table("leads")
        .select("*")
        .order("last_analyzed_at", desc=True)
        .order("id", desc=True)
        .limit(limit)
        .execute()
    )
    return [_normalize_row(r) for r in (res.data or [])]


# =========================================================
# SEARCH SAVED LEADS
# =========================================================

def search_saved_leads(query: str, limit: int = 100) -> list[dict]:
    if not isinstance(query, str) or not query.strip():
        return []

    q = query.strip()
    limit = _safe_limit(limit)
    client = _get_client()

    res = (
        client.table("leads")
        .select("*")
        .or_(
            f"business_name.ilike.%{q}%,"
            f"address.ilike.%{q}%,"
            f"website.ilike.%{q}%,"
            f"place_id.ilike.%{q}%"
        )
        .order("last_analyzed_at", desc=True)
        .order("id", desc=True)
        .limit(limit)
        .execute()
    )
    return [_normalize_row(r) for r in (res.data or [])]


# =========================================================
# GET COMPLETE LEAD DETAILS
# =========================================================

def get_lead(lead_id: int) -> dict | None:
    lead_id = _safe_id(lead_id)
    if lead_id is None:
        return None

    client = _get_client()
    res = (
        client.table("leads")
        .select("*")
        .eq("id", lead_id)
        .single()
        .execute()
    )
    if not res.data:
        return None
    return _normalize_row(res.data)


# =========================================================
# GET RESEARCH HISTORY FOR A BUSINESS
# =========================================================

def get_lead_history(lead_id: int, limit: int = 50) -> list[dict]:
    lead_id = _safe_id(lead_id)
    if lead_id is None:
        return []

    limit = _safe_limit(limit, 50)
    client = _get_client()
    res = (
        client.table("research_runs")
        .select("*")
        .eq("lead_id", lead_id)
        .order("researched_at", desc=True)
        .order("id", desc=True)
        .limit(limit)
        .execute()
    )
    return [_normalize_row(r) for r in (res.data or [])]


# =========================================================
# LIST ALL RESEARCH RUNS
# =========================================================

def list_research_runs(limit: int = 100) -> list[dict]:
    limit = _safe_limit(limit)
    client = _get_client()
    res = (
        client.table("research_runs")
        .select("id, lead_id, search_query, researched_at")
        .order("researched_at", desc=True)
        .order("id", desc=True)
        .limit(limit)
        .execute()
    )
    return res.data or []


# =========================================================
# DELETE LEAD
# =========================================================

def delete_lead(lead_id: int) -> bool:
    lead_id = _safe_id(lead_id)
    if lead_id is None:
        return False

    client = _get_client()
    res = client.table("leads").delete().eq("id", lead_id).execute()
    return bool(res.data)


# =========================================================
# RECORD DISCOVERED BUSINESSES
# =========================================================

def record_discoveries(businesses, search_query: str = "") -> int:
    timestamp = _get_timestamp()
    search_query = str(search_query or "").strip()
    items = []

    for business in businesses or []:
        try:
            business = _normalize_data(business, "Business")
        except ValueError:
            continue

        place_id = business.get("place_id")
        if not isinstance(place_id, str) or not place_id.strip():
            continue

        items.append((
            place_id.strip(),
            business.get("name"),
            business.get("address"),
        ))

    unique_items = {item[0]: item for item in items}
    items = list(unique_items.values())

    client = _get_client()

    if search_query:
        client.table("search_history").insert({
            "search_query": search_query,
            "result_count": len(items),
            "searched_at": timestamp,
        }).execute()

    for place_id, name, address in items:
        client.table("discovered_businesses").upsert(
            {
                "place_id": place_id,
                "business_name": name,
                "address": address,
                "last_query": search_query,
                "first_seen_at": timestamp,
                "last_seen_at": timestamp,
            },
            on_conflict="place_id",
        ).execute()

    return len(items)


# =========================================================
# LIST DISCOVERED BUSINESSES
# =========================================================

def list_discovered_businesses(limit: int = 100, query: str = "") -> list[dict]:
    limit = _safe_limit(limit)
    query = str(query or "").strip()
    client = _get_client()

    q = client.table("discovered_businesses").select("*")
    if query:
        q = q.or_(
            f"business_name.ilike.%{query}%,"
            f"address.ilike.%{query}%,"
            f"last_query.ilike.%{query}%"
        )

    res = q.order("last_seen_at", desc=True).limit(limit).execute()
    rows = res.data or []

    place_ids = [r["place_id"] for r in rows if r.get("place_id")]
    analysed_set = set()

    if place_ids:
        leads_res = (
            client.table("leads")
            .select("place_id")
            .in_("place_id", place_ids)
            .execute()
        )
        analysed_set = {r["place_id"] for r in (leads_res.data or [])}

    return [
        {**r, "is_analysed": r["place_id"] in analysed_set}
        for r in rows
    ]


# =========================================================
# OPEN ONE SPECIFIC RESEARCH RUN
# =========================================================

def get_research_run(run_id: int) -> dict | None:
    run_id = _safe_id(run_id)
    if run_id is None:
        return None

    client = _get_client()
    res = (
        client.table("research_runs")
        .select("*")
        .eq("id", run_id)
        .single()
        .execute()
    )
    if not res.data:
        return None
    return _normalize_row(res.data)


# =========================================================
# DASHBOARD STATISTICS
# =========================================================

def get_dashboard_stats(recent_limit: int = 8) -> dict:
    recent_limit = _safe_limit(recent_limit, 8)
    client = _get_client()

    leads_res = (
        client.table("leads")
        .select("id, business_name, address, scores_json, created_at, last_analyzed_at")
        .order("last_analyzed_at", desc=True)
        .order("id", desc=True)
        .execute()
    )
    leads_rows = leads_res.data or []

    runs_res = (
        client.table("research_runs")
        .select("id, lead_id, search_query, scores_json, researched_at")
        .order("researched_at", desc=True)
        .order("id", desc=True)
        .limit(recent_limit)
        .execute()
    )
    run_rows = runs_res.data or []

    searches_res = (
        client.table("search_history")
        .select("search_query, result_count, searched_at")
        .order("searched_at", desc=True)
        .order("id", desc=True)
        .limit(5)
        .execute()
    )
    search_rows = searches_res.data or []

    discovered_res = client.table("discovered_businesses").select("place_id").execute()
    discovered = len(discovered_res.data or [])

    opportunity_distribution = {
        "high": 0,
        "medium": 0,
        "low": 0,
        "unavailable": 0,
    }
    opportunity_scores = []
    leads = []

    for row in leads_rows:
        item = dict(row)
        scores = item.pop("scores_json", {}) or {}
        if isinstance(scores, str):
            try:
                scores = json.loads(scores)
            except Exception:
                scores = {}
        item["scores"] = scores

        score = scores.get(
            "marketing_opportunity_score",
            scores.get("marketing_opportunity"),
        )

        if (
            isinstance(score, (int, float))
            and not isinstance(score, bool)
            and 0 <= score <= 100
        ):
            opportunity_scores.append(score)
            if score >= 70:
                opportunity_distribution["high"] += 1
            elif score >= 40:
                opportunity_distribution["medium"] += 1
            else:
                opportunity_distribution["low"] += 1
        else:
            opportunity_distribution["unavailable"] += 1

        leads.append(item)

    recent_runs = []
    for row in run_rows:
        item = dict(row)
        scores = item.pop("scores_json", {}) or {}
        if isinstance(scores, str):
            try:
                scores = json.loads(scores)
            except Exception:
                scores = {}
        item["scores"] = scores
        recent_runs.append(item)

    average_opportunity = (
        round(sum(opportunity_scores) / len(opportunity_scores), 1)
        if opportunity_scores
        else None
    )

    return {
        "discovered": int(discovered),
        "analysed": len(leads),
        "saved_leads": len(leads),
        "total_runs": len(run_rows),
        "total_searches": len(search_rows),
        "opportunity_distribution": opportunity_distribution,
        "average_marketing_opportunity": average_opportunity,
        "leads": leads,
        "recent_runs": recent_runs,
        "recent_searches": search_rows,
    }