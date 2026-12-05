import streamlit as st

st.markdown("""
<div class="hero">
  <div class="hero-kicker">CGU × CODEX｜PROMPT 師傅</div>
  <h1>修好了沒？</h1>
  <p>校園設施 AI 檢傷分類台，把一句話報修接到分級、派工、完工確認與設備病歷。</p>
</div>
""", unsafe_allow_html=True)

cards = [
    ("📝", "我要報修", "一句話描述問題，系統依規則分級與分派。", "pages/report.py"),
    ("🧰", "師傅工作台", "查看優先案件，完工時留下故障原因。", "pages/staff.py"),
    ("✅", "確認修好了沒", "報修人即時確認，沒修好就自動重開。", "pages/confirm.py"),
    ("📊", "管理儀表板", "用 KPI、熱點和保養建議掌握校園設備。", "pages/dashboard.py"),
]
cols = st.columns(4, gap="medium")
for col, (icon, title, description, path) in zip(cols, cards):
    with col:
        with st.container(border=True):
            st.page_link(path, label=title, icon=icon, use_container_width=True)
            st.caption(description)

st.subheader("報修流程")
st.markdown("""
<div class="process-flow">
  <div class="process-step">一句話報修</div>
  <div class="process-step">AI 檢傷分級</div>
  <div class="process-step">自動分派單位</div>
  <div class="process-step">完工選故障原因</div>
  <div class="process-step">報修人確認</div>
  <div class="process-step">累積設備病歷</div>
</div>
<p class="reopen-note">↶ 沒修好，案件自動回到師傅工作台。</p>
""", unsafe_allow_html=True)
