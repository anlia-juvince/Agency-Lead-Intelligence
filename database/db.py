import json
import sqlite3

from collections.abc import Mapping
from pathlib import Path
from datetime import datetime, timezone
from contextlib import contextmanager


DB_PATH = Path(__file__).resolve().parent / "leads.sqlite3"


# =========================================================
# DATABASE CONNECTION
# =========================================================

@contextmanager
def get_connection():
    """Create and safely close a SQLite connection."""

    DB_PATH.parent.mkdir(parents=True, exist_ok=True)

    connection = sqlite3.connect(
        DB_PATH,
        timeout=30,
    )

    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA busy_timeout = 30000")
    connection.execute("PRAGMA foreign_keys = ON")

    try:
        yield connection
        connection.commit()

    except Exception:
        connection.rollback()
        raise

    finally:
        connection.close()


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
        return {
            str(key): _prepare_json(value)
            for key, value in data.items()
        }

    if isinstance(data, (list, tuple)):
        return [
            _prepare_json(item)
            for item in data
        ]

    if isinstance(data, (str, int, float, bool)) or data is None:
        return data

    return str(data)


def _serialize(data) -> str:
    """Convert dictionaries, lists and Pydantic models into JSON."""

    return json.dumps(
        _prepare_json(data if data is not None else {}),
        ensure_ascii=False,
        default=str,
        allow_nan=False,
    )


def _deserialize(data, default=None):
    """Safely convert stored JSON into Python data."""

    if default is None:
        default = {}

    if data is None or data == "":
        return default

    try:
        result = json.loads(data)

        if result is None:
            return default

        return result

    except (json.JSONDecodeError, TypeError, ValueError):
        return default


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
    """Return a timezone-aware UTC timestamp."""

    return datetime.now(timezone.utc).isoformat()


def _safe_limit(limit, default=100):
    """Keep database query limits within a safe range."""

    try:
        return max(1, min(int(limit), 1000))

    except (TypeError, ValueError):
        return default


def _safe_id(value):
    """Validate a database ID."""

    try:
        value = int(value)

        if value <= 0:
            return None

        return value

    except (TypeError, ValueError):
        return None


def _restore_business_data(result):
    """
    Restore missing business information from database columns.

    Older saved records may contain empty or incomplete business JSON.
    The database columns provide fallback values.
    """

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


# =========================================================
# DATABASE MIGRATIONS
# =========================================================

def _add_missing_columns(conn, table, columns):
    """Add missing columns without deleting existing data."""

    existing = {
        row["name"]
        for row in conn.execute(
            f"PRAGMA table_info({table})"
        ).fetchall()
    }

    for column_name, definition in columns.items():

        if column_name not in existing:
            conn.execute(
                f"ALTER TABLE {table} "
                f"ADD COLUMN {column_name} {definition}"
            )


def _ensure_discovery_table(conn):
    """Create the discovered-businesses table if necessary."""

    conn.execute("""
        CREATE TABLE IF NOT EXISTS discovered_businesses (
            place_id TEXT PRIMARY KEY,
            business_name TEXT,
            address TEXT,
            last_query TEXT,
            first_seen_at TEXT NOT NULL,
            last_seen_at TEXT NOT NULL
        )
    """)


# =========================================================
# INITIALIZE DATABASE
# =========================================================

def init_db():
    """Create tables and safely migrate older databases."""

    with get_connection() as conn:

        conn.execute("""
            CREATE TABLE IF NOT EXISTS leads (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                place_id TEXT UNIQUE,
                business_name TEXT NOT NULL,
                address TEXT,
                website TEXT,
                rating REAL,
                user_rating_count INTEGER,

                business_json TEXT NOT NULL DEFAULT '{}',
                audit_json TEXT NOT NULL DEFAULT '{}',
                analysis_json TEXT NOT NULL DEFAULT '{}',
                scores_json TEXT NOT NULL DEFAULT '{}',

                social_json TEXT NOT NULL DEFAULT '{}',
                competitor_json TEXT NOT NULL DEFAULT '{}',
                website_research_json TEXT NOT NULL DEFAULT '{}',

                created_at TEXT NOT NULL,
                last_analyzed_at TEXT
            )
        """)

        _add_missing_columns(
            conn,
            "leads",
            {
                "place_id": "TEXT",
                "business_name": "TEXT",
                "address": "TEXT",
                "website": "TEXT",
                "rating": "REAL",
                "user_rating_count": "INTEGER",
                "business_json": "TEXT NOT NULL DEFAULT '{}'",
                "audit_json": "TEXT NOT NULL DEFAULT '{}'",
                "analysis_json": "TEXT NOT NULL DEFAULT '{}'",
                "scores_json": "TEXT NOT NULL DEFAULT '{}'",
                "social_json": "TEXT NOT NULL DEFAULT '{}'",
                "competitor_json": "TEXT NOT NULL DEFAULT '{}'",
                "website_research_json": "TEXT NOT NULL DEFAULT '{}'",
                "created_at": "TEXT",
                "last_analyzed_at": "TEXT",
            },
        )

        conn.execute("""
            CREATE TABLE IF NOT EXISTS research_runs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                lead_id INTEGER NOT NULL,

                business_json TEXT NOT NULL DEFAULT '{}',
                audit_json TEXT NOT NULL DEFAULT '{}',
                analysis_json TEXT NOT NULL DEFAULT '{}',
                scores_json TEXT NOT NULL DEFAULT '{}',

                social_json TEXT NOT NULL DEFAULT '{}',
                competitor_json TEXT NOT NULL DEFAULT '{}',
                website_research_json TEXT NOT NULL DEFAULT '{}',

                search_query TEXT NOT NULL DEFAULT '',
                researched_at TEXT NOT NULL,

                FOREIGN KEY (lead_id)
                    REFERENCES leads(id)
                    ON DELETE CASCADE
            )
        """)

        _add_missing_columns(
            conn,
            "research_runs",
            {
                "social_json": "TEXT NOT NULL DEFAULT '{}'",
                "competitor_json": "TEXT NOT NULL DEFAULT '{}'",
                "website_research_json": "TEXT NOT NULL DEFAULT '{}'",
                "search_query": "TEXT NOT NULL DEFAULT ''",
            },
        )

        conn.execute("""
            CREATE TABLE IF NOT EXISTS search_history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                search_query TEXT NOT NULL,
                result_count INTEGER DEFAULT 0,
                searched_at TEXT NOT NULL
            )
        """)

        _ensure_discovery_table(conn)

        conn.execute("""
            CREATE INDEX IF NOT EXISTS idx_research_lead
            ON research_runs(lead_id)
        """)

        conn.execute("""
            CREATE INDEX IF NOT EXISTS idx_research_date
            ON research_runs(researched_at)
        """)

        conn.execute("""
            CREATE INDEX IF NOT EXISTS idx_search_date
            ON search_history(searched_at)
        """)

        conn.execute("""
            CREATE INDEX IF NOT EXISTS idx_leads_analysis_date
            ON leads(last_analyzed_at)
        """)

        conn.execute("""
            CREATE INDEX IF NOT EXISTS idx_leads_place_id
            ON leads(place_id)
        """)

        # Repair missing creation timestamps in older records.
        timestamp = _get_timestamp()

        conn.execute("""
            UPDATE leads
            SET created_at = ?
            WHERE created_at IS NULL OR created_at = ''
        """, (timestamp,))


# =========================================================
# SAVE LEAD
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
    """
    Save or update a business and preserve every research run.

    Latest analysis is stored in leads.
    Individual analysis runs are stored in research_runs.
    """

    business = _normalize_data(
        business,
        "Business information",
    )

    audit = _normalize_data(
        audit,
        "Website audit information",
    )

    analysis = _normalize_data(
        analysis,
        "AI analysis",
    )

    scores = _normalize_data(
        scores,
        "Lead scores",
    )

    social = _normalize_data(
        social,
        "Social discovery information",
    )

    website_research = _normalize_data(
        website_research,
        "Website research information",
    )

    if competitor_data is None:
        competitor_data = {}

    if not isinstance(competitor_data, (dict, list)):
        competitor_data = _normalize_data(
            competitor_data,
            "Competitor information",
        )

    place_id = business.get("place_id")
    business_name = business.get("name")

    if not isinstance(place_id, str) or not place_id.strip():
        raise ValueError(
            "Business Place ID is required to save a lead."
        )

    if not isinstance(business_name, str) or not business_name.strip():
        raise ValueError(
            "Business name is required."
        )

    search_query = str(search_query or "").strip()

    timestamp = _get_timestamp()

    business_json = _serialize(business)
    audit_json = _serialize(audit)
    analysis_json = _serialize(analysis)
    scores_json = _serialize(scores)
    social_json = _serialize(social)
    competitor_json = _serialize(competitor_data)
    website_research_json = _serialize(website_research)

    with get_connection() as conn:

        conn.execute("""
            INSERT INTO leads (
                place_id,
                business_name,
                address,
                website,
                rating,
                user_rating_count,

                business_json,
                audit_json,
                analysis_json,
                scores_json,

                social_json,
                competitor_json,
                website_research_json,

                created_at,
                last_analyzed_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)

            ON CONFLICT(place_id) DO UPDATE SET

                business_name = excluded.business_name,
                address = excluded.address,
                website = excluded.website,
                rating = excluded.rating,
                user_rating_count = excluded.user_rating_count,

                business_json = excluded.business_json,
                audit_json = excluded.audit_json,
                analysis_json = excluded.analysis_json,
                scores_json = excluded.scores_json,

                social_json = excluded.social_json,
                competitor_json = excluded.competitor_json,
                website_research_json = excluded.website_research_json,

                last_analyzed_at = excluded.last_analyzed_at

        """, (
            place_id.strip(),
            business_name.strip(),
            business.get("address"),
            business.get("website"),
            business.get("rating"),
            business.get("user_rating_count"),

            business_json,
            audit_json,
            analysis_json,
            scores_json,

            social_json,
            competitor_json,
            website_research_json,

            timestamp,
            timestamp,
        ))

        row = conn.execute(
            "SELECT id FROM leads WHERE place_id = ?",
            (place_id.strip(),),
        ).fetchone()

        if row is None:
            raise RuntimeError(
                "Could not retrieve the saved lead."
            )

        lead_id = int(row["id"])

        conn.execute("""
            INSERT INTO research_runs (
                lead_id,

                business_json,
                audit_json,
                analysis_json,
                scores_json,

                social_json,
                competitor_json,
                website_research_json,

                search_query,
                researched_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            lead_id,

            business_json,
            audit_json,
            analysis_json,
            scores_json,

            social_json,
            competitor_json,
            website_research_json,

            search_query,
            timestamp,
        ))

        return lead_id


# =========================================================
# SAVE SEARCH HISTORY
# =========================================================

def save_search_history(
    search_query: str,
    result_count: int = 0,
) -> int:
    """Save one business discovery search."""

    if (
        not isinstance(search_query, str)
        or not search_query.strip()
    ):
        raise ValueError(
            "Search query cannot be empty."
        )

    try:
        result_count = max(0, int(result_count))

    except (TypeError, ValueError):
        result_count = 0

    with get_connection() as conn:

        cursor = conn.execute("""
            INSERT INTO search_history (
                search_query,
                result_count,
                searched_at
            )
            VALUES (?, ?, ?)
        """, (
            search_query.strip(),
            result_count,
            _get_timestamp(),
        ))

        return int(cursor.lastrowid)


# =========================================================
# LIST SEARCH HISTORY
# =========================================================

def list_search_history(limit: int = 50) -> list[dict]:
    """Return recent business searches."""

    limit = _safe_limit(limit, 50)

    with get_connection() as conn:

        rows = conn.execute("""
            SELECT
                id,
                search_query,
                result_count,
                searched_at
            FROM search_history
            ORDER BY searched_at DESC, id DESC
            LIMIT ?
        """, (limit,)).fetchall()

        return [dict(row) for row in rows]


# =========================================================
# LIST SAVED LEADS  (UPDATED: includes all JSON blobs)
# =========================================================

def list_leads(limit: int = 100) -> list[dict]:
    """
    Return saved businesses with ALL research JSON blobs
    (business, audit, analysis, scores, social, competitor,
    website_research) so that reopening a saved lead shows
    the full analysis instead of 'no saved AI analysis'.
    """

    limit = _safe_limit(limit)

    with get_connection() as conn:

        rows = conn.execute("""
            SELECT
                id,
                place_id,
                business_name,
                address,
                website,
                rating,
                user_rating_count,

                business_json,
                audit_json,
                analysis_json,
                scores_json,
                social_json,
                competitor_json,
                website_research_json,

                created_at,
                last_analyzed_at
            FROM leads
            ORDER BY
                COALESCE(last_analyzed_at, created_at) DESC,
                id DESC
            LIMIT ?
        """, (limit,)).fetchall()

        results = []

        json_fields = [
            "business_json",
            "audit_json",
            "analysis_json",
            "scores_json",
            "social_json",
            "competitor_json",
            "website_research_json",
        ]

        for row in rows:
            item = dict(row)

            for key in json_fields:
                value = item.pop(key, None)
                item[key.replace("_json", "")] = _deserialize(value)

            results.append(_restore_business_data(item))

        return results


# =========================================================
# SEARCH SAVED LEADS  (UPDATED: includes all JSON blobs)
# =========================================================

def search_saved_leads(
    query: str,
    limit: int = 100,
) -> list[dict]:
    """
    Search saved businesses by name, address, website or Place ID.
    Returns the full JSON blobs so the sidebar can reopen any
    matching lead with its complete analysis.
    """

    if not isinstance(query, str) or not query.strip():
        return []

    search_term = f"%{query.strip()}%"
    limit = _safe_limit(limit)

    with get_connection() as conn:

        rows = conn.execute("""
            SELECT
                id,
                place_id,
                business_name,
                address,
                website,
                rating,
                user_rating_count,

                business_json,
                audit_json,
                analysis_json,
                scores_json,
                social_json,
                competitor_json,
                website_research_json,

                created_at,
                last_analyzed_at
            FROM leads
            WHERE
                business_name LIKE ?
                OR address LIKE ?
                OR website LIKE ?
                OR place_id LIKE ?
            ORDER BY
                COALESCE(last_analyzed_at, created_at) DESC,
                id DESC
            LIMIT ?
        """, (
            search_term,
            search_term,
            search_term,
            search_term,
            limit,
        )).fetchall()

        results = []

        json_fields = [
            "business_json",
            "audit_json",
            "analysis_json",
            "scores_json",
            "social_json",
            "competitor_json",
            "website_research_json",
        ]

        for row in rows:
            item = dict(row)

            for key in json_fields:
                value = item.pop(key, None)
                item[key.replace("_json", "")] = _deserialize(value)

            results.append(_restore_business_data(item))

        return results


# =========================================================
# GET COMPLETE LEAD DETAILS
# =========================================================

def get_lead(lead_id: int) -> dict | None:
    """Retrieve the latest saved research for a business."""

    lead_id = _safe_id(lead_id)

    if lead_id is None:
        return None

    with get_connection() as conn:

        row = conn.execute(
            "SELECT * FROM leads WHERE id = ?",
            (lead_id,),
        ).fetchone()

        if row is None:
            return None

        result = dict(row)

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
            value = result.pop(key, None)
            result[key.replace("_json", "")] = _deserialize(value)

        return _restore_business_data(result)


# =========================================================
# GET RESEARCH HISTORY FOR A BUSINESS
# =========================================================

def get_lead_history(
    lead_id: int,
    limit: int = 50,
) -> list[dict]:
    """Retrieve previous research runs for a business."""

    lead_id = _safe_id(lead_id)

    if lead_id is None:
        return []

    limit = _safe_limit(limit, 50)

    with get_connection() as conn:

        rows = conn.execute("""
            SELECT
                research_runs.*,
                leads.business_name,
                leads.place_id,
                leads.address,
                leads.website,
                leads.rating,
                leads.user_rating_count
            FROM research_runs

            JOIN leads
                ON research_runs.lead_id = leads.id

            WHERE research_runs.lead_id = ?

            ORDER BY researched_at DESC, research_runs.id DESC
            LIMIT ?
        """, (
            lead_id,
            limit,
        )).fetchall()

        results = []

        json_fields = [
            "business_json",
            "audit_json",
            "analysis_json",
            "scores_json",
            "social_json",
            "competitor_json",
            "website_research_json",
        ]

        for row in rows:
            item = dict(row)

            for key in json_fields:
                value = item.pop(key, None)
                item[key.replace("_json", "")] = _deserialize(value)

            results.append(_restore_business_data(item))

        return results


# =========================================================
# LIST ALL RESEARCH RUNS
# =========================================================

def list_research_runs(limit: int = 100) -> list[dict]:
    """Return a summary of recent research activity."""

    limit = _safe_limit(limit)

    with get_connection() as conn:

        rows = conn.execute("""
            SELECT
                research_runs.id,
                research_runs.lead_id,
                leads.business_name,
                leads.address,
                research_runs.search_query,
                research_runs.researched_at
            FROM research_runs

            JOIN leads
                ON research_runs.lead_id = leads.id

            ORDER BY
                research_runs.researched_at DESC,
                research_runs.id DESC

            LIMIT ?
        """, (limit,)).fetchall()

        return [dict(row) for row in rows]


# =========================================================
# DELETE LEAD
# =========================================================

def delete_lead(lead_id: int) -> bool:
    """Delete a saved business and its research history."""

    lead_id = _safe_id(lead_id)

    if lead_id is None:
        return False

    with get_connection() as conn:

        cursor = conn.execute(
            "DELETE FROM leads WHERE id = ?",
            (lead_id,),
        )

        return cursor.rowcount > 0


# =========================================================
# RECORD DISCOVERED BUSINESSES
# =========================================================

def record_discoveries(
    businesses,
    search_query: str = "",
) -> int:
    """Record businesses returned by a discovery search."""

    timestamp = _get_timestamp()
    search_query = str(search_query or "").strip()

    items = []

    for business in businesses or []:
        try:
            business = _normalize_data(
                business,
                "Business",
            )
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

    unique_items = {
        item[0]: item
        for item in items
    }

    items = list(unique_items.values())

    with get_connection() as conn:

        _ensure_discovery_table(conn)

        if search_query:
            conn.execute("""
                INSERT INTO search_history (
                    search_query,
                    result_count,
                    searched_at
                )
                VALUES (?, ?, ?)
            """, (
                search_query,
                len(items),
                timestamp,
            ))

        for place_id, name, address in items:
            conn.execute("""
                INSERT INTO discovered_businesses (
                    place_id,
                    business_name,
                    address,
                    last_query,
                    first_seen_at,
                    last_seen_at
                )
                VALUES (?, ?, ?, ?, ?, ?)

                ON CONFLICT(place_id) DO UPDATE SET
                    business_name = excluded.business_name,
                    address = excluded.address,
                    last_query = excluded.last_query,
                    last_seen_at = excluded.last_seen_at
            """, (
                place_id,
                name,
                address,
                search_query,
                timestamp,
                timestamp,
            ))

    return len(items)


# =========================================================
# LIST DISCOVERED BUSINESSES
# =========================================================

def list_discovered_businesses(
    limit: int = 100,
    query: str = "",
) -> list[dict]:
    """Return businesses discovered through search."""

    limit = _safe_limit(limit)
    query = str(query or "").strip()

    with get_connection() as conn:

        _ensure_discovery_table(conn)

        if query:
            search_term = f"%{query}%"

            rows = conn.execute("""
                SELECT
                    discovered_businesses.place_id,
                    discovered_businesses.business_name,
                    discovered_businesses.address,
                    discovered_businesses.last_query,
                    discovered_businesses.first_seen_at,
                    discovered_businesses.last_seen_at,

                    leads.id AS lead_id

                FROM discovered_businesses

                LEFT JOIN leads
                    ON discovered_businesses.place_id = leads.place_id

                WHERE
                    discovered_businesses.business_name LIKE ?
                    OR discovered_businesses.address LIKE ?
                    OR discovered_businesses.last_query LIKE ?

                ORDER BY discovered_businesses.last_seen_at DESC

                LIMIT ?
            """, (
                search_term,
                search_term,
                search_term,
                limit,
            )).fetchall()
        else:
            rows = conn.execute("""
                SELECT
                    discovered_businesses.place_id,
                    discovered_businesses.business_name,
                    discovered_businesses.address,
                    discovered_businesses.last_query,
                    discovered_businesses.first_seen_at,
                    discovered_businesses.last_seen_at,

                    leads.id AS lead_id

                FROM discovered_businesses

                LEFT JOIN leads
                    ON discovered_businesses.place_id = leads.place_id

                ORDER BY discovered_businesses.last_seen_at DESC

                LIMIT ?
            """, (limit,)).fetchall()

        return [
            {
                **dict(row),
                "is_analysed": row["lead_id"] is not None,
            }
            for row in rows
        ]


# =========================================================
# OPEN ONE SPECIFIC RESEARCH RUN
# =========================================================

def get_research_run(run_id: int) -> dict | None:
    """Retrieve one specific research run."""

    run_id = _safe_id(run_id)

    if run_id is None:
        return None

    with get_connection() as conn:

        row = conn.execute("""
            SELECT
                research_runs.*,
                leads.business_name,
                leads.place_id,
                leads.address,
                leads.website,
                leads.rating,
                leads.user_rating_count

            FROM research_runs

            JOIN leads
                ON research_runs.lead_id = leads.id

            WHERE research_runs.id = ?
        """, (run_id,)).fetchone()

        if row is None:
            return None

        item = dict(row)

        for key in [
            "business_json",
            "audit_json",
            "analysis_json",
            "scores_json",
            "social_json",
            "competitor_json",
            "website_research_json",
        ]:
            value = item.pop(key, None)
            item[key.replace("_json", "")] = _deserialize(value)

        return _restore_business_data(item)


# =========================================================
# DASHBOARD STATISTICS
# =========================================================

def get_dashboard_stats(
    recent_limit: int = 8,
) -> dict:
    """Return dashboard statistics and recent research activity."""

    recent_limit = _safe_limit(recent_limit, 8)

    with get_connection() as conn:

        _ensure_discovery_table(conn)

        discovered = conn.execute("""
            SELECT COUNT(*)
            FROM (
                SELECT place_id FROM discovered_businesses
                UNION
                SELECT place_id FROM leads
            )
        """).fetchone()[0]

        analysed = conn.execute(
            "SELECT COUNT(*) FROM leads"
        ).fetchone()[0]

        saved_leads = analysed

        total_runs = conn.execute(
            "SELECT COUNT(*) FROM research_runs"
        ).fetchone()[0]

        total_searches = conn.execute(
            "SELECT COUNT(*) FROM search_history"
        ).fetchone()[0]

        lead_rows = conn.execute("""
            SELECT
                id,
                business_name,
                address,
                scores_json,
                created_at,
                last_analyzed_at
            FROM leads
            ORDER BY
                COALESCE(last_analyzed_at, created_at) DESC,
                id DESC
        """).fetchall()

        run_rows = conn.execute("""
            SELECT
                research_runs.id,
                research_runs.lead_id,
                leads.business_name,
                leads.address,
                research_runs.search_query,
                research_runs.scores_json,
                research_runs.researched_at
            FROM research_runs

            JOIN leads
                ON research_runs.lead_id = leads.id

            ORDER BY
                research_runs.researched_at DESC,
                research_runs.id DESC

            LIMIT ?
        """, (recent_limit,)).fetchall()

        search_rows = conn.execute("""
            SELECT
                search_query,
                result_count,
                searched_at
            FROM search_history
            ORDER BY searched_at DESC, id DESC
            LIMIT 5
        """).fetchall()

    leads = []

    opportunity_distribution = {
        "high": 0,
        "medium": 0,
        "low": 0,
        "unavailable": 0,
    }

    opportunity_scores = []

    for row in lead_rows:

        item = dict(row)

        scores = _deserialize(
            item.pop("scores_json", None)
        )

        if not isinstance(scores, dict):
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
        item["scores"] = _deserialize(
            item.pop("scores_json", None)
        )
        recent_runs.append(item)

    average_opportunity = (
        round(
            sum(opportunity_scores) / len(opportunity_scores),
            1,
        )
        if opportunity_scores
        else None
    )

    return {
        "discovered": int(discovered),
        "analysed": int(analysed),
        "saved_leads": int(saved_leads),

        "total_runs": int(total_runs),
        "total_searches": int(total_searches),

        "opportunity_distribution": opportunity_distribution,

        "average_marketing_opportunity": average_opportunity,

        "leads": leads,
        "recent_runs": recent_runs,

        "recent_searches": [
            dict(row)
            for row in search_rows
        ],
    }