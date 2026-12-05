from __future__ import annotations

from datetime import datetime

import pandas as pd
import streamlit as st

from core.constants import FAULT_CAUSES, STATUSES, UNITS, URGENCY_LABEL, URGENCY_TARGET_HOURS, campus_now
from core.db import complete_ticket, init_db, list_events, list_tickets, start_ticket

URGENCY_ICONS = {1: "🟥", 2: "🟧", 3: "🟨", 4: "🟩"}


def _elapsed_hours(created_at: pd.Timestamp, now: datetime) -> float:
    if pd.isna(created_at):
        return 0.0
    return max(0.0, (now - created_at).total_seconds() / 3600)


def _render_ticket(ticket: dict) -> None:
    ticket_id = ticket["ticket_id"]
    urgency = ticket["urgency"]
    status = ticket["status"]
    elapsed = _elapsed_hours(ticket["created_at"], campus_now())
    overdue = pd.isna(ticket["completed_at"]) and elapsed > URGENCY_TARGET_HOURS.get(urgency, 72)
    elapsed_label = f":red[逾期 {elapsed:.1f} 小時]" if overdue else f"{elapsed:.1f} 小時"
    location = f"{ticket['building']} {ticket['floor']} 樓 {ticket['room']}"
    severity = f"{URGENCY_ICONS.get(urgency, '')} {URGENCY_LABEL.get(urgency, '待人工確認')}"
    with st.expander(f"{severity}｜{ticket_id}｜{location}｜{status}"):
        st.write(f"**問題描述：** {ticket['description']}")
        st.write(f"**負責單位：** {ticket['unit'] or '未指定'}　**經過時間：** {elapsed_label}")
        if status in {"待處理", "重開"} and st.button("開始處理", key=f"start-{ticket_id}"):
            try:
                start_ticket(ticket_id)
                st.rerun()
            except ValueError as exc:
                st.error(str(exc))

        events = list_events(ticket_id=ticket_id)
        if ticket["reopen_count"] and status in {"處理中", "重開"}:
            st.warning(f"第 {ticket['reopen_count']} 次重開")
            causes = events.loc[events["event"].eq("完工"), "detail"]
            if not causes.empty and causes.iloc[-1]:
                st.caption(f"上次故障原因：{causes.iloc[-1]}")
        if status in {"待處理", "處理中", "重開"}:
            cause = st.selectbox(
                "故障原因（完工時必填）", FAULT_CAUSES,
                index=None, placeholder="請選擇故障原因", key=f"fault-{ticket_id}",
            )
            if st.button("完工", key=f"complete-{ticket_id}", disabled=cause is None):
                try:
                    complete_ticket(ticket_id, cause)
                    st.rerun()
                except ValueError as exc:
                    st.error(str(exc))
        elif status == "待確認":
            st.info("已完工，等待報修人確認。")

        if not events.empty:
            with st.container(border=True):
                st.markdown("**事件紀錄**")
                for event in events.itertuples(index=False):
                    timestamp = event.at.strftime("%Y-%m-%d %H:%M") if pd.notna(event.at) else "時間未記錄"
                    detail = f"　{event.detail}" if event.detail else ""
                    st.write(f"{timestamp}　{event.event}{detail}")


def main() -> None:
    st.title("師傅工作台")
    left, right = st.columns([1, 2])
    selected_unit = left.selectbox("負責單位", ["全部", *UNITS])
    selected_statuses = right.multiselect("案件狀態", STATUSES, default=["待處理", "處理中", "重開"])
    tickets = list_tickets()
    tickets = tickets[tickets["status"].isin(selected_statuses)]
    if selected_unit != "全部":
        tickets = tickets[tickets["unit"].eq(selected_unit)]
    tickets = tickets.sort_values(["urgency", "created_at"])
    st.caption(f"目前顯示 {len(tickets)} 筆案件")
    if tickets.empty:
        st.info("目前沒有符合條件的案件。")
    for ticket in tickets.to_dict("records"):
        _render_ticket(ticket)


if __name__ == "__main__":
    init_db()
main()
