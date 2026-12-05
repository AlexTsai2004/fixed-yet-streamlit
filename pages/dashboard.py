"""Campus repair metrics and building-by-floor case drilldown."""
from __future__ import annotations

from datetime import timedelta
from html import escape

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st
from streamlit.errors import StreamlitPageNotFoundError

from core.constants import CATEGORIES, NEEDS_REVIEW, TODAY_FOR_DEMO, URGENCY_LABEL, campus_now
from core.db import init_db, list_tickets
from core.kpi import compute_kpis, heatmap_matrix
from core.rules import maintenance_alerts
from core.summary import weekly_stats, weekly_summary


_BUILDING_KEY = "dashboard_building"
_FLOOR_KEY = "dashboard_floor"
_HEATMAP_KEY = "dashboard_heatmap"
_CASE_COLUMNS = {
    "ticket_id": "單號",
    "created_at": "報修時間",
    "subcategory": "中類",
    "status": "狀態",
    "fault_cause": "故障原因",
    "reopen_count": "重開次數",
}


def _format_hours(value: float, has_data: bool) -> str:
    return f"{value:.1f}" if has_data else "—"


def _show_metrics(tickets: pd.DataFrame, now: pd.Timestamp) -> dict:
    kpis = compute_kpis(tickets, today=now.to_pydatetime())
    has_closed = tickets["status"].eq("已結案").any()
    has_completed = tickets["completed_at"].notna().any()
    has_confirmed = tickets["confirmed_at"].notna().any()
    values = (
        ("首次修復率", f"{kpis['first_fix_rate']:.1%}" if has_closed else "—", "現行系統無法計算"),
        ("完工到確認（小時）", _format_hours(kpis["avg_hours_complete_to_confirm"], has_confirmed), None),
        ("逾期件數", kpis["overdue_count"], None),
        ("未結案件", kpis["open_count"], None),
        ("平均處理天數", f"{kpis['avg_days_to_complete']:.2f}" if has_completed else "—", None),
        ("重複報修率", f"{kpis['duplicate_rate']:.1%}" if not tickets.empty else "—", None),
    )
    for start in (0, 3):
        for column, (label, value, note) in zip(st.columns(3), values[start:start + 3]):
            column.metric(label, value, help=note)
    return kpis


def _heatmap_figure(matrix: pd.DataFrame) -> go.Figure:
    figure = px.imshow(
        matrix,
        labels={"x": "樓層", "y": "大樓", "color": "件數"},
        aspect="auto",
        zmin=0,
        range_color=(0, max(1, int(matrix.to_numpy().max()))),
        color_continuous_scale=[(0, "#fff7ed"), (0.45, "#f79748"), (1, "#a51f2b")],
    )
    nonzero = matrix.stack()
    nonzero = nonzero[nonzero.gt(0)]
    points = [(str(building), str(floor), int(count)) for (building, floor), count in nonzero.items()]

    # Streamlit 1.39 forwards Plotly selections, so use selectable scatter points
    # for the number at the center of each colored heatmap cell.
    figure.update_traces(hoverinfo="skip", hovertemplate=None, xgap=1, ygap=1)
    figure.add_trace(go.Scatter(
        x=[floor for _, floor, _ in points],
        y=[building for building, _, _ in points],
        customdata=[count for _, _, count in points],
        mode="markers+text",
        marker={"color": "rgba(0,0,0,0.01)", "size": 22, "symbol": "square"},
        text=[str(count) for _, _, count in points],
        textfont={"color": ["#fff" if count >= matrix.to_numpy().max() * 0.7 else "#20252b" for _, _, count in points]},
        hovertemplate="%{y}｜%{x}<br>%{customdata} 件<extra></extra>",
        showlegend=False,
        selected={"textfont": {"color": "#20252b"}},
    ))
    figure.update_layout(
        margin={"l": 0, "r": 0, "t": 30, "b": 0},
        height=max(330, 150 + 24 * len(matrix.index)),
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        clickmode="event+select",
        hovermode="closest",
        hoverdistance=22,
    )
    figure.update_xaxes(side="top", type="category", categoryorder="array", categoryarray=matrix.columns.tolist())
    return figure


def _capture_cell(chart_key: str) -> None:
    points = st.session_state[chart_key]["selection"]["points"]
    if points:
        point = points[-1]
        st.session_state[_BUILDING_KEY] = str(point["y"])
        st.session_state[_FLOOR_KEY] = str(point["x"])


def _show_heatmap(tickets: pd.DataFrame, filter_key: str) -> None:
    st.subheader("大樓 × 樓層熱力圖")
    matrix = heatmap_matrix(tickets)
    if matrix.empty:
        st.info("目前篩選條件沒有報修資料。")
        return

    chart_key = f"{_HEATMAP_KEY}_{filter_key}"
    st.plotly_chart(
        _heatmap_figure(matrix),
        use_container_width=True,
        key=chart_key,
        on_select=lambda: _capture_cell(chart_key),
        selection_mode="points",
    )
    st.caption("點選格子上的件數，或使用下拉選單查看案件。")

    top_building, top_floor = matrix.stack().idxmax()
    if st.session_state.get("dashboard_drilldown_filter") != filter_key:
        st.session_state["dashboard_drilldown_filter"] = filter_key
        st.session_state[_BUILDING_KEY] = str(top_building)
        st.session_state[_FLOOR_KEY] = str(top_floor)

    buildings = matrix.index.tolist()
    if st.session_state.get(_BUILDING_KEY) not in buildings:
        st.session_state[_BUILDING_KEY] = str(top_building)
    building_col, floor_col = st.columns(2)
    with building_col:
        building = st.selectbox("查看大樓", buildings, key=_BUILDING_KEY)

    available = matrix.loc[building]
    floors = available[available.gt(0)].index.tolist()
    if st.session_state.get(_FLOOR_KEY) not in floors:
        st.session_state[_FLOOR_KEY] = str(available.idxmax())
    with floor_col:
        floor = st.selectbox("查看樓層", floors, key=_FLOOR_KEY)

    detail = tickets.loc[tickets["building"].eq(building) & tickets["floor"].astype(str).eq(floor)]
    st.markdown(
        f'<div class="hotspot-note"><strong>{escape(building)}｜{escape(floor)} 樓</strong>　{len(detail)} 件報修</div>',
        unsafe_allow_html=True,
    )
    st.dataframe(
        detail[list(_CASE_COLUMNS)].rename(columns=_CASE_COLUMNS),
        use_container_width=True,
        hide_index=True,
        column_config={"報修時間": st.column_config.DatetimeColumn(format="YYYY-MM-DD HH:mm")},
    )


def _show_unit_and_sla(kpis: dict) -> None:
    units, sla = st.columns(2)
    with units:
        st.subheader("各單位案件量")
        counts = pd.DataFrame(kpis["count_by_unit"].items(), columns=["負責單位", "件數"])
        if counts.empty:
            st.caption("目前沒有可統計案件。")
        else:
            st.bar_chart(counts, x="負責單位", y="件數", color="#b94c13", use_container_width=True)
    with sla:
        st.subheader("依等級時效達成率")
        rates = kpis["on_time_rate_by_urgency"]
        table = pd.DataFrame({
            "等級": [URGENCY_LABEL[level] for level in rates],
            "目標內完工率": ["無資料" if rate is None else f"{rate:.1%}" for rate in rates.values()],
        })
        st.dataframe(table, use_container_width=True, hide_index=True)


def _show_maintenance_preview(tickets: pd.DataFrame, now: pd.Timestamp) -> None:
    st.subheader("預防保養建議")
    alerts = maintenance_alerts(tickets, today=now.to_pydatetime())
    if alerts.empty:
        st.caption("目前沒有命中保養規則的案件。")
    else:
        for alert in alerts.head(3).itertuples():
            with st.container(border=True):
                st.markdown(f"**{alert.rule_name}｜{alert.building} {alert.floor} 樓**")
                st.write(alert.suggested_action)
                st.caption(alert.evidence)
    try:
        st.page_link("pages/maintenance.py", label="查看保養清單與設備病歷", icon="🔧")
    except StreamlitPageNotFoundError:
        st.caption("請從側邊欄開啟預防保養頁。")


def main() -> None:
    st.markdown(
        """
        <style>
        .hotspot-note { border-left: 4px solid #a51f2b; background: #fff4f1;
            color: #20252b; padding: .75rem 1rem; border-radius: .4rem; }
        </style>
        """,
        unsafe_allow_html=True,
    )
    st.title("管理儀表板")

    tickets = list_tickets()
    now = max(pd.Timestamp(campus_now()).floor("min"), pd.Timestamp(TODAY_FOR_DEMO))
    period_col, category_col = st.columns(2)
    period = period_col.selectbox("期間", (30, 60, 90), index=2, format_func=lambda value: f"近 {value} 天")
    categories = ["全部", *CATEGORIES]
    if tickets["category"].eq(NEEDS_REVIEW).any():
        categories.append(NEEDS_REVIEW)
    category = category_col.selectbox("大類", categories)
    recent = tickets.loc[tickets["created_at"].between(now - timedelta(days=period), now)]
    selected = recent if category == "全部" else recent.loc[recent["category"].eq(category)]

    kpis = _show_metrics(selected, now)
    _show_heatmap(selected, f"{period}_{categories.index(category)}")
    _show_maintenance_preview(tickets if category == "全部" else tickets.loc[tickets["category"].eq(category)], now)
    _show_unit_and_sla(kpis)

    if st.button("產生本週摘要", type="primary"):
        stats = weekly_stats(tickets, today=now.to_pydatetime())
        st.session_state["dashboard_weekly_summary"] = weekly_summary(stats)
    if summary := st.session_state.get("dashboard_weekly_summary"):
        st.markdown(summary)


if __name__ == "__main__":
    init_db()
main()
