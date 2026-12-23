"""固定品項與可調經濟參數，以及純計算規則。"""

from dataclasses import dataclass
from datetime import date, timedelta
from hashlib import sha256
import json
from pathlib import Path
import re


@dataclass(frozen=True)
class Item:
    name: str
    kind: str
    slot: str = ""
    activity: tuple[str, str] | None = None


ITEMS = {
    "water": Item("水", "drink"),
    "oolong": Item("烏龍茶", "drink"),
    "lemontea": Item("檸檬茶", "drink"),
    "soda": Item("汽水", "drink"),
    "milk": Item("牛奶", "drink"),
    "melonbar": Item("冰棒", "snack"),
    "gummy": Item("軟糖", "snack"),
    "fishcookie": Item("魚形餅乾", "snack"),
    "bread": Item("麵包", "snack"),
    "choco": Item("巧克力", "snack"),
    "flower_seeds": Item("花種子", "small"),
    "seed_cosmos": Item("波斯菊種子", "small"),
    "seed_sunflower": Item("向日葵種子", "small"),
    "seed_hydrangea": Item("繡球花種子", "small"),
    "comic": Item("漫畫一本", "small"),
    "aquarium_plants": Item("魚缸水草", "small"),
    "star_stickers": Item("星星貼紙", "small"),
    "fireworks": Item("煙火", "festival"),
    "cake": Item("慶祝蛋糕", "festival"),  # 節日才買，不進平常的採買候選
    "desk_lamp": Item("落地燈", "furniture", "desk", ("lamp_read", "在落地燈旁看書")),
    "rug": Item("海浪地毯", "furniture", "floor"),
    "painting": Item("鯨魚畫架", "furniture", "wall"),
    "reading_chair": Item("藍色沙發", "furniture", "window", ("chair_read", "窩在沙發看書")),
    "display_shelf": Item("相簿櫃", "furniture", "corner", ("arrange_shelf", "翻相簿")),
    "plant_stand": Item("觀葉盆栽", "furniture", "bedside", ("tend_plants", "照顧盆栽")),
    "star_lamp": Item("壁燈", "furniture", "ceiling", ("stargaze_lamp", "點壁燈發呆")),
    "water_dispenser": Item("飲水機", "furniture", "kitchen"),
}
FLOWERS = {
    "seed_cosmos": ("波斯菊", 3, 5),
    "seed_sunflower": ("向日葵", 4, 7),
    "seed_hydrangea": ("繡球花", 5, 9),
}
SLOTS = ("desk", "window", "wall", "floor", "corner", "bedside", "ceiling", "door", "kitchen")
JOBS = {
    "job_shop": ("shop", "counter", "顧小賣部"),
    "job_arcade": ("arcade", "counter", "顧電玩城櫃台"),  # 0.8.0：鄰居 Gemini 娘也在這打工
    "job_onsen": ("onsen", "counter", "顧湯屋櫃台"),  # 0.8.0：鄰居 Claude 娘也在這打工
    "job_fishing": ("park", "pier", "釣魚賣魚"),
    "job_stall": ("xjhome", "xj_beach", "在海邊擺攤"),  # 不佔打工名額，賣貝殼小物和水桶裡的魚
}
STALL = "job_stall"
STALL_STEPS = (4, 10)  # 擺成幾次後小攤子升級：小木桌 → 加海灘傘 → 有棚子的小木車
PAID_MINUTES = 120  # 一班最多算兩小時薪水（來源插件排很長的班也一樣）
# 節日才有的活動：(地點, 物件, use) → 說法；生活插件的節日表用說法點名
GATHERINGS = {"party", "countdown", "blow_candles"}  # 鄰居會來的；要開著小鎮
FESTIVAL_BUYS = {"buy_cake": "cake", "buy_fireworks": "fireworks"}
FESTIVAL_CHOICES = {("xjhome", "", "decorate"): "布置家裡", ("shop", "", "buy_cake"): "買蛋糕",
                    ("shop", "", "buy_fireworks"): "買煙火", ("xjhome", "", "open_gifts"): "拆禮物",
                    ("xjhome", "xj_beach", "new_year_sea"): "看新年第一天的海", ("xjhome", "", "tidy_up"): "收拾家裡",
                    ("xjhome", "", "party"): "跟鄰居一起慶祝", ("xjhome", "", "countdown"): "跟鄰居一起倒數看煙火",
                    ("xjhome", "", "blow_candles"): "跟鄰居一起吹蠟燭"}
REMOVED_WAGES = {"job_aquarium"}  # 0.8.0 拿掉的打工：舊設定還存著它的薪水時略過，不讓整份經濟設定載入失敗


def load_economy(raw=None):
    schema = Path(__file__).with_name("_conf_schema.json")
    defaults = json.loads(json.loads(schema.read_text(encoding="utf-8"))["economy"]["default"])
    if raw is None:
        return defaults
    custom = json.loads(raw)
    if not isinstance(custom, dict) or custom.keys() - defaults.keys():
        raise ValueError("無效的經濟設定")
    for name, value in custom.items():
        original = defaults[name]
        if isinstance(original, dict):
            if name == "wages" and isinstance(value, dict):
                value = {key: wage for key, wage in value.items() if key not in REMOVED_WAGES}
            if not isinstance(value, dict) or value.keys() - original.keys():
                raise ValueError("無效的經濟項目")
            if any(type(n) is not int or n < 0 for n in value.values()):
                raise ValueError("經濟設定須為非負整數")
            original.update(value)
        elif type(value) is int and value >= 0:
            defaults[name] = value
        else:
            raise ValueError("經濟設定須為非負整數")
    if (not 0 < defaults["half_percent"] <= defaults["full_percent"] <= 100
            or defaults["prices"]["water"] or defaults["fish_prices"]["舊鞋子"]):
        raise ValueError("無效的薪水門檻或免費品項價格")
    if defaults["free_sell_percent"] > 100 or defaults["bucket_days"] < 1:
        raise ValueError("無效的水桶保留天數或自由漁獲賣價比例")
    return defaults


def week_start(day):
    current = date.fromisoformat(day)
    return (current - timedelta(days=current.weekday())).isoformat()


def wanted(inventory, placements):
    """還想買的家具：沒買過、那一格也還空著。"""
    return [code for code, item in ITEMS.items()
            if item.slot and code not in inventory and item.slot not in placements]


def work_plan(economy, wants, short):
    """想買的東西越多越想打工：回 (一天幾班, 一週幾班, 想打工的程度 0～2)。
    short＝把想買的全買下來還差多少錢；錢已經夠了就不用拼。"""
    base = economy["daily_shifts"], economy["weekly_shifts"]
    busy = max(base[0], economy["busy_daily_shifts"]), max(base[1], economy["busy_weekly_shifts"])
    if short <= 0 or not wants or 0 in base:  # 上限填 0＝不打工，不放寬
        return *base, 0
    if wants < economy["busy_wants"]:
        return base[0], (base[1] + busy[1] + 1) // 2, 1
    return *busy, 2


def shift_pay(economy, key, use, planned, worked, fish=()):
    """薪水照排班時數算（wages 是一小時多少錢，不到一小時照一小時、最多算兩小時），再加減 wage_jitter。"""
    if use not in economy["wages"]:  # 已拿掉的打工（舊帳本未結算的班）：不給薪水、不占打工額度
        return 0, "removed"
    if 100 * worked < economy["half_percent"] * planned:
        return 0, "interrupted"
    jitter = economy["wage_jitter"]
    swing = int.from_bytes(sha256(key.encode()).digest(), "big") % (2 * jitter + 1) - jitter
    wage = economy["wages"][use] * min(max(planned, 60), PAID_MINUTES) // 60 + swing
    if use == "job_fishing":
        wage += sum(economy["fish_prices"].get(kind, 0) for kind in fish)
        wage = min(wage, economy["fishing_cap"])
    wage = max(wage, 0)
    if 100 * worked < economy["full_percent"] * planned:
        return wage // 2, "half"
    return wage, "full"


def candidates(economy, balance, owned, occupied, goal, *, phase2_day=None):
    prices = economy["prices"]
    available = sorted((code for code, item in ITEMS.items()
                        if item.kind in {"furniture", "small"} and code != goal
                        and (code != "flower_seeds" if phase2_day else code not in FLOWERS)
                        and (item.kind == "small" or code not in owned)
                        and item.slot not in occupied and prices[code] <= balance),
                       key=lambda code: (ITEMS[code].kind != "furniture", prices[code], code))
    if phase2_day:
        supplies = [*FLOWERS, "aquarium_plants"]
        offset = date.fromisoformat(phase2_day).toordinal() % len(supplies)
        rotated = supplies[offset:] + supplies[:offset]
        supply = next((code for code in rotated if code in available and not owned.get(code)), None)
        if supply:
            available.remove(supply)
            available.insert(1, supply)
    # 沒有飲水機又買得起時，優先擺在候選第一個（口渴由生活插件的自動喝水接手）
    if "water_dispenser" in available and "water_dispenser" not in owned:
        available.remove("water_dispenser")
        available.insert(0, "water_dispenser")
    return ([goal] if goal else []) + available[:2 if goal else 3]


def pick_error(economy, code, offered, balance, owned, occupied):
    if code not in offered or code not in ITEMS or ITEMS[code].kind not in {"small", "furniture"}:
        return "not_candidate"
    item = ITEMS[code]
    if item.slot and (code in owned or item.slot in occupied):
        return "slot_full"
    return "unaffordable" if balance < economy["prices"][code] else ""


def decision_object(raw):
    if not isinstance(raw, str) or len(raw) > 100_000:
        raise ValueError("無效的排行程回應")
    # 模型有時會將整個陣列包在 Markdown 程式碼框內。
    fence = re.fullmatch(r"```(?:json)?\s*(.*?)\s*```", raw.strip(), flags=re.S | re.I)
    rows = json.loads(fence[1] if fence else raw)
    if not isinstance(rows, list):
        raise ValueError("排行程回應必須是陣列")
    if rows and isinstance(rows[-1], dict) and "use" not in rows[-1]:
        return rows[-1]
    return {}


def parse_pick(raw):
    pick = decision_object(raw)
    if not {"buy", "goal", "why"} & pick.keys():
        return "", ""
    if pick.keys() - {"buy", "goal", "why"} or any(type(value) is not str for value in pick.values()):
        raise ValueError("無效的購買決定")
    return pick.get("buy", ""), pick.get("goal", "")
