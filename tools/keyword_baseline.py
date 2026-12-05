"""關鍵字規則基準（V1 的參考值）。事前準備，已列入 DISCLOSURE.md。

用法：python tools/keyword_baseline.py
模擬「沒有 AI、只靠關鍵字」的分類方式，算出它在 eval/labels.csv 的準確率，
結果寫進 eval/keyword_baseline_result.md。明天 AI 分類要贏過這個數字。
"""
import csv
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LABELS = ROOT / "eval" / "labels.csv"
OUT = ROOT / "eval" / "keyword_baseline_result.md"

# 公平原則：關鍵字只取自「學校分類選單上的小類名稱」和「學校規定的緊急字詞」，
# 不參考 labels.csv 的內容，避免偷看答案把基準灌高。依序比對，先中先贏。
CATEGORY_KW = [
    ("僅限營繕組開單（中央系統）", ["電梯"]),
    ("消防設備", ["偵煙器", "警報", "滅火器", "逃生指示燈"]),
    ("空調冷氣", ["冷氣"]),
    ("冷凍（藏）櫃.冰箱", ["冰箱"]),
    ("資產設備（無菌消毒…）", ["飲水機", "洗衣機", "教室設備"]),
    ("電話.監視.警報.廣播", ["廣播", "監視器", "電話"]),
    ("衛浴.管路.刷卡.氣送", ["熱水", "水壓", "馬桶", "排水", "水龍頭", "漏水", "異味", "清潔", "刷卡機"]),
    ("電燈.插座.電扇", ["燈管", "插座", "電扇", "跳電"]),
    ("門窗.桌椅.地板.牆面", ["門鎖", "門把", "窗戶", "紗窗", "桌椅", "櫃子", "牆面", "天花板", "地板"]),
]
# 學校請修注意事項：漏水、跳電、燒焦要撥分機 3000；電梯受困為企畫書定義的 1 級。其餘一律當 3 級。
URGENT_KW = {1: ["漏水", "跳電", "燒焦", "受困"], 2: []}
UNIT_KW = [("教務處", ["教室設備"]), ("舍監", ["洗衣機"]), ("總務處事務組", ["飲水機"])]


def first_match(text, table, default):
    for value, kws in table:
        if any(k in text for k in kws):
            return value
    return default


def predict(text):
    cat = first_match(text, CATEGORY_KW, "待人工確認")
    urg = 3
    for level in (1, 2):
        if any(k in text for k in URGENT_KW[level]):
            urg = level
            break
    unit = first_match(text, UNIT_KW, "營繕組")
    return cat, urg, unit


def main():
    rows = list(csv.DictReader(open(LABELS, encoding="utf-8-sig")))
    hit = {"category": 0, "urgency": 0, "unit": 0, "all": 0}
    urgent_total = urgent_hit = 0
    lines = []
    for r in rows:
        cat, urg, unit = predict(r["description"])
        ok = (cat == r["gold_category"], urg == int(r["gold_urgency"]), unit == r["gold_unit"])
        hit["category"] += ok[0]
        hit["urgency"] += ok[1]
        hit["unit"] += ok[2]
        hit["all"] += all(ok)
        if int(r["gold_urgency"]) == 1:
            urgent_total += 1
            urgent_hit += urg == 1
        if not all(ok):
            lines.append(f"| {r['label_id']} | {r['description'][:24]} | {cat if not ok[0] else '✓'} | "
                         f"{urg if not ok[1] else '✓'} | {unit if not ok[2] else '✓'} |")
    n = len(rows)
    md = [
        "# 關鍵字基準結果（V1、V2 參考值）",
        "",
        "由 `tools/keyword_baseline.py` 產生（事前準備）。明天 AI 分類要贏過這些數字。",
        "",
        "| 指標 | 關鍵字基準 |",
        "|---|---|",
        f"| 大類準確率 | {hit['category']}/{n}（{hit['category']/n:.0%}） |",
        f"| 緊急等級準確率 | {hit['urgency']}/{n}（{hit['urgency']/n:.0%}） |",
        f"| 負責單位準確率 | {hit['unit']}/{n}（{hit['unit']/n:.0%}） |",
        f"| 三項全對 | {hit['all']}/{n}（{hit['all']/n:.0%}） |",
        f"| V2 一級急件抓取率 | {urgent_hit}/{urgent_total} |",
        "",
        "## 答錯的題目（✓ 表示該欄答對）",
        "",
        "| 題號 | 描述 | 大類 | 等級 | 單位 |",
        "|---|---|---|---|---|",
        *lines,
    ]
    OUT.write_text("\n".join(md) + "\n", encoding="utf-8")
    print("\n".join(md[4:11]))


if __name__ == "__main__":
    main()
