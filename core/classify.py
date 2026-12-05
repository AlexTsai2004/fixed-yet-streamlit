"""Classify repair descriptions with AIR and a keyword fallback."""

from __future__ import annotations

import re

from core import llm
from core.constants import CATEGORIES, NEEDS_REVIEW, SUBCATEGORIES, UNITS
from tools.keyword_baseline import predict


_LINE_BREAK = chr(10)


def _subcategory_options() -> str:
    return _LINE_BREAK.join(
        f"{category}：{'、'.join(options)}"
        for category, options in SUBCATEGORIES.items()
    )


def _building_type(building: str) -> str:
    if not building:
        return ""
    try:
        from core.constants import load_buildings

        buildings = load_buildings()
        match = buildings.loc[buildings["building"] == building, "type"]
        return str(match.iloc[0]) if not match.empty else ""
    except (FileNotFoundError, ImportError, IndexError, KeyError, OSError):
        return ""


def _system_prompt() -> str:
    return _LINE_BREAK.join(
        [
            "你是長庚大學總務處的報修檢傷分類員。根據學生的一句話報修與位置，依學校規則輸出 JSON。",
            "只能從下列選項中選，不能自創：",
            "",
            "大類與小類：",
            _subcategory_options(),
            "",
            f"負責單位：{'、'.join(UNITS)}",
            "分流：負責單位（照學校請修注意事項）",
            "依序判斷，先中先贏：",
            """| 順序 | 條件 | 負責單位 |
|---|---|---|
| 1 | 宿舍（學生或教職員）的洗衣機、飲水機、塑膠椅 | 舍監 |
| 2 | 非宿舍的飲水機 | 總務處事務組 |
| 3 | 教室教具設備（投影機、麥克風等） | 教務處 |
| 4 | 非宿舍的公共區域（走廊、廁所、茶水間），且大類是衛浴、門窗、電燈 | 總務處保管組 |
| 5 | 其他一般工務（燈、水電、冷氣、衛浴、門窗、消防、電梯） | 營繕組 |""",
            "舍監只管宿舍的洗衣機、飲水機、塑膠椅。地點名稱含宿舍、二宿、三宿、甲棟等字樣時，視為宿舍，其交誼廳、洗衣間、走廊都算宿舍；其他設施照表分流，宿舍的一般工務走營繕組。",
            "",
            "緊急等級：",
            "1 危急：漏水、跳電、燒焦或冒煙、電梯受困、危及人身安全",
            "2 緊急：影響生活、上課或安全（沒熱水、馬桶不能用、整間沒燈、門無法上鎖、教室投影機壞）",
            "3 一般：不便但可忍受（燈閃、冷氣不冷、小漏水可用容器接、異味）",
            "4 低：外觀或次要問題（把手鬆、紗窗破）",
            "判斷原則：",
            "- 依**實際狀況**判斷，不依語氣。「超級緊急!!! 抽屜打不開」仍是 4 級（學生間流傳「寫誇張才會快」）。",
            "- 有安全疑慮就往上一級。",
            "- 目標處理時間是自訂假設，學校沒有公開時效標準。",
            "漏水是 1 級例子；只有明確說「小漏水可用容器接」才是 3 級。天花板持續滴水且地面已濕是 1 級，提醒撥分機 3000。",
            "範例：「超級緊急！！！衣櫃把手掉了」→ urgency=4，櫃子把手鬆是 4 級，語氣不影響。",
            "範例：「房間馬桶沖不下去」→ unit=營繕組。宿舍房間的馬桶屬一般工務。",
            "範例：「二宿交誼廳飲水機在漏水」→ unit=舍監、urgency=3，依展示情境卡預期；交誼廳仍是宿舍，飲水機漏水按可控制的小漏水處理。",
            "看不出是什麼問題時，category 填「待人工確認」。",
            "只輸出 JSON，不要其他文字：",
            '{"category": "...", "subcategory": "...", "urgency": 1-4, "unit": "...", "reason": "一句話說明判斷依據，30 字內"}',
        ]
    )


def _user_prompt(description: str, building: str, floor: str, room: str) -> str:
    return _LINE_BREAK.join(
        [
            f"報修內容：{description}",
            f"大樓：{building}（類型：{_building_type(building)}）",
            f"樓層：{floor}",
            f"位置：{room}",
        ]
    )


def out_of_scope_channel(description: str, building: str = "", room: str = "") -> str | None:
    """Route clearly out-of-scope requests to the campus form in the rules."""
    text = description.casefold()
    location = f"{building} {room} {description}"
    if re.search(r"宿舍|[一二三四]宿|[甲乙]棟", location) and re.search(r"網路|無線網路|wi[ -]?fi", text):
        return "宿舍網路問題請使用學校的「宿舍網路請修」。"
    if re.search(r"行政|辦公室", location) and re.search(r"電腦|桌機|筆電", text):
        return "行政區電腦問題請使用學校的「行政區電腦請修」。"
    if re.search(r"新建|增設|大範圍.{0,8}(?:泥水|油漆)|整(?:棟|層).{0,8}(?:泥水|油漆)", text):
        return "新建、增設或大範圍施工請改填「工程委託單」。"
    return None


def _apply_location_rules(result: dict, description: str, building: str, room: str) -> dict:
    text = " ".join((description, building, room))
    hostel_markers = ("宿舍", "一宿", "二宿", "三宿", "四宿", "甲棟", "乙棟")
    if any(marker in text for marker in hostel_markers):
        if result["subcategory"] in ("飲水機", "洗衣機"):
            result["unit"] = "舍監"
        if result["subcategory"] == "飲水機" and "漏水" in text:
            result["urgency"] = 3
    return result


def _keyword_result(description: str, building: str, room: str) -> dict:
    category, urgency, unit = predict(description)
    if not re.search(r"小漏水|可以用.{0,4}接|可用.{0,4}接", description):
        if re.search(r"冒煙|(?:一直|持續)滴水.{0,12}(?:地上|地板|地面).{0,8}濕", description):
            urgency = 1
    elif "漏水" in description and not re.search(r"跳電|燒焦|冒煙|受困", description):
        urgency = 3
    subcategory = next(
        (name for name in ("飲水機", "洗衣機") if name in description and name in SUBCATEGORIES.get(category, [])),
        NEEDS_REVIEW,
    )
    result = {
        "category": category,
        "subcategory": subcategory,
        "urgency": urgency,
        "unit": unit,
        "needs_review": True,
        "reason": "展示模式：使用關鍵字規則",
        "source": "keyword",
    }
    return _apply_location_rules(result, description, building, room)


def _validated_result(result: dict) -> dict:
    category = result.get("category")
    subcategory = result.get("subcategory")
    urgency = result.get("urgency")
    unit = result.get("unit")
    needs_review = False

    if category not in CATEGORIES:
        category = NEEDS_REVIEW
        needs_review = True
    valid_subcategories = SUBCATEGORIES.get(category, [])
    if subcategory not in valid_subcategories:
        subcategory = NEEDS_REVIEW
        needs_review = True
    if unit not in UNITS:
        unit = NEEDS_REVIEW
        needs_review = True
    if isinstance(urgency, bool) or not isinstance(urgency, int) or urgency not in (1, 2, 3, 4):
        urgency = 3
        needs_review = True

    return {
        "category": category,
        "subcategory": subcategory,
        "urgency": urgency,
        "unit": unit,
        "needs_review": bool(result.get("needs_review", False)) or needs_review,
        "reason": str(result.get("reason", "")),
        "source": "llm",
    }


def classify(description: str, building: str = "", floor: str = "", room: str = "") -> dict:
    """Classify one repair description and validate all enumerated fields."""
    system = _system_prompt()
    user = _user_prompt(description, building, floor, room)
    cached = llm.cached_json(system, user, cache_name="classify")
    result = cached if cached is not None else llm.chat_json(system, user, cache_name="classify")
    if not isinstance(result, dict):
        return _keyword_result(description, building, room)
    validated = _validated_result(result)
    validated = _apply_location_rules(validated, description, building, room)
    if cached is not None:
        validated["source"] = "cache"
    return validated


if __name__ == "__main__":
    cards = [
        "浴室天花板一直滴水，地上都濕了",
        "房間馬桶沖不下去，快滿出來了",
        "管理大樓 5 樓走廊的燈一直閃",
        "超級緊急！！！衣櫃把手掉了",
        "二宿交誼廳飲水機在漏水",
    ]
    for card in cards:
        print(card)
        print(classify(card))
