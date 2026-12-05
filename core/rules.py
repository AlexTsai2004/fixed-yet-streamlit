"""Rule-based preventive maintenance alerts."""

from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path

import pandas as pd

from .constants import CATEGORIES, TODAY_FOR_DEMO, campus_now


OUTPUT_COLUMNS = [
    "device_key",
    "building",
    "floor",
    "room",
    "category",
    "subcategory",
    "rule_id",
    "rule_name",
    "evidence",
    "suggested_action",
    "priority",
]


def _default_today() -> datetime:
    now = campus_now()
    demo_today = pd.to_datetime(TODAY_FOR_DEMO).to_pydatetime()
    return max(now, demo_today)


def _prepare(df: pd.DataFrame) -> pd.DataFrame:
    if df.empty:
        return pd.DataFrame(columns=list(df.columns) + ["_created"])

    work = df.copy()
    work["_created"] = pd.to_datetime(work["created_at"], errors="coerce")
    work = work.dropna(subset=["_created"])
    work = work.sort_values(["device_key", "_created"], kind="stable")
    kept = []
    last_kept: dict[str, pd.Timestamp] = {}
    for index, row in work.iterrows():
        device_key = str(row.get("device_key", ""))
        created = row["_created"]
        previous = last_kept.get(device_key)
        if previous is not None and created - previous <= timedelta(hours=24):
            continue
        kept.append(index)
        last_kept[device_key] = created
    return work.loc[kept].sort_values("_created", kind="stable").reset_index(drop=True)


def _alert_row(row: pd.Series, rule_id: str, rule_name: str, evidence: str, action: str, priority: int, count: int) -> dict:
    return {
        "device_key": row.get("device_key", ""),
        "building": row.get("building", ""),
        "floor": row.get("floor", ""),
        "room": row.get("room", ""),
        "category": row.get("category", ""),
        "subcategory": row.get("subcategory", ""),
        "rule_id": rule_id,
        "rule_name": rule_name,
        "evidence": evidence,
        "suggested_action": action,
        "priority": priority,
        "_count": count,
    }


def _r1_repeat_failure(df: pd.DataFrame, today: datetime) -> list[dict]:
    start = pd.Timestamp(today - timedelta(days=60))
    recent = df[df["_created"].between(start, pd.Timestamp(today))]
    alerts = []
    for device_key, group in recent.groupby("device_key", dropna=False):
        count = len(group)
        if count < 3:
            continue
        row = group.iloc[0]
        alerts.append(_alert_row(row, "R1", "重複故障", f"60 天內故障 {count} 次", "安排全面檢修或評估汰換", 1, count))
    return alerts


def _r2_area_spread(df: pd.DataFrame, today: datetime) -> list[dict]:
    start = pd.Timestamp(today - timedelta(days=14))
    recent = df[df["_created"].between(start, pd.Timestamp(today))]
    alerts = []
    for keys, group in recent.groupby(["building", "floor", "category"], dropna=False):
        device_count = group["device_key"].nunique()
        count = len(group)
        if device_count < 3:
            continue
        row = group.iloc[0]
        building, floor, category = keys
        alerts.append(_alert_row(row, "R2", "同區擴散", f"14 天內 {building}{floor} 樓{category} {device_count} 個設備、{count} 次", "檢查共用管線或電路", 1, count))
    return alerts


def _r3_repair_recurrence(df: pd.DataFrame, today: datetime) -> list[dict]:
    start = pd.Timestamp(today - timedelta(days=60))
    recent = df[df["_created"].between(start, pd.Timestamp(today))]
    alerts = []
    for device_key, group in recent.groupby("device_key", dropna=False):
        reopened = pd.to_numeric(group.get("reopen_count", 0), errors="coerce").fillna(0).max() > 0
        causes = group.get("fault_cause", pd.Series(dtype=str)).replace("", pd.NA).dropna()
        repeated_cause = causes.value_counts().max() >= 2 if not causes.empty else False
        if not (reopened or repeated_cause):
            continue
        row = group.iloc[0]
        count = len(group)
        reason = "曾重開" if reopened else "同故障原因再次出現"
        alerts.append(_alert_row(row, "R3", "修了又壞", f"60 天內故障 {count} 次，{reason}", "檢討修繕方式或廠商", 2, count))
    return alerts


def _r4_seasonal_cycle(df: pd.DataFrame, today: datetime) -> list[dict]:
    end = pd.Timestamp(today)
    recent_start = end - timedelta(days=30)
    previous_start = end - timedelta(days=60)
    recent = df[df["_created"].between(recent_start, end)]
    previous = df[df["_created"].between(previous_start, recent_start, inclusive="left")]
    alerts = []
    for category in CATEGORIES:
        recent_count = int((recent["category"] == category).sum())
        previous_count = int((previous["category"] == category).sum())
        if recent_count < 10 or recent_count * 2 < previous_count * 3:
            continue
        group = recent[recent["category"] == category]
        row = group.iloc[0]
        alerts.append(_alert_row(row, "R4", "季節週期", f"近 30 天 {recent_count} 件，前 30 天 {previous_count} 件", "高峰前先全面保養該類設備", 3, recent_count))
    return alerts


def _r5_high_risk_location(df: pd.DataFrame, today: datetime) -> list[dict]:
    start = pd.Timestamp(today - timedelta(days=60))
    risk_categories = {"電燈.插座.電扇", "衛浴.管路.刷卡.氣送"}
    recent = df[df["_created"].between(start, pd.Timestamp(today))]
    recent = recent[recent["category"].isin(risk_categories)]
    alerts = []
    for keys, group in recent.groupby(["building", "floor", "room"], dropna=False):
        count = len(group)
        if count < 2:
            continue
        row = group.iloc[0]
        alerts.append(_alert_row(row, "R5", "高風險類別", f"同一位置 60 天內水電類故障 {count} 次", "優先保養，避免變成 1 級危急", 2, count))
    return alerts


def maintenance_alerts(df: pd.DataFrame, today: datetime | None = None) -> pd.DataFrame:
    """Return preventive-maintenance alerts after 24-hour duplicate merging."""
    current = today or _default_today()
    current = pd.to_datetime(current).to_pydatetime()
    prepared = _prepare(df)
    if prepared.empty:
        return pd.DataFrame(columns=OUTPUT_COLUMNS)

    alerts = []
    for rule in (_r1_repeat_failure, _r2_area_spread, _r3_repair_recurrence, _r4_seasonal_cycle, _r5_high_risk_location):
        alerts.extend(rule(prepared, current))
    if not alerts:
        return pd.DataFrame(columns=OUTPUT_COLUMNS)

    result = pd.DataFrame(alerts)
    result = result.sort_values(["priority", "_count", "rule_id"], ascending=[True, False, True], kind="stable")
    return result[OUTPUT_COLUMNS].reset_index(drop=True)


def alert_history(alert: dict, tickets: pd.DataFrame) -> pd.DataFrame:
    """Select equipment, floor, category, or location history for an alert."""
    rule_id = alert.get("rule_id")
    if rule_id == "R2":
        fields = ("building", "floor", "category")
    elif rule_id == "R4":
        fields = ("category",)
    elif rule_id == "R5":
        fields = ("building", "floor", "room")
        tickets = tickets[tickets["category"].isin((CATEGORIES[0], CATEGORIES[4]))]
    else:
        fields = ("device_key",)
    for field in fields:
        tickets = tickets[tickets[field] == alert.get(field)]
    return tickets.sort_values("created_at", ascending=False)


def _history_summary(alert: dict, history: pd.DataFrame) -> pd.DataFrame:
    data = alert_history(alert, history).head(8)
    columns = ["created_at", "subcategory", "fault_cause", "reopen_count"]
    return data.reindex(columns=columns).fillna("")


def explain_alert(alert: dict, history: pd.DataFrame) -> str:
    """Explain one maintenance alert using only a short relevant history."""
    from .llm import chat_text

    system = chr(10).join([
        "你是學校總務處的設備維護顧問。根據提供的規則命中資訊與統計數字，寫 2–3 句給管理者看的保養建議理由。",
        "規則：只能引用下面提供的數字與事實，不能自己編數字或推測沒提供的原因；用「建議」語氣，不要寫「AI 預測」；繁體中文，80 字內。",
    ])
    rows = []
    for _, row in _history_summary(alert, history).iterrows():
        rows.append(
            f"- {row['created_at']}｜{row['subcategory']}｜故障原因：{row['fault_cause'] or '未完工'}｜重開 {row['reopen_count']} 次"
        )
    user = chr(10).join([
        f"命中規則：{alert.get('rule_id', '')} {alert.get('rule_name', '')}",
        f"證據：{alert.get('evidence', '')}",
        "最近紀錄（最多 8 筆）：",
        *rows,
        f"建議動作：{alert.get('suggested_action', '')}",
    ])
    explanation = chat_text(system, user, cache_name="reasons")
    return explanation or f"（展示模式）{alert.get('evidence', '')}；{alert.get('suggested_action', '')}"


def warm_cache(df: pd.DataFrame, today: datetime | None = None) -> None:
    """Generate explanations for every current alert so display can use cache."""
    alerts = maintenance_alerts(df, today)
    for _, alert in alerts.iterrows():
        explain_alert(alert.to_dict(), df)


if __name__ == "__main__":
    try:
        from .db import list_tickets

        tickets = list_tickets()
    except Exception:
        tickets = pd.read_csv(Path(__file__).resolve().parents[1] / "data" / "tickets_mock.csv", dtype=str, keep_default_na=False, encoding="utf-8-sig")
    alerts = maintenance_alerts(tickets)
    for _, alert in alerts.head(3).iterrows():
        print(alert.to_dict())
        print(explain_alert(alert.to_dict(), tickets))
