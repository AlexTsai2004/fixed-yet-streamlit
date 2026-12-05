from __future__ import annotations

import pandas as pd
import streamlit as st

from core.db import confirm_ticket, get_ticket, init_db, list_events, list_tickets


def _label(ticket: dict) -> str:
    return f"{ticket['ticket_id']}｜{ticket['building']} {ticket['floor']} 樓 {ticket['room']}"


def _timeline(ticket_id: str) -> None:
    events = list_events(ticket_id=ticket_id)
    if events.empty:
        st.info("目前沒有事件紀錄。")
        return
    st.markdown("**案件時間軸**")
    for event in events.itertuples(index=False):
        timestamp = event.at.strftime("%Y-%m-%d %H:%M") if pd.notna(event.at) else "時間未記錄"
        detail = f"　{event.detail}" if event.detail else ""
        st.write(f"{timestamp}　{event.event}{detail}")


def _confirm(ticket_id: str, fixed: bool) -> None:
    confirm_ticket(ticket_id, fixed)
    st.session_state["confirmed_ticket_id"] = ticket_id
    st.rerun()


def main() -> None:
    st.title("確認修好了沒")
    selected = st.session_state.pop("selected_ticket_id", None)
    confirmed = st.session_state.pop("confirmed_ticket_id", None)
    if selected is not None or confirmed is not None:
        st.session_state["confirm_ticket_input"] = selected or confirmed
        st.session_state["confirm_recent_ticket"] = None

    left, right = st.columns(2)
    input_id = left.text_input(
        "輸入報修單號",
        key="confirm_ticket_input",
        placeholder="例如 R2026-0001",
        on_change=lambda: st.session_state.update(confirm_recent_ticket=None),
    )
    pending = list_tickets("待確認").sort_values("completed_at", ascending=False).head(10)
    options = pending["ticket_id"].tolist()
    pending_id = right.selectbox(
        "或選擇最近 10 筆待確認案件",
        options,
        index=None,
        placeholder="請選擇案件",
        key="confirm_recent_ticket",
    )
    ticket_id = pending_id or input_id.strip().upper()
    ticket = get_ticket(ticket_id) if ticket_id else None
    if ticket is None:
        st.info("請輸入有效的報修單號，或從待確認案件中選擇。")
        return

    with st.container(border=True):
        st.subheader(_label(ticket))
        st.write(f"**問題描述：** {ticket['description']}")
        st.write(f"**目前狀態：** {ticket['status']}")

        if ticket["status"] == "待確認":
            st.write(f"**師傅完工時間：** {ticket.get('completed_at') or '未提供'}")
            st.write(f"**故障原因：** {ticket.get('fault_cause') or '未提供'}")
            st.subheader("修好了嗎？")
            yes, no = st.columns(2)
            if yes.button("✅ 修好了", key=f"fixed-{ticket_id}", type="primary", use_container_width=True):
                try:
                    _confirm(ticket_id, True)
                except ValueError as exc:
                    st.error(str(exc))
            if no.button("❌ 還沒修好", key=f"not-fixed-{ticket_id}", use_container_width=True):
                try:
                    _confirm(ticket_id, False)
                except ValueError as exc:
                    st.error(str(exc))
        elif ticket["status"] == "重開":
            st.warning(f"案件已重開（第 {ticket['reopen_count']} 次），請負責單位繼續處理。")
        elif ticket["status"] == "已結案":
            st.success("已結案，謝謝！")
        else:
            st.info("尚未完工，請稍後查看進度。")
    _timeline(ticket_id)


if __name__ == "__main__":
    init_db()
main()
