from __future__ import annotations

import pandas as pd
import streamlit as st

from core.db import init_db, list_events, list_tickets
from core.rules import alert_history, explain_alert, maintenance_alerts

st.title("預防保養建議")
st.caption("依報修紀錄找出保養對象，並提供判斷依據。")

def _target(alert: dict) -> str:
    if alert["rule_id"] == "R4":
        return alert["category"]
    location = f"{alert['building']} {alert['floor']} 樓"
    if alert["rule_id"] == "R2":
        return f"{location}｜{alert['category']}"
    if alert["rule_id"] == "R5":
        return f"{location} {alert['room']}"
    return f"{location} {alert['room']}｜{alert['subcategory']}"


def main() -> None:
    tickets = list_tickets()
    alerts = maintenance_alerts(tickets).to_dict("records")
    if not alerts:
        st.info("目前沒有命中保養規則的案件。")
        return

    summary = pd.DataFrame({
        "優先順序": alert["priority"],
        "規則": f"{alert['rule_id']} {alert['rule_name']}",
        "設備或區域": _target(alert),
        "證據": alert["evidence"],
        "建議動作": alert["suggested_action"],
    } for alert in alerts)
    selection = st.dataframe(
        summary, use_container_width=True, hide_index=True,
        on_select="rerun", selection_mode="single-row", key="maintenance_alerts",
    )
    rows = selection.selection.rows
    alert = alerts[rows[0]] if rows and rows[0] < len(alerts) else alerts[0]
    history = alert_history(alert, tickets)

    left, right = st.columns([1, 1.6])
    with left:
        st.subheader("建議處理")
        st.write(_target(alert))
        st.info(alert["suggested_action"])
        st.caption(alert["evidence"])
        if st.button("查看保養理由", key=f"explain-{alert['rule_id']}-{_target(alert)}"):
            with st.spinner("讀取保養理由…"):
                st.write(explain_alert(alert, history))
    with right:
        st.subheader("設備病歷")
        fields = {
            "ticket_id": "單號", "created_at": "報修時間", "building": "大樓",
            "floor": "樓層", "room": "位置", "subcategory": "中類", "status": "狀態",
            "fault_cause": "故障原因", "reopen_count": "重開次數",
        }
        st.dataframe(history[list(fields)].rename(columns=fields), use_container_width=True, hide_index=True)
        events = list_events()
        events = events.loc[events["ticket_id"].isin(history["ticket_id"])]
        if not events.empty:
            st.caption("事件時間軸")
            fields = {"at": "時間", "ticket_id": "單號", "event": "事件", "detail": "說明"}
            st.dataframe(events[list(fields)].rename(columns=fields), use_container_width=True, hide_index=True)


if __name__ == "__main__":
    init_db()
main()
