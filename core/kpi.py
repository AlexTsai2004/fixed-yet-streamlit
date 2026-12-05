"""Repair performance indicators and case history for the dashboard."""
from __future__ import annotations

from datetime import datetime

import pandas as pd

from .constants import TODAY_FOR_DEMO, URGENCY_TARGET_HOURS, campus_now, load_buildings


def _collapse_repeats(reports: pd.DataFrame) -> pd.DataFrame:
    """Keep the first report of each 24-hour incident for each device."""
    ordered = reports.sort_values("created_at", kind="stable")
    kept = []
    last_incident: dict[str, pd.Timestamp] = {}
    for index, row in enumerate(ordered.itertuples(index=False)):
        previous = last_incident.get(row.device_key)
        if previous is None or row.created_at - previous > pd.Timedelta(hours=24):
            last_incident[row.device_key] = row.created_at
            kept.append(index)
    return ordered.iloc[kept]


def _mean_or_zero(values: pd.Series) -> float:
    valid = values.dropna()
    return round(float(valid.mean()), 2) if not valid.empty else 0.0


def compute_kpis(df: pd.DataFrame, today: datetime | None = None) -> dict:
    if df is None or df.empty:
        return {
            "total": 0,
            "open_count": 0,
            "avg_days_to_complete": 0.0,
            "avg_hours_complete_to_confirm": 0.0,
            "first_fix_rate": 0.0,
            "overdue_count": 0,
            "on_time_rate_by_urgency": {level: None for level in URGENCY_TARGET_HOURS},
            "duplicate_rate": 0.0,
            "repeat_failure_rate": 0.0,
            "count_by_unit": {},
        }
    now = pd.Timestamp(today) if today is not None else max(
        pd.Timestamp(campus_now()), pd.Timestamp(TODAY_FOR_DEMO)
    )
    created = pd.to_datetime(df["created_at"], errors="coerce")
    completed = pd.to_datetime(df["completed_at"], errors="coerce")
    confirmed = pd.to_datetime(df["confirmed_at"], errors="coerce")
    urgency = pd.to_numeric(df["urgency"], errors="coerce")
    closed = df["status"].eq("已結案")
    hours_to_complete = (completed - created).dt.total_seconds() / 3600
    hours_to_confirm = (confirmed - completed).dt.total_seconds() / 3600
    age_hours = (now - created).dt.total_seconds() / 3600
    targets = urgency.map(URGENCY_TARGET_HOURS).fillna(URGENCY_TARGET_HOURS[3])
    overdue = completed.isna() & ~closed & age_hours.gt(targets)

    on_time = {}
    for level, target in URGENCY_TARGET_HOURS.items():
        durations = hours_to_complete[urgency.eq(level)].dropna()
        on_time[level] = round(float(durations.le(target).mean()), 3) if not durations.empty else None

    reports = pd.DataFrame({"device_key": df["device_key"], "created_at": created})
    reports = reports.dropna(subset=["device_key", "created_at"])
    reports = reports.loc[reports["device_key"].ne("")]
    incidents = _collapse_repeats(reports)
    recent = incidents.loc[incidents["created_at"].between(now - pd.Timedelta(days=60), now)]
    counts = recent.groupby("device_key").size()

    return {
        "total": len(df),
        "open_count": int((~closed).sum()),
        "avg_days_to_complete": _mean_or_zero(hours_to_complete / 24),
        "avg_hours_complete_to_confirm": _mean_or_zero(hours_to_confirm[closed]),
        "first_fix_rate": round(float(df.loc[closed, "reopen_count"].eq(0).mean()), 3) if closed.any() else 0.0,
        "overdue_count": int(overdue.sum()),
        "on_time_rate_by_urgency": on_time,
        "duplicate_rate": round((len(reports) - len(incidents)) / len(df), 3),
        "repeat_failure_rate": round(float(counts.ge(2).mean()), 3) if not counts.empty else 0.0,
        "count_by_unit": df["unit"].value_counts().to_dict(),
    }


def heatmap_matrix(df: pd.DataFrame, category: str | None = None) -> pd.DataFrame:
    if df.empty:
        return pd.DataFrame()
    filtered = df.loc[df["category"].eq(category)] if category is not None else df
    if filtered.empty:
        return pd.DataFrame()
    buildings = load_buildings()
    floor_order = list(dict.fromkeys(floor for floors in buildings["floors"] for floor in floors))
    matrix = pd.crosstab(filtered["building"], filtered["floor"].astype(str))
    rows = [building for building in buildings["building"] if building in matrix.index]
    columns = [floor for floor in floor_order if floor in matrix.columns]
    return matrix.reindex(index=rows, columns=columns, fill_value=0)


def device_history(df: pd.DataFrame, device_key: str) -> pd.DataFrame:
    if df.empty:
        return df.copy()
    return df.loc[df["device_key"].eq(device_key)].sort_values("created_at", kind="stable").copy()


if __name__ == "__main__":
    from pathlib import Path

    source = Path(__file__).resolve().parents[1] / "data" / "tickets_mock.csv"
    tickets = pd.read_csv(source, dtype={"floor": str}, encoding="utf-8-sig")
    print(compute_kpis(tickets))
    print(heatmap_matrix(tickets).head())
