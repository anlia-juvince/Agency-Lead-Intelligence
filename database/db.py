import json
import sqlite3
from pathlib import Path
from datetime import datetime, timezone

DB_PATH = Path(__file__).resolve().parent / "leads.sqlite3"


def get_connection():
    connection = sqlite3.connect(DB_PATH)
    connection.row_factory = sqlite3.Row
    return connection


def init_db():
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
            created_at TEXT NOT NULL
        )
        """)
        conn.commit()


def save_lead(business: dict, audit: dict, analysis: dict, scores: dict) -> int:
    created_at = datetime.now(timezone.utc).isoformat()
    with get_connection() as conn:
        conn.execute("""
        INSERT INTO leads (
            place_id, business_name, address, website, rating, user_rating_count,
            business_json, audit_json, analysis_json, scores_json, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(place_id) DO UPDATE SET
            business_name=excluded.business_name,
            address=excluded.address,
            website=excluded.website,
            rating=excluded.rating,
            user_rating_count=excluded.user_rating_count,
            business_json=excluded.business_json,
            audit_json=excluded.audit_json,
            analysis_json=excluded.analysis_json,
            scores_json=excluded.scores_json,
            created_at=excluded.created_at
        """, (
            business.get("place_id"), business.get("name"), business.get("address"),
            business.get("website"), business.get("rating"),
            business.get("user_rating_count"), json.dumps(business),
            json.dumps(audit), json.dumps(analysis), json.dumps(scores), created_at
        ))
        row = conn.execute(
            "SELECT id FROM leads WHERE place_id = ?", (business.get("place_id"),)
        ).fetchone()
        conn.commit()
        return int(row["id"])


def list_leads(limit: int = 100) -> list[dict]:
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT id, business_name, address, website, rating, created_at "
            "FROM leads ORDER BY created_at DESC LIMIT ?", (limit,)
        ).fetchall()
        return [dict(row) for row in rows]


def get_lead(lead_id: int) -> dict | None:
    with get_connection() as conn:
        row = conn.execute("SELECT * FROM leads WHERE id = ?", (lead_id,)).fetchone()
        if row is None:
            return None
        result = dict(row)
        for key in ["business_json", "audit_json", "analysis_json", "scores_json"]:
            result[key.replace("_json", "")] = json.loads(result.pop(key))
        return result
