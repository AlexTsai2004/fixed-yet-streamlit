from __future__ import annotations
from datetime import timedelta

import streamlit as st

from core.classify import classify, out_of_scope_channel
from core.constants import EMERGENCY_PHONE, URGENCY_LABEL, URGENCY_TARGET_HOURS, campus_now, load_buildings
from core.db import init_db, insert_ticket, list_tickets, make_device_key


def _recent_open_ticket_ids(device_key: str) -> list[str]:
    now = campus_now().replace(second=0, microsecond=0)
    tickets = list_tickets()
    if tickets.empty:
        return []
    matches = tickets.loc[
        tickets["device_key"].eq(device_key)
        & tickets["status"].ne("已結案")
        & tickets["created_at"].between(now - timedelta(hours=24), now),
        "ticket_id",
    ]
    return matches.tolist()


def _save_report(report: dict) -> None:
    ticket_id = insert_ticket(report["fields"])
    st.session_state["last_report"] = {"ticket_id": ticket_id, "result": report["result"]}
    st.session_state.pop("pending_report", None)


def _show_result(ticket_id: str, result: dict) -> None:
    urgency = int(result.get("urgency", 3))
    st.subheader(f"報修單 {ticket_id} 已建立")
    if urgency == 1:
        st.error(f"🟥 {URGENCY_LABEL[1]}：請立即撥打{EMERGENCY_PHONE}")
    elif urgency == 2:
        st.warning(f"🟧 {URGENCY_LABEL[2]}")
    elif urgency == 3:
        st.info(f"🟨 {URGENCY_LABEL[3]}")
    else:
        st.success(f"🟩 {URGENCY_LABEL[4]}")
    st.write(f"**大類／小類：** {result.get('category', '待人工確認')}／{result.get('subcategory', '待人工確認')}")
    target = "立即" if urgency == 1 else f"{URGENCY_TARGET_HOURS[urgency]} 小時內"
    st.write(f"**負責單位：** {result['unit']}　**目標處理：** {target}")
    st.write(f"**AI 判斷理由：** {result.get('reason', '無')}")
    if result.get("needs_review"):
        st.warning("已交由人工確認分類")
    if st.button("查看進度", key=f"view-progress-{ticket_id}"):
        st.session_state["selected_ticket_id"] = ticket_id
        st.switch_page("pages/confirm.py")


def main() -> None:
    st.title("我要報修")
    buildings = load_buildings().set_index("building")
    location, level = st.columns([2, 1])
    building = location.selectbox("大樓", buildings.index.tolist())
    floor = level.selectbox("樓層", buildings.at[building, "floors"])
    room = st.text_input("房號或位置", placeholder="例：512、3樓男廁、電梯A").strip()
    description = st.text_area("發生什麼事？", placeholder="一句話描述問題即可").strip()
    form = {"building": building, "floor": floor, "room": room, "description": description}
    pending = st.session_state.get("pending_report")
    if pending and pending["form"] != form:
        st.session_state.pop("pending_report")
        pending = None

    if st.button("送出報修", type="primary"):
        if not room or not description:
            st.error("請填寫房號或位置，以及報修描述。")
        else:
            route = out_of_scope_channel(description, building, room)
            if route:
                st.info(route)
                return
            with st.spinner("AI 分級中…"):
                result = classify(description, building, floor, room)
            device_key = make_device_key(building, floor, room, result["subcategory"])
            report = {
                "fields": {**form, **result, "device_key": device_key},
                "result": result,
            }
            duplicates = _recent_open_ticket_ids(device_key)
            if duplicates:
                pending = {"form": form, "report": report, "duplicates": duplicates}
                st.session_state["pending_report"] = pending
            else:
                _save_report(report)
                pending = None

    if pending:
        with st.expander("同位置最近的報修", expanded=True):
            ids = "、".join(pending["duplicates"])
            st.warning(f"這個設備 24 小時內已有未結案報修（{ids}）。")
            left, right = st.columns(2)
            if left.button("查看既有進度", key="view-duplicate"):
                st.session_state["selected_ticket_id"] = pending["duplicates"][0]
                st.session_state.pop("pending_report")
                st.switch_page("pages/confirm.py")
            if right.button("仍要送出", type="primary", key="submit-duplicate"):
                _save_report(pending["report"])
                st.rerun()
        return

    saved = st.session_state.get("last_report")
    if saved:
        with st.container(border=True):
            _show_result(saved["ticket_id"], saved["result"])


if __name__ == "__main__":
    init_db()
main()
