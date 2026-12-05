"""SQLite persistence for the repair ticket workflow."""
from __future__ import annotations

import sqlite3
import tempfile
from contextlib import closing
from numbers import Integral
from pathlib import Path

import pandas as pd

from .constants import (
    CATEGORIES,
    FAULT_CAUSES,
    NEEDS_REVIEW,
    SUBCATEGORIES,
    UNITS,
    campus_now,
    load_buildings,
)

ROOT = Path(__file__).resolve().parents[1]
DB_PATH = ROOT / "data" / "app.db"
TIME_FMT = "%Y-%m-%d %H:%M"
TICKET_COLUMNS = [
    "ticket_id", "created_at", "building", "floor", "room", "asset_id",
    "device_key", "description", "category", "subcategory", "urgency", "unit",
    "status", "completed_at", "fault_cause", "confirmed_at", "reopen_count",
    "needs_review", "ai_reason", "hotspot_id", "duplicate_of",
]


def _now() -> str:
    return campus_now().strftime(TIME_FMT)


def _conn() -> sqlite3.Connection:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(DB_PATH)
    connection.row_factory = sqlite3.Row
    return connection


def make_device_key(building: str, floor: str, room: str, subcategory: str, asset_id: str = "") -> str:
    return str(asset_id or "").strip() or f"{building}-{floor}-{room}-{subcategory}"


def _schema(connection: sqlite3.Connection) -> None:
    connection.execute(
        """CREATE TABLE IF NOT EXISTS tickets (
          ticket_id TEXT PRIMARY KEY, created_at TEXT NOT NULL, building TEXT NOT NULL,
          floor TEXT NOT NULL, room TEXT NOT NULL, asset_id TEXT DEFAULT '',
          device_key TEXT NOT NULL, description TEXT NOT NULL, category TEXT DEFAULT '',
          subcategory TEXT DEFAULT '', urgency INTEGER DEFAULT 3, unit TEXT DEFAULT '',
          status TEXT NOT NULL, completed_at TEXT DEFAULT '', fault_cause TEXT DEFAULT '',
          confirmed_at TEXT DEFAULT '', reopen_count INTEGER DEFAULT 0,
          needs_review INTEGER DEFAULT 0, ai_reason TEXT DEFAULT '', hotspot_id TEXT DEFAULT '',
          duplicate_of TEXT DEFAULT '')"""
    )
    connection.execute(
        """CREATE TABLE IF NOT EXISTS ticket_events (
          id INTEGER PRIMARY KEY AUTOINCREMENT, ticket_id TEXT NOT NULL,
          at TEXT NOT NULL, event TEXT NOT NULL, detail TEXT DEFAULT '')"""
    )
    connection.execute(
        "CREATE INDEX IF NOT EXISTS ticket_events_lookup ON ticket_events(ticket_id, event, at)"
    )


def _seed_known_events(connection: sqlite3.Connection) -> None:
    """Backfill events whose timestamps are already recorded on the ticket."""
    for event, timestamp, detail in (
        ("建立", "created_at", "'依案件紀錄補登'"),
        ("完工", "completed_at", "COALESCE(t.fault_cause, '')"),
        ("確認修好", "confirmed_at", "'依案件紀錄補登'"),
    ):
        connection.execute(
            f"""INSERT INTO ticket_events(ticket_id, at, event, detail)
                SELECT t.ticket_id, t.{timestamp}, ?, {detail}
                FROM tickets t
                WHERE t.{timestamp} <> '' AND NOT EXISTS (
                    SELECT 1 FROM ticket_events e
                    WHERE e.ticket_id = t.ticket_id AND e.event = ? AND e.at = t.{timestamp}
                )""",
            (event, event),
        )


def _validate_location(building: str, floor: str) -> None:
    buildings = load_buildings()
    match = buildings.loc[buildings["building"] == building]
    if match.empty:
        raise ValueError(f"無效的大樓：{building}")
    valid_floors = {str(value) for value in match.iloc[0]["floors"]}
    if str(floor) not in valid_floors:
        raise ValueError(f"{building} 沒有樓層：{floor}")


def _normalise_classification(fields: dict) -> tuple[str, str, int, str, bool]:
    category = fields.get("category")
    subcategory = fields.get("subcategory")
    unit = fields.get("unit")
    needs_review = bool(fields.get("needs_review", False))

    if not isinstance(category, str) or category not in CATEGORIES:
        category = NEEDS_REVIEW
        needs_review = True
    if not isinstance(subcategory, str) or subcategory not in SUBCATEGORIES.get(category, []):
        subcategory = NEEDS_REVIEW
        needs_review = True
    if not isinstance(unit, str) or unit not in UNITS:
        unit = NEEDS_REVIEW
        needs_review = True

    raw_urgency = fields.get("urgency", 3)
    if isinstance(raw_urgency, str) and raw_urgency.strip() in ("1", "2", "3", "4"):
        raw_urgency = int(raw_urgency)
    if isinstance(raw_urgency, Integral) and not isinstance(raw_urgency, bool) and 1 <= raw_urgency <= 4:
        urgency = int(raw_urgency)
    else:
        urgency = 3
        needs_review = True
    return category, subcategory, urgency, unit, needs_review


def init_db(reset: bool = False) -> None:
    with closing(_conn()) as connection, connection:
        connection.execute("BEGIN IMMEDIATE")
        _schema(connection)
        if reset:
            connection.execute("DELETE FROM ticket_events")
            connection.execute("DELETE FROM tickets")
        if connection.execute("SELECT COUNT(*) FROM tickets").fetchone()[0] == 0:
            csv_path = ROOT / "data" / "tickets_mock.csv"
            if csv_path.exists():
                frame = pd.read_csv(csv_path, dtype=str, keep_default_na=False, encoding="utf-8-sig")
                rows = []
                for row in frame.to_dict("records"):
                    values = {column: row.get(column, "") for column in TICKET_COLUMNS}
                    values["needs_review"] = 0
                    values["ai_reason"] = ""
                    values["reopen_count"] = int(values.get("reopen_count") or 0)
                    values["urgency"] = int(values.get("urgency") or 3)
                    rows.append([values[column] for column in TICKET_COLUMNS])
                columns = ",".join(TICKET_COLUMNS)
                placeholders = ",".join("?" for _ in TICKET_COLUMNS)
                connection.executemany(
                    f"INSERT OR IGNORE INTO tickets ({columns}) VALUES ({placeholders})", rows,
                )
        _seed_known_events(connection)


def _next_id(connection: sqlite3.Connection) -> str:
    rows = connection.execute(
        "SELECT ticket_id FROM tickets WHERE ticket_id LIKE 'R2026-%'"
    ).fetchall()
    numbers = [
        int(row["ticket_id"].split("-")[-1])
        for row in rows
        if row["ticket_id"].split("-")[-1].isdigit()
    ]
    return f"R2026-{max(numbers, default=0) + 1:04d}"


def insert_ticket(fields: dict) -> str:
    for key in ("building", "floor", "room", "description"):
        if fields.get(key) is None or not str(fields[key]).strip():
            raise ValueError(f"缺少必要欄位：{key}")
    building = str(fields["building"]).strip()
    floor = str(fields["floor"]).strip()
    room = str(fields["room"]).strip()
    asset_id = str(fields.get("asset_id") or "").strip()
    _validate_location(building, floor)
    category, subcategory, urgency, unit, needs_review = _normalise_classification(fields)
    device_key = fields.get("device_key") or make_device_key(building, floor, room, subcategory, asset_id)
    with closing(_conn()) as connection, connection:
        connection.execute("BEGIN IMMEDIATE")
        _schema(connection)
        ticket_id = fields.get("ticket_id") or _next_id(connection)
        created = fields.get("created_at") or _now()
        values = {
            "ticket_id": ticket_id,
            "created_at": created,
            "building": building,
            "floor": floor,
            "room": room,
            "asset_id": asset_id,
            "device_key": device_key,
            "description": str(fields["description"]),
            "category": category,
            "subcategory": subcategory,
            "urgency": urgency,
            "unit": unit,
            "status": "待處理",
            "completed_at": "",
            "fault_cause": "",
            "confirmed_at": "",
            "reopen_count": 0,
            "needs_review": int(needs_review),
            "ai_reason": fields.get("ai_reason", fields.get("reason", "")),
            "hotspot_id": "",
            "duplicate_of": "",
        }
        columns = ",".join(TICKET_COLUMNS)
        placeholders = ",".join("?" for _ in TICKET_COLUMNS)
        connection.execute(
            f"INSERT INTO tickets ({columns}) VALUES ({placeholders})",
            [values[column] for column in TICKET_COLUMNS],
        )
        connection.execute(
            "INSERT INTO ticket_events(ticket_id, at, event, detail) VALUES(?,?,?,?)",
            (ticket_id, created, "建立", ""),
        )
        return ticket_id


def get_ticket(ticket_id: str) -> dict | None:
    with closing(_conn()) as connection:
        row = connection.execute("SELECT * FROM tickets WHERE ticket_id=?", (ticket_id,)).fetchone()
    if row is None:
        return None
    ticket = dict(row)
    ticket["needs_review"] = bool(ticket["needs_review"])
    return ticket


def list_tickets(status: str | list[str] | None = None) -> pd.DataFrame:
    with closing(_conn()) as connection:
        query = "SELECT * FROM tickets"
        args: list[str] = []
        if isinstance(status, str):
            query += " WHERE status=?"
            args.append(status)
        elif isinstance(status, list) and status:
            query += " WHERE status IN (" + ",".join("?" for _ in status) + ")"
            args.extend(status)
        query += " ORDER BY created_at DESC, ticket_id DESC"
        frame = pd.read_sql_query(query, connection, params=args)
    for column in ("created_at", "completed_at", "confirmed_at"):
        if column in frame:
            frame[column] = pd.to_datetime(frame[column], errors="coerce")
    if "needs_review" in frame:
        frame["needs_review"] = frame["needs_review"].astype(bool)
    return frame


def _update(ticket_id: str, from_states: tuple[str, ...], updates: dict, event: str, detail: str = "") -> None:
    with closing(_conn()) as connection, connection:
        connection.execute("BEGIN IMMEDIATE")
        row = connection.execute(
            "SELECT status, reopen_count FROM tickets WHERE ticket_id=?", (ticket_id,)
        ).fetchone()
        if not row:
            raise ValueError("找不到報修單")
        if row["status"] not in from_states:
            raise ValueError(f"目前狀態不能{event}")
        event_at = _now()
        if event == "完工":
            updates["completed_at"] = event_at
        elif event == "確認修好":
            updates["confirmed_at"] = event_at
        elif event == "重開":
            updates["reopen_count"] = int(row["reopen_count"] or 0) + 1
        assignments = ",".join(f"{key}=?" for key in updates)
        connection.execute(
            f"UPDATE tickets SET {assignments} WHERE ticket_id=?",
            [*updates.values(), ticket_id],
        )
        connection.execute(
            "INSERT INTO ticket_events(ticket_id, at, event, detail) VALUES(?,?,?,?)",
            (ticket_id, event_at, event, detail),
        )


def start_ticket(ticket_id: str) -> None:
    _update(ticket_id, ("待處理", "重開"), {"status": "處理中"}, "開始處理")


def complete_ticket(ticket_id: str, fault_cause: str) -> None:
    if fault_cause not in FAULT_CAUSES:
        raise ValueError("無效的故障原因")
    _update(
        ticket_id, ("待處理", "處理中", "重開"),
        {"status": "待確認", "fault_cause": fault_cause},
        "完工", fault_cause,
    )


def confirm_ticket(ticket_id: str, fixed: bool) -> None:
    if fixed:
        _update(ticket_id, ("待確認",), {"status": "已結案"}, "確認修好")
    else:
        _update(
            ticket_id, ("待確認",),
            {"status": "重開", "completed_at": "", "fault_cause": "", "confirmed_at": ""},
            "重開",
        )


def list_events(ticket_id: str | None = None, device_key: str | None = None) -> pd.DataFrame:
    with closing(_conn()) as connection:
        query = "SELECT e.* FROM ticket_events e"
        filters: list[str] = []
        args: list[str] = []
        if device_key is not None:
            query += " JOIN tickets t ON t.ticket_id=e.ticket_id"
            filters.append("t.device_key=?")
            args.append(device_key)
        if ticket_id is not None:
            filters.append("e.ticket_id=?")
            args.append(ticket_id)
        if filters:
            query += " WHERE " + " AND ".join(filters)
        query += " ORDER BY e.at ASC, CASE WHEN e.event='建立' THEN 0 ELSE 1 END, e.id ASC"
        frame = pd.read_sql_query(query, connection, params=args)
    if "at" in frame:
        frame["at"] = pd.to_datetime(frame["at"], errors="coerce")
    return frame


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as temporary_dir:
        original_db_path = DB_PATH
        DB_PATH = Path(temporary_dir) / "self_test.db"
        try:
            init_db(reset=True)
            ticket_id = insert_ticket({
                "building": "管理大樓",
                "floor": "1",
                "room": "測試",
                "description": "測試",
                "category": "電燈.插座.電扇",
                "subcategory": "插座",
                "unit": "營繕組",
            })
            start_ticket(ticket_id)
            complete_ticket(ticket_id, FAULT_CAUSES[0])
            confirm_ticket(ticket_id, False)
            complete_ticket(ticket_id, FAULT_CAUSES[1])
            confirm_ticket(ticket_id, True)
            assert get_ticket(ticket_id)["status"] == "已結案"
            print(list_events(ticket_id).to_string(index=False))
        finally:
            DB_PATH = original_db_path
