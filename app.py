import streamlit as st
from core.db import init_db

st.set_page_config(
    page_title="修好了沒｜校園設施 AI 檢傷分類台",
    layout="wide",
    initial_sidebar_state="auto",
)
from core.llm import is_available

st.markdown("""
<style>
:root { --ink: #20252b; --orange: #c75b25; --cream: #f7f2ea; --muted: #6b625b; }
[data-testid="stAppViewContainer"] { background: var(--cream); }
[data-testid="stHeader"] { background: transparent; }
.block-container { max-width: 1400px; padding: 2rem clamp(1rem, 3vw, 3rem) 3rem; }
.hero { background: var(--ink); color: #fff; border-radius: 24px; padding: 2.2rem 2.5rem; margin-bottom: 1.5rem; position: relative; overflow: hidden; }
.hero:after { content: ""; position: absolute; width: 240px; height: 240px; border: 24px solid var(--orange); border-radius: 50%; right: -90px; top: -100px; opacity: .8; }
.hero-kicker { color: #fbb974; font-weight: 700; letter-spacing: .1em; font-size: .85rem; }
.hero h1 { color: #fff; font-size: clamp(2rem, 4vw, 4rem); line-height: 1.06; margin: .4rem 0 .8rem; }
.hero p { color: #f4eee7; font-size: 1.1rem; max-width: 720px; margin: 0; }
.process-flow { display: grid; grid-template-columns: repeat(6, 1fr); gap: .5rem; margin: .5rem 0; }
.process-step { border: 1px solid #e2d5c8; border-top: 3px solid #d56c2e; border-radius: 10px; padding: .65rem; background: #fff; font-weight: 650; text-align: center; }
.reopen-note { color: #a51f2d; font-size: .9rem; font-weight: 650; margin: .65rem 0; }
[data-testid="stSidebar"] { background: #ece4d8; }
[data-testid="stMetric"] { background: #fff; border: 1px solid #e1d8cd; border-radius: 16px; padding: .8rem; }
@media (max-width: 850px) {
  .process-flow { grid-template-columns: repeat(3, 1fr); }
  .hero { padding: 1.5rem; }
  .hero:after { opacity: .35; }
}
</style>
""", unsafe_allow_html=True)
init_db()
st.caption("AI 即時分類" if is_available() else "展示模式（讀取快取）")
pg = st.navigation([
    st.Page("pages/home.py", title="首頁", icon="🏠"),
    st.Page("pages/report.py", title="我要報修", icon="📝"),
    st.Page("pages/staff.py", title="師傅工作台", icon="🧰"),
    st.Page("pages/confirm.py", title="確認修好了沒", icon="✅"),
    st.Page("pages/dashboard.py", title="管理儀表板", icon="📊"),
    st.Page("pages/maintenance.py", title="預防保養", icon="🔧"),
])
with st.sidebar:
    st.markdown("### Prompt 師傅")
    st.caption("校園設施 AI 檢傷分類台")
    st.divider()
    st.caption("展示資料")
    if st.button("重設展示資料", use_container_width=True):
        st.session_state["confirm_reset"] = True
    if st.session_state.get("confirm_reset"):
        st.warning("確定要重設展示資料嗎？")
        if st.button("取消", use_container_width=True):
            st.session_state.pop("confirm_reset", None)
            st.rerun()
        if st.button("確認重設", type="primary", use_container_width=True):
            init_db(reset=True)
            for key in ("confirm_reset", "last_report", "pending_report", "selected_ticket_id",
                        "confirmed_ticket_id", "confirm_ticket_input", "confirm_recent_ticket",
                        "dashboard_weekly_summary"):
                st.session_state.pop(key, None)
            st.session_state["reset_complete"] = True
            st.rerun()
    if st.session_state.pop("reset_complete", False):
        st.success("展示資料已重設")
pg.run()
