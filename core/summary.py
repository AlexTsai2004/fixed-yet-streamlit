from __future__ import annotations
from datetime import datetime,timedelta
import json
import pandas as pd
from .constants import URGENCY_TARGET_HOURS, campus_now

def weekly_stats(df: pd.DataFrame, today: datetime | None = None) -> dict:
    d=df.copy(); now=pd.Timestamp(today or campus_now()); start=now-timedelta(days=7)
    for c in ("created_at","completed_at","confirmed_at"): d[c]=pd.to_datetime(d.get(c,pd.Series(dtype=object)),errors="coerce")
    w=d[d["created_at"].between(start,now)]; overdue=d[d["completed_at"].isna()].apply(lambda r:(now-r["created_at"]).total_seconds()/3600>URGENCY_TARGET_HOURS.get(int(r.get("urgency",3)),72),axis=1).sum() if len(d) else 0
    confirmed=d["confirmed_at"].between(start,now)
    return {"period":f"{start:%Y-%m-%d} 至 {now:%Y-%m-%d}","new_tickets":int(len(w)),"closed_tickets":int(confirmed.sum()),"open_tickets":int((d["status"]!="已結案").sum()),"urgent_tickets":int((w["urgency"]==1).sum()),"overdue_tickets":int(overdue),"top_categories":w["category"].value_counts().head(3).to_dict()}

def weekly_summary(stats: dict) -> str:
    try:
        from .llm import chat_text
        result=chat_text("你是總務處的週報助理，只能引用提供的統計數字，輸出 3–5 點繁體中文重點。",json.dumps(stats,ensure_ascii=False),"summary")
        if result: return result
    except (ImportError,RuntimeError): pass
    return "\n".join([f"- 本週新增報修 {stats.get('new_tickets',0)} 件，結案 {stats.get('closed_tickets',0)} 件。",f"- 目前未結案件 {stats.get('open_tickets',0)} 件。",f"- 其中 1 級危急案件 {stats.get('urgent_tickets',0)} 件。",f"- 逾期案件 {stats.get('overdue_tickets',0)} 件。"])
