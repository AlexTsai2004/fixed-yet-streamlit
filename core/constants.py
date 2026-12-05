from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo
import pandas as pd

CATEGORIES = ["電燈.插座.電扇", "電話.監視.警報.廣播", "空調冷氣", "消防設備", "衛浴.管路.刷卡.氣送", "門窗.桌椅.地板.牆面", "資產設備（無菌消毒…）", "冷凍（藏）櫃.冰箱", "僅限營繕組開單（中央系統）"]
NEEDS_REVIEW = "待人工確認"
UNITS = ["營繕組", "總務處保管組", "總務處事務組", "教務處", "舍監"]
STATUSES = ["待處理", "處理中", "待確認", "已結案", "重開"]
FAULT_CAUSES = ["燈管／燈具老化", "開關或插座損壞", "熱水器或加壓設備異常", "管線阻塞", "水箱配件損壞", "冷氣濾網或排水問題", "機電零件故障", "人為損壞", "外在因素（天候、停電）", "現場查無異常", "其他"]
URGENCY_LABEL = {1: "1 危急", 2: "2 緊急", 3: "3 一般", 4: "4 低"}
URGENCY_TARGET_HOURS = {1: 4, 2: 24, 3: 72, 4: 168}
EMERGENCY_PHONE = "分機 3000"
TODAY_FOR_DEMO = "2026-12-04 20:00"
TAIPEI = ZoneInfo("Asia/Taipei")
SUBCATEGORIES = {
    "電燈.插座.電扇": ["燈管不亮/閃爍", "插座", "跳電", "電扇", "其他", "UPS設備(資產編號)"],
    "電話.監視.警報.廣播": ["廣播系統", "電話系統", "監視系統", "電鈴", "緊急求救鈴", "蜂鳴器"],
    "空調冷氣": ["冷氣不冷", "冷氣漏水", "異音"],
    "消防設備": ["滅火器", "消防水箱", "火警系統", "消防汞", "灑水設備", "逃生避難設備", "區域自動滅火設備", "消防救援裝備", "泡沫裝備"],
    "衛浴.管路.刷卡.氣送": ["熱水/水壓", "馬桶", "排水阻塞", "水龍頭/漏水", "異味/清潔", "刷卡機"],
    "門窗.桌椅.地板.牆面": ["門鎖/門把", "窗戶/紗窗", "桌椅/櫃子", "牆面/天花板", "地板"],
    "資產設備（無菌消毒…）": ["飲水機", "洗衣機", "教室設備"],
    "冷凍（藏）櫃.冰箱": ["冰箱"],
    "僅限營繕組開單（中央系統）": ["電梯"],
}

def campus_now() -> datetime:
    """Return Taiwan local time in the timezone-free SQLite format."""
    return datetime.now(TAIPEI).replace(tzinfo=None)


def load_buildings() -> pd.DataFrame:
    path = Path(__file__).resolve().parents[1] / "data" / "buildings.csv"
    df = pd.read_csv(path, dtype=str).fillna("")
    df["floors"] = df["floors"].map(lambda x: [v for v in str(x).split("|") if v])
    return df
