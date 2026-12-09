"""Resolve24: Rapid 24-Hour Society Problem Reporting & Resolution Server."""

from __future__ import annotations

import base64
from datetime import datetime, timedelta, timezone
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import mimetypes
import os
from pathlib import Path
import sqlite3
import threading
import uuid
from urllib.parse import parse_qs, urlparse

BASE_DIR = Path(__file__).resolve().parent
STATIC_DIR = BASE_DIR / "public"
IS_VERCEL = bool(os.environ.get("VERCEL") or os.environ.get("AWS_LAMBDA_FUNCTION_NAME"))
DATA_DIR = Path("/tmp") if IS_VERCEL else BASE_DIR
UPLOAD_DIR = DATA_DIR / "uploads"
DB_PATH = DATA_DIR / "resolve24.db"

VALID_CATEGORIES = {
    "Water Supply",
    "Power & Streetlights",
    "Sanitation & Waste",
    "Roads & Potholes",
    "Drainage & Flooding",
    "Public Safety",
    "Parks & Noise",
}

VALID_PRIORITIES = {"Critical", "High", "Normal"}
VALID_STATUSES = {"Reported", "Assigned", "In Progress", "Resolved"}

CATEGORY_TEAMS = {
    "Water Supply": "Rapid Plumbing & Waterworks Unit",
    "Power & Streetlights": "24/7 Electrical Grid Squad",
    "Sanitation & Waste": "Civic Hygiene & Waste Crew",
    "Roads & Potholes": "Rapid Road Patching Team",
    "Drainage & Flooding": "Stormwater & Drainage Response",
    "Public Safety": "Neighborhood Safety & Patrol",
    "Parks & Noise": "Community Maintenance Unit",
}

DB_LOCK = threading.Lock()
_DB_READY = False


def utc_now() -> datetime:
    """Return the current UTC timestamp."""
    return datetime.now(timezone.utc)


def to_iso(dt: datetime) -> str:
    """Format a datetime as an ISO-8601 UTC string."""
    return dt.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def parse_iso(value: str) -> datetime:
    """Parse an ISO-8601 UTC timestamp string."""
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def get_connection() -> sqlite3.Connection:
    """Create a SQLite connection with row dictionary access."""
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


def init_db() -> None:
    """Initialize database tables and seed sample society issues if empty."""
    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    with DB_LOCK:
        conn = get_connection()
        try:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS issues (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    ticket_code TEXT UNIQUE NOT NULL,
                    title TEXT NOT NULL,
                    category TEXT NOT NULL,
                    location TEXT NOT NULL,
                    description TEXT NOT NULL,
                    priority TEXT NOT NULL DEFAULT 'High',
                    status TEXT NOT NULL DEFAULT 'Reported',
                    assigned_team TEXT NOT NULL,
                    reporter_name TEXT NOT NULL,
                    reporter_contact TEXT DEFAULT '',
                    image_url TEXT DEFAULT '',
                    upvotes INTEGER NOT NULL DEFAULT 1,
                    created_at TEXT NOT NULL,
                    sla_deadline TEXT NOT NULL,
                    resolved_at TEXT DEFAULT ''
                );

                CREATE TABLE IF NOT EXISTS issue_updates (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    issue_id INTEGER NOT NULL,
                    author TEXT NOT NULL,
                    role TEXT NOT NULL DEFAULT 'Responder',
                    message TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    FOREIGN KEY (issue_id) REFERENCES issues(id) ON DELETE CASCADE
                );
                """
            )
            count = conn.execute("SELECT COUNT(*) FROM issues").fetchone()[0]
            if count == 0:
                seed_sample_data(conn)
            conn.commit()
        finally:
            conn.close()


def ensure_db() -> None:
    """Ensure the SQLite schema and seed data exist (safe for serverless cold starts)."""
    global _DB_READY
    if not _DB_READY or not DB_PATH.exists():
        init_db()
        _DB_READY = True


def seed_sample_data(conn: sqlite3.Connection) -> None:
    """Insert realistic society issues showcasing the 24-hour resolution guarantee."""
    now = utc_now()
    samples = [
        {
            "ticket_code": "R24-1041",
            "title": "Burst main water pipe flooding Elm Street junction",
            "category": "Water Supply",
            "location": "Elm Street & 4th Avenue, Sector B",
            "description": (
                "Underground water supply line ruptured near the corner hydrant. "
                "Clean water is pooling across two lanes and pressure dropped in nearby apartments."
            ),
            "priority": "Critical",
            "status": "In Progress",
            "assigned_team": CATEGORY_TEAMS["Water Supply"],
            "reporter_name": "Ananya Sharma",
            "reporter_contact": "ananya.s@example.com",
            "upvotes": 19,
            "hours_ago": 20.5,
            "resolved_hours_after": None,
            "updates": [
                (
                    "Dispatch Desk",
                    "System",
                    "Auto-routed to Rapid Plumbing & Waterworks Unit with 24-hour SLA.",
                    19.4,
                ),
                (
                    "R. Verma (Field Lead)",
                    "Responder",
                    "Isolation valve shut off; crew on-site replacing the 6-inch coupling.",
                    6.0,
                ),
            ],
        },
        {
            "ticket_code": "R24-1042",
            "title": "Six consecutive streetlights out near Community Park",
            "category": "Power & Streetlights",
            "location": "Oakwood Lane, North Gate Walkway",
            "description": (
                "Entire pedestrian stretch beside the park gate has been pitch dark since dusk, "
                "making evening walks unsafe for seniors and school commuters."
            ),
            "priority": "High",
            "status": "Assigned",
            "assigned_team": CATEGORY_TEAMS["Power & Streetlights"],
            "reporter_name": "Marcus Chen",
            "reporter_contact": "",
            "upvotes": 12,
            "hours_ago": 11.0,
            "resolved_hours_after": None,
            "updates": [
                (
                    "Dispatch Desk",
                    "System",
                    "Assigned to 24/7 Electrical Grid Squad. Feeder box inspection scheduled.",
                    10.8,
                ),
            ],
        },
        {
            "ticket_code": "R24-1043",
            "title": "Overflowing waste bin & blocked alleyway behind Market Block",
            "category": "Sanitation & Waste",
            "location": "Central Market Service Alley, Block C",
            "description": (
                "Commercial waste compactor has overflowed onto the service road, attracting stray animals "
                "and causing strong odor near residential balconies."
            ),
            "priority": "High",
            "status": "Reported",
            "assigned_team": CATEGORY_TEAMS["Sanitation & Waste"],
            "reporter_name": "Priya Nair",
            "reporter_contact": "",
            "upvotes": 8,
            "hours_ago": 2.5,
            "resolved_hours_after": None,
            "updates": [
                (
                    "Dispatch Desk",
                    "System",
                    "Ticket logged. 24-hour SLA timer started.",
                    2.5,
                ),
            ],
        },
        {
            "ticket_code": "R24-1044",
            "title": "Deep pothole damaging bikes at School Crossing",
            "category": "Roads & Potholes",
            "location": "Maple Avenue, opposite Greenwood High",
            "description": (
                "Heavy rain washed out a 2-foot asphalt patch right before the pedestrian zebra crossing. "
                "Two cyclists fell this morning."
            ),
            "priority": "Critical",
            "status": "Resolved",
            "assigned_team": CATEGORY_TEAMS["Roads & Potholes"],
            "reporter_name": "David Morales",
            "reporter_contact": "",
            "upvotes": 27,
            "hours_ago": 22.0,
            "resolved_hours_after": 9.5,
            "updates": [
                (
                    "Dispatch Desk",
                    "System",
                    "Priority flagged as Critical due to school zone proximity.",
                    21.9,
                ),
                (
                    "Rapid Road Patching Team",
                    "Responder",
                    "Cold-mix asphalt fill compacted and safety cones cleared. Road open.",
                    12.5,
                ),
            ],
        },
        {
            "ticket_code": "R24-1045",
            "title": "Clogged storm drain causing knee-deep waterlogging",
            "category": "Drainage & Flooding",
            "location": "Lotus Enclave Phase 2, Basement Ramp",
            "description": (
                "Plastic debris jammed the main storm grate, leaving rainwater backed up across the exit lane."
            ),
            "priority": "Normal",
            "status": "Resolved",
            "assigned_team": CATEGORY_TEAMS["Drainage & Flooding"],
            "reporter_name": "Sonia Kapoor",
            "reporter_contact": "",
            "upvotes": 15,
            "hours_ago": 30.0,
            "resolved_hours_after": 14.2,
            "updates": [
                (
                    "Stormwater & Drainage Response",
                    "Responder",
                    "Suction jetting completed, grate cleared and sanitized within 14.2 hours.",
                    15.8,
                ),
            ],
        },
    ]

    for item in samples:
        created_dt = now - timedelta(hours=item["hours_ago"])
        deadline_dt = created_dt + timedelta(hours=24)
        resolved_str = ""
        if item["resolved_hours_after"] is not None:
            resolved_str = to_iso(created_dt + timedelta(hours=item["resolved_hours_after"]))

        cursor = conn.execute(
            """
            INSERT INTO issues (
                ticket_code, title, category, location, description,
                priority, status, assigned_team, reporter_name, reporter_contact,
                image_url, upvotes, created_at, sla_deadline, resolved_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                item["ticket_code"],
                item["title"],
                item["category"],
                item["location"],
                item["description"],
                item["priority"],
                item["status"],
                item["assigned_team"],
                item["reporter_name"],
                item["reporter_contact"],
                "",
                item["upvotes"],
                to_iso(created_dt),
                to_iso(deadline_dt),
                resolved_str,
            ),
        )
        issue_id = cursor.lastrowid
        for author, role, msg, update_hours_ago in item["updates"]:
            update_dt = now - timedelta(hours=update_hours_ago)
            conn.execute(
                """
                INSERT INTO issue_updates (issue_id, author, role, message, created_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (issue_id, author, role, msg, to_iso(update_dt)),
            )


def save_data_url_image(data_url: str) -> str:
    """Validate and persist a base64 data URL image into uploads/, returning its relative URL."""
    if not data_url:
        return ""
    if not data_url.startswith("data:image/"):
        raise ValueError("Invalid image format.")
    header, _, b64_payload = data_url.partition(",")
    if ";base64" not in header or not b64_payload:
        raise ValueError("Image must be base64 encoded.")

    mime_part = header.split(";")[0].replace("data:", "")
    ext_map = {
        "image/png": ".png",
        "image/jpeg": ".jpg",
        "image/jpg": ".jpg",
        "image/webp": ".webp",
        "image/gif": ".gif",
    }
    ext = ext_map.get(mime_part)
    if not ext:
        raise ValueError("Unsupported image type. Use PNG, JPG, WEBP, or GIF.")

    raw = base64.b64decode(b64_payload, validate=True)
    if len(raw) > 3 * 1024 * 1024:
        raise ValueError("Image size exceeds 3 MB limit.")

    if IS_VERCEL:
        return data_url

    filename = f"{uuid.uuid4().hex}{ext}"
    target = UPLOAD_DIR / filename
    target.write_bytes(raw)
    return f"/uploads/{filename}"


def serialize_issue(row: sqlite3.Row, updates: list[sqlite3.Row] | None = None) -> dict:
    """Convert a database issue row and optional timeline updates into an API dictionary."""
    created_dt = parse_iso(row["created_at"])
    deadline_dt = parse_iso(row["sla_deadline"])
    resolved_at = row["resolved_at"] or ""
    now = utc_now()

    if resolved_at:
        resolved_dt = parse_iso(resolved_at)
        resolution_hours = round((resolved_dt - created_dt).total_seconds() / 3600, 2)
        met_24h_sla = resolved_dt <= deadline_dt
        remaining_seconds = 0
    else:
        resolution_hours = None
        met_24h_sla = None
        remaining_seconds = int((deadline_dt - now).total_seconds())

    payload = {
        "id": row["id"],
        "ticket_code": row["ticket_code"],
        "title": row["title"],
        "category": row["category"],
        "location": row["location"],
        "description": row["description"],
        "priority": row["priority"],
        "status": row["status"],
        "assigned_team": row["assigned_team"],
        "reporter_name": row["reporter_name"],
        "image_url": row["image_url"],
        "upvotes": row["upvotes"],
        "created_at": row["created_at"],
        "sla_deadline": row["sla_deadline"],
        "resolved_at": resolved_at,
        "remaining_seconds": remaining_seconds,
        "resolution_hours": resolution_hours,
        "met_24h_sla": met_24h_sla,
    }
    if updates is not None:
        payload["updates"] = [
            {
                "id": u["id"],
                "author": u["author"],
                "role": u["role"],
                "message": u["message"],
                "created_at": u["created_at"],
            }
            for u in updates
        ]
    return payload


def compute_stats(conn: sqlite3.Connection) -> dict:
    """Compute real-time 24-hour resolution KPIs across all issues."""
    rows = conn.execute("SELECT * FROM issues").fetchall()
    total = len(rows)
    active = 0
    resolved = 0
    resolved_within_24h = 0
    urgent_under_4h = 0
    resolution_hours_list: list[float] = []
    now = utc_now()

    for row in rows:
        created_dt = parse_iso(row["created_at"])
        deadline_dt = parse_iso(row["sla_deadline"])
        if row["status"] == "Resolved" and row["resolved_at"]:
            resolved += 1
            resolved_dt = parse_iso(row["resolved_at"])
            resolution_hours_list.append((resolved_dt - created_dt).total_seconds() / 3600)
            if resolved_dt <= deadline_dt:
                resolved_within_24h += 1
        else:
            active += 1
            remaining_sec = (deadline_dt - now).total_seconds()
            if remaining_sec <= 4 * 3600:
                urgent_under_4h += 1

    avg_hours = round(sum(resolution_hours_list) / len(resolution_hours_list), 1) if resolution_hours_list else 0.0
    sla_rate = round((resolved_within_24h / resolved) * 100) if resolved else 100

    return {
        "total_issues": total,
        "active_issues": active,
        "resolved_issues": resolved,
        "resolved_within_24h": resolved_within_24h,
        "urgent_under_4h": urgent_under_4h,
        "avg_resolution_hours": avg_hours,
        "sla_compliance_percent": sla_rate,
    }


def generate_ticket_code(conn: sqlite3.Connection) -> str:
    """Generate a sequential human-readable R24 ticket code."""
    row = conn.execute("SELECT COALESCE(MAX(id), 0) AS max_id FROM issues").fetchone()
    next_num = 1041 + int(row["max_id"])
    return f"R24-{next_num}"


class Resolve24Handler(BaseHTTPRequestHandler):
    """HTTP request handler serving the Resolve24 API and static assets."""

    server_version = "Resolve24/1.0"

    def log_message(self, format: str, *args: object) -> None:
        """Keep console logging concise."""
        print(f"[{self.log_date_time_string()}] {format % args}")

    def send_json(self, status: int, data: dict | list) -> None:
        """Write a JSON response with UTF-8 encoding."""
        body = json.dumps(data).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def read_json_body(self) -> dict:
        """Parse and validate a JSON request body."""
        length = int(self.headers.get("Content-Length", "0"))
        if length <= 0 or length > 5 * 1024 * 1024:
            raise ValueError("Invalid or oversized request body.")
        raw = self.rfile.read(length)
        parsed = json.loads(raw.decode("utf-8"))
        if not isinstance(parsed, dict):
            raise ValueError("JSON body must be an object.")
        return parsed

    def do_GET(self) -> None:
        """Route GET requests to API handlers or static files."""
        ensure_db()
        parsed = urlparse(self.path)
        path = parsed.path

        if path == "/api/health":
            self.send_json(HTTPStatus.OK, {"status": "ok"})
            return

        if path == "/api/stats":
            with DB_LOCK:
                conn = get_connection()
                try:
                    stats = compute_stats(conn)
                finally:
                    conn.close()
            self.send_json(HTTPStatus.OK, stats)
            return

        if path == "/api/issues":
            self.handle_list_issues(parse_qs(parsed.query))
            return

        if path.startswith("/api/issues/"):
            issue_id = self.parse_issue_id(path.removeprefix("/api/issues/"))
            if issue_id is None:
                self.send_json(HTTPStatus.BAD_REQUEST, {"error": "Invalid issue ID."})
                return
            self.handle_get_issue(issue_id)
            return

        self.serve_static(path)

    def do_POST(self) -> None:
        """Route POST requests to create issues, upvotes, or timeline updates."""
        ensure_db()
        path = urlparse(self.path).path

        if path == "/api/issues":
            self.handle_create_issue()
            return

        if path.startswith("/api/issues/") and path.endswith("/upvote"):
            id_part = path.removeprefix("/api/issues/").removesuffix("/upvote")
            issue_id = self.parse_issue_id(id_part)
            if issue_id is None:
                self.send_json(HTTPStatus.BAD_REQUEST, {"error": "Invalid issue ID."})
                return
            self.handle_upvote_issue(issue_id)
            return

        if path.startswith("/api/issues/") and path.endswith("/comments"):
            id_part = path.removeprefix("/api/issues/").removesuffix("/comments")
            issue_id = self.parse_issue_id(id_part)
            if issue_id is None:
                self.send_json(HTTPStatus.BAD_REQUEST, {"error": "Invalid issue ID."})
                return
            self.handle_add_comment(issue_id)
            return

        self.send_json(HTTPStatus.NOT_FOUND, {"error": "Endpoint not found."})

    def do_PATCH(self) -> None:
        """Route PATCH requests to update issue status, team, or resolution notes."""
        ensure_db()
        path = urlparse(self.path).path
        if path.startswith("/api/issues/"):
            issue_id = self.parse_issue_id(path.removeprefix("/api/issues/"))
            if issue_id is None:
                self.send_json(HTTPStatus.BAD_REQUEST, {"error": "Invalid issue ID."})
                return
            self.handle_patch_issue(issue_id)
            return
        self.send_json(HTTPStatus.NOT_FOUND, {"error": "Endpoint not found."})

    @staticmethod
    def parse_issue_id(segment: str) -> int | None:
        """Parse a positive integer issue ID from a URL segment."""
        clean = segment.strip("/")
        if not clean.isdigit():
            return None
        value = int(clean)
        return value if value > 0 else None

    def handle_list_issues(self, query: dict[str, list[str]]) -> None:
        """List society issues filtered by status, category, priority, or search query."""
        status_filter = (query.get("status", [""])[0] or "").strip()
        category_filter = (query.get("category", [""])[0] or "").strip()
        search_term = (query.get("q", [""])[0] or "").strip().lower()
        sort_by = (query.get("sort", ["urgent"])[0] or "urgent").strip()

        clauses = []
        params: list[str] = []

        if status_filter and status_filter != "All":
            if status_filter == "Active":
                clauses.append("status != 'Resolved'")
            else:
                clauses.append("status = ?")
                params.append(status_filter)

        if category_filter and category_filter != "All":
            clauses.append("category = ?")
            params.append(category_filter)

        if search_term:
            clauses.append(
                "(LOWER(title) LIKE ? OR LOWER(location) LIKE ? OR LOWER(description) LIKE ? OR LOWER(ticket_code) LIKE ?)"
            )
            like = f"%{search_term}%"
            params.extend([like, like, like, like])

        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""

        with DB_LOCK:
            conn = get_connection()
            try:
                rows = conn.execute(
                    f"SELECT * FROM issues {where_sql} ORDER BY id DESC", params
                ).fetchall()
                updates_rows = conn.execute(
                    "SELECT * FROM issue_updates ORDER BY id ASC"
                ).fetchall()
            finally:
                conn.close()

        updates_by_issue: dict[int, list[sqlite3.Row]] = {}
        for upd in updates_rows:
            updates_by_issue.setdefault(upd["issue_id"], []).append(upd)

        items = [
            serialize_issue(row, updates_by_issue.get(row["id"], []))
            for row in rows
        ]

        if sort_by == "urgent":
            items.sort(
                key=lambda x: (
                    1 if x["status"] == "Resolved" else 0,
                    x["remaining_seconds"],
                    -x["upvotes"],
                )
            )
        elif sort_by == "upvotes":
            items.sort(key=lambda x: (-x["upvotes"], -x["id"]))
        else:
            items.sort(key=lambda x: -x["id"])

        self.send_json(HTTPStatus.OK, {"issues": items})

    def handle_get_issue(self, issue_id: int) -> None:
        """Fetch a single issue and its activity timeline."""
        with DB_LOCK:
            conn = get_connection()
            try:
                row = conn.execute(
                    "SELECT * FROM issues WHERE id = ?", (issue_id,)
                ).fetchone()
                if not row:
                    self.send_json(HTTPStatus.NOT_FOUND, {"error": "Issue not found."})
                    return
                updates = conn.execute(
                    "SELECT * FROM issue_updates WHERE issue_id = ? ORDER BY id ASC",
                    (issue_id,),
                ).fetchall()
            finally:
                conn.close()

        self.send_json(HTTPStatus.OK, serialize_issue(row, updates))

    def handle_create_issue(self) -> None:
        """Validate and create a new 24-hour society issue ticket."""
        try:
            data = self.read_json_body()
        except (ValueError, json.JSONDecodeError) as exc:
            self.send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
            return

        title = str(data.get("title", "")).strip()
        category = str(data.get("category", "")).strip()
        location = str(data.get("location", "")).strip()
        description = str(data.get("description", "")).strip()
        priority = str(data.get("priority", "High")).strip()
        reporter_name = str(data.get("reporter_name", "")).strip()
        reporter_contact = str(data.get("reporter_contact", "")).strip()
        image_data = str(data.get("image_data", "")).strip()

        if len(title) < 5 or len(title) > 140:
            self.send_json(HTTPStatus.BAD_REQUEST, {"error": "Title must be 5 to 140 characters."})
            return
        if category not in VALID_CATEGORIES:
            self.send_json(HTTPStatus.BAD_REQUEST, {"error": "Select a valid society problem category."})
            return
        if len(location) < 3 or len(location) > 160:
            self.send_json(HTTPStatus.BAD_REQUEST, {"error": "Location must be 3 to 160 characters."})
            return
        if len(description) < 10 or len(description) > 1500:
            self.send_json(HTTPStatus.BAD_REQUEST, {"error": "Description must be 10 to 1500 characters."})
            return
        if priority not in VALID_PRIORITIES:
            priority = "High"
        if len(reporter_name) < 2 or len(reporter_name) > 80:
            self.send_json(HTTPStatus.BAD_REQUEST, {"error": "Please enter your name (2-80 chars)."})
            return

        try:
            image_url = save_data_url_image(image_data) if image_data else ""
        except ValueError as exc:
            self.send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
            return

        now = utc_now()
        deadline = now + timedelta(hours=24)
        assigned_team = CATEGORY_TEAMS[category]

        with DB_LOCK:
            conn = get_connection()
            try:
                ticket_code = generate_ticket_code(conn)
                cursor = conn.execute(
                    """
                    INSERT INTO issues (
                        ticket_code, title, category, location, description,
                        priority, status, assigned_team, reporter_name, reporter_contact,
                        image_url, upvotes, created_at, sla_deadline, resolved_at
                    ) VALUES (?, ?, ?, ?, ?, ?, 'Reported', ?, ?, ?, ?, 1, ?, ?, '')
                    """,
                    (
                        ticket_code,
                        title,
                        category,
                        location,
                        description,
                        priority,
                        assigned_team,
                        reporter_name,
                        reporter_contact,
                        image_url,
                        to_iso(now),
                        to_iso(deadline),
                    ),
                )
                issue_id = cursor.lastrowid
                conn.execute(
                    """
                    INSERT INTO issue_updates (issue_id, author, role, message, created_at)
                    VALUES (?, 'Dispatch Desk', 'System', ?, ?)
                    """,
                    (
                        issue_id,
                        f"Ticket {ticket_code} created and auto-routed to {assigned_team}. 24-hour SLA countdown active.",
                        to_iso(now),
                    ),
                )
                conn.commit()
                row = conn.execute("SELECT * FROM issues WHERE id = ?", (issue_id,)).fetchone()
                updates = conn.execute(
                    "SELECT * FROM issue_updates WHERE issue_id = ? ORDER BY id ASC",
                    (issue_id,),
                ).fetchall()
            finally:
                conn.close()

        self.send_json(HTTPStatus.CREATED, serialize_issue(row, updates))

    def handle_upvote_issue(self, issue_id: int) -> None:
        """Increment community confirmation/upvote count for an existing issue."""
        with DB_LOCK:
            conn = get_connection()
            try:
                row = conn.execute("SELECT * FROM issues WHERE id = ?", (issue_id,)).fetchone()
                if not row:
                    self.send_json(HTTPStatus.NOT_FOUND, {"error": "Issue not found."})
                    return
                conn.execute(
                    "UPDATE issues SET upvotes = upvotes + 1 WHERE id = ?", (issue_id,)
                )
                conn.commit()
                updated = conn.execute("SELECT * FROM issues WHERE id = ?", (issue_id,)).fetchone()
                updates = conn.execute(
                    "SELECT * FROM issue_updates WHERE issue_id = ? ORDER BY id ASC",
                    (issue_id,),
                ).fetchall()
            finally:
                conn.close()

        self.send_json(HTTPStatus.OK, serialize_issue(updated, updates))

    def handle_add_comment(self, issue_id: int) -> None:
        """Append a citizen or responder note to an issue timeline."""
        try:
            data = self.read_json_body()
        except (ValueError, json.JSONDecodeError) as exc:
            self.send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
            return

        author = str(data.get("author", "")).strip() or "Resident"
        role = str(data.get("role", "Resident")).strip()
        if role not in {"Resident", "Responder"}:
            role = "Resident"
        message = str(data.get("message", "")).strip()
        if len(message) < 3 or len(message) > 600:
            self.send_json(HTTPStatus.BAD_REQUEST, {"error": "Comment must be 3 to 600 characters."})
            return

        with DB_LOCK:
            conn = get_connection()
            try:
                row = conn.execute("SELECT * FROM issues WHERE id = ?", (issue_id,)).fetchone()
                if not row:
                    self.send_json(HTTPStatus.NOT_FOUND, {"error": "Issue not found."})
                    return
                conn.execute(
                    """
                    INSERT INTO issue_updates (issue_id, author, role, message, created_at)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (issue_id, author[:80], role, message, to_iso(utc_now())),
                )
                conn.commit()
                updates = conn.execute(
                    "SELECT * FROM issue_updates WHERE issue_id = ? ORDER BY id ASC",
                    (issue_id,),
                ).fetchall()
            finally:
                conn.close()

        self.send_json(HTTPStatus.CREATED, serialize_issue(row, updates))

    def handle_patch_issue(self, issue_id: int) -> None:
        """Update issue status, assigned team, or priority from the Responder Desk."""
        try:
            data = self.read_json_body()
        except (ValueError, json.JSONDecodeError) as exc:
            self.send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
            return

        new_status = str(data.get("status", "")).strip()
        new_team = str(data.get("assigned_team", "")).strip()
        note = str(data.get("note", "")).strip()
        responder_name = str(data.get("responder_name", "Rapid Response Officer")).strip()

        if new_status and new_status not in VALID_STATUSES:
            self.send_json(HTTPStatus.BAD_REQUEST, {"error": "Invalid status value."})
            return

        with DB_LOCK:
            conn = get_connection()
            try:
                row = conn.execute("SELECT * FROM issues WHERE id = ?", (issue_id,)).fetchone()
                if not row:
                    self.send_json(HTTPStatus.NOT_FOUND, {"error": "Issue not found."})
                    return

                target_status = new_status or row["status"]
                target_team = new_team[:100] if new_team else row["assigned_team"]
                now = utc_now()
                resolved_at = row["resolved_at"]

                if target_status == "Resolved" and not resolved_at:
                    resolved_at = to_iso(now)
                elif target_status != "Resolved":
                    resolved_at = ""

                conn.execute(
                    """
                    UPDATE issues
                    SET status = ?, assigned_team = ?, resolved_at = ?
                    WHERE id = ?
                    """,
                    (target_status, target_team, resolved_at, issue_id),
                )

                log_parts = []
                if new_status and new_status != row["status"]:
                    log_parts.append(f"Status updated to {target_status}.")
                if new_team and new_team != row["assigned_team"]:
                    log_parts.append(f"Reassigned to {target_team}.")
                if note:
                    log_parts.append(note)

                if log_parts:
                    conn.execute(
                        """
                        INSERT INTO issue_updates (issue_id, author, role, message, created_at)
                        VALUES (?, ?, 'Responder', ?, ?)
                        """,
                        (issue_id, responder_name[:80], " ".join(log_parts), to_iso(now)),
                    )

                conn.commit()
                updated = conn.execute("SELECT * FROM issues WHERE id = ?", (issue_id,)).fetchone()
                updates = conn.execute(
                    "SELECT * FROM issue_updates WHERE issue_id = ? ORDER BY id ASC",
                    (issue_id,),
                ).fetchall()
            finally:
                conn.close()

        self.send_json(HTTPStatus.OK, serialize_issue(updated, updates))

    def serve_static(self, req_path: str) -> None:
        """Serve frontend static files or uploaded issue photos safely."""
        if req_path == "/" or req_path == "":
            target_file = STATIC_DIR / "index.html"
        elif req_path.startswith("/uploads/"):
            rel = req_path.removeprefix("/uploads/")
            target_file = (UPLOAD_DIR / rel).resolve()
            if not str(target_file).startswith(str(UPLOAD_DIR.resolve())):
                self.send_error(HTTPStatus.FORBIDDEN)
                return
        else:
            rel = req_path.lstrip("/")
            target_file = (STATIC_DIR / rel).resolve()
            if not str(target_file).startswith(str(STATIC_DIR.resolve())):
                self.send_error(HTTPStatus.FORBIDDEN)
                return

        if not target_file.is_file():
            self.send_error(HTTPStatus.NOT_FOUND)
            return

        mime_type, _ = mimetypes.guess_type(str(target_file))
        content = target_file.read_bytes()
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", mime_type or "application/octet-stream")
        self.send_header("Content-Length", str(len(content)))
        self.end_headers()
        self.wfile.write(content)


def run_server(port: int = 8000) -> None:
    """Initialize the database and start the threaded HTTP server."""
    init_db()
    server = ThreadingHTTPServer(("127.0.0.1", port), Resolve24Handler)
    print(f"Resolve24 server running at http://127.0.0.1:{port}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down Resolve24 server.")
        server.server_close()


if __name__ == "__main__":
    env_port = int(os.environ.get("PORT", "8000"))
    run_server(env_port)
