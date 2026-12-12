
import json
import sqlite3

from pathlib import Path
from datetime import datetime, timezone
from contextlib import contextmanager


DB_PATH = Path(__file__).resolve().parent / "leads.sqlite3"


# ---------------------------------------------------------
# DATABASE CONNECTION
# ---------------------------------------------------------

@contextmanager
def get_connection():
    """Create and safely close a SQLite connection."""

    connection = sqlite3.connect(
        DB_PATH,
        timeout=30,
    )

    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA busy_timeout = 30000")

    try:
        yield connection
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


# ---------------------------------------------------------
# SERIALIZATION HELPERS
# ---------------------------------------------------------

def _serialize(data) -> str:
    """Convert dictionaries and Pydantic models into JSON."""

    if hasattr(data, "model_dump"):
        data = data.model_dump(mode="json")

    return json.dumps(
        data if data is not None else {},
        ensure_ascii=False,
        default=str,
    )


def _deserialize(data: str | None) -> dict:
    """Safely convert stored JSON into Python data."""

    if not data:
        return {}

    try:
        result = json.loads(data)
        return result if isinstance(result, dict) else {}
    except (json.JSONDecodeError, TypeError):
        return {}


# ---------------------------------------------------------
# INITIALIZE DATABASE
# ---------------------------------------------------------

def init_db():
    """Create the leads table and migrate older databases."""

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

                business_json TEXT NOT NULL,
                audit_json TEXT NOT NULL,
                analysis_json TEXT NOT NULL,
                scores_json TEXT NOT NULL,

                social_json TEXT NOT NULL DEFAULT '{}',

                created_at TEXT NOT NULL
            )
        """)

        # Check existing columns before migrating.
        existing_columns = {
            row["name"]
            for row in conn.execute(
                "PRAGMA table_info(leads)"
            ).fetchall()
        }

        # Add social_json to databases created by the older version.
        if "social_json" not in existing_columns:
            conn.execute("""
                ALTER TABLE leads
                ADD COLUMN social_json TEXT NOT NULL DEFAULT '{}'
            """)


# ---------------------------------------------------------
# SAVE LEAD
# ---------------------------------------------------------

def save_lead(
    business: dict,
    audit: dict,
    analysis,
    scores: dict,
    social: dict | None = None,
) -> int:
    """
    Save or update a business lead.

    Existing leads are updated using their Google Place ID.
    Social discovery data is optional.
    """

    if not isinstance(business, dict):
        raise ValueError("Business information must be a dictionary.")

    place_id = business.get("place_id")

    if not place_id:
        raise ValueError("Business Place ID is required to save a lead.")

    if not business.get("name"):
        raise ValueError("Business name is required.")

    created_at = datetime.now(timezone.utc).isoformat()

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
                created_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)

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
                created_at = excluded.created_at

        """, (
            place_id,
            business.get("name"),
            business.get("address"),
            business.get("website"),
            business.get("rating"),
            business.get("user_rating_count"),
            _serialize(business),
            _serialize(audit),
            _serialize(analysis),
            _serialize(scores),
            _serialize(social),
            created_at,
        ))

        row = conn.execute(
            "SELECT id FROM leads WHERE place_id = ?",
            (place_id,),
        ).fetchone()

        if row is None:
            raise RuntimeError("Could not retrieve the saved lead.")

        return int(row["id"])


# ---------------------------------------------------------
# LIST SAVED LEADS
# ---------------------------------------------------------

def list_leads(limit: int = 100) -> list[dict]:
    """Return a summary of the most recently saved leads."""

    limit = max(1, min(int(limit), 1000))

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
                created_at
            FROM leads
            ORDER BY created_at DESC
            LIMIT ?
        """, (limit,)).fetchall()

        return [dict(row) for row in rows]


# ---------------------------------------------------------
# GET COMPLETE LEAD DETAILS
# ---------------------------------------------------------

def get_lead(lead_id: int) -> dict | None:
    """Retrieve a lead with all its stored information."""

    with get_connection() as conn:

        row = conn.execute(
            "SELECT * FROM leads WHERE id = ?",
            (lead_id,),
        ).fetchone()

        if row is None:
            return None

        result = dict(row)

        # Convert stored JSON columns back into Python dictionaries.
        json_fields = [
            "business_json",
            "audit_json",
            "analysis_json",
            "scores_json",
            "social_json",
        ]

        for key in json_fields:
            if key in result:
                value = result.pop(key)
                result[key.replace("_json", "")] = _deserialize(value)

        return result


# ---------------------------------------------------------
# DELETE LEAD
# ---------------------------------------------------------

def delete_lead(lead_id: int) -> bool:
    """Delete a saved lead by its database ID."""

    with get_connection() as conn:

        cursor = conn.execute(
            "DELETE FROM leads WHERE id = ?",
            (lead_id,),
        )

        return cursor.rowcount > 0
