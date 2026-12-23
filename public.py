"""從帳本與活動代碼組成專用輸出，公開資料使用固定文字。"""

from math import isfinite

from . import bucket, garden
from .economy import FESTIVAL_CHOICES, FLOWERS, ITEMS, JOBS, SLOTS
from .ledger import day_key
from .zh import same


VERSION = "1.0.1"
# 單字（錢、買、擺、花、目標）太寬，「花時間」「買不到」都會中，改用兩字以上的詞
KEYWORDS = ("存款", "存錢", "零用", "花錢", "買東西", "薪水", "多少錢", "有錢", "沒錢", "賺錢", "想買", "要買", "買了", "買什麼", "買到",
            "家具", "房間", "小屋", "佈置", "布置", "擺設", "存到", "打工", "上班", "花圃", "種花", "種子", "魚缸",
            "養魚", "賣魚", "擺攤", "水桶", "帳本", "飲水機")
ACTIVITIES = {
    "idle": "在家發呆", "nap": "午睡", "meal": "吃飯", "fish": "釣魚", "feed_fish": "餵魚",
    "water_plant": "澆花", "shower": "洗澡", "soak": "泡湯", "read_comic": "看漫畫",
    "practice_song": "練唱", "diary": "寫日記", "walk": "散步", "swim": "游泳",
    "watch_fish": "看魚", "play_game": "玩遊戲", "garden_water": "到前院澆花", "visit": "去鄰居家串門子",
    "watch_sea": "去海邊看海", "play_sand": "在沙灘畫小鯨魚", "listen_waves": "在沙灘聽海浪",
    **{use: label for use, (_, _, label) in JOBS.items()},
    **{key[2]: label for key, label in FESTIVAL_CHOICES.items()},
    **dict(item.activity for item in ITEMS.values() if item.activity),
}


# 公開頁只用來決定角色站哪裡；其他 use 一律給空字串
PUBLIC_USES = {"lamp_read", "chair_read", "arrange_shelf", "tend_plants", "stargaze_lamp", "watch_fish", "feed_fish",
               "browse", "idle", "garden_water", "diary", "practice_song", "browse_book", "read_comic", "play_game",
               "meal", "drink", "snack", "nap",
               "decorate", "open_gifts", "tidy_up", "watch_sea", "new_year_sea", "party", "countdown", "blow_candles"}


ROOM_BASICS = "房間有床、書桌、魚缸和窗。"  # 帳本摘要裡房間固定家具那句；設定 room_basics 可改


def chat_matches(text, words=None):
    """words：設定 chat_keywords（空＝內建 KEYWORDS）；繁體、簡體都算。"""
    return isinstance(text, str) and any(same(word) in same(text) for word in (words or KEYWORDS))


def public_room(world, now, life, asleep):
    if type(now) not in (int, float) or not isfinite(now):
        raise ValueError("無效的房間時間")
    use = life.get("use", "")
    if use == "garden_water" and not world.phase2_enabled:
        use = ""
    where = "home"
    if not asleep and use in JOBS:
        where = "work"
    elif not asleep and (life.get("place") not in {None, "", "xjhome"} or (use == "fish" and life.get("object") == "xj_beach")):
        where = "out"
    doing = "睡覺" if asleep else ACTIVITIES.get(use, "在家休息" if where == "home" else "在外走走")
    code = life.get("object")
    if not asleep and code in ITEMS and ITEMS[code].kind == use and use in {"drink", "snack"}:
        doing = ("喝" if use == "drink" else "吃") + ITEMS[code].name
    extra = {}
    slots = []
    with world.ledger.connect() as conn:
        inv, placements = world.ledger.holdings(conn)
        goal = world.goal(conn, inv, placements)
        balance = world.ledger.balance(conn)
        if world.phase2_enabled:
            fish = [row[0] for row in conn.execute("SELECT item FROM dex WHERE kind='fish' ORDER BY item")]
            extra = garden.public_state(world.ledger, conn, now)
            extra.update(tank_mates=bucket.tank(conn), dex=dict(fish=fish, flowers=extra.pop("flowers")))
        for slot in SLOTS:
            code = placements.get(slot, "")
            item = ITEMS.get(code)
            if item and item.slot == slot:
                row = dict(slot=slot, item=code, name=item.name)
                if world.phase2_enabled:
                    row["pos"] = world.ledger.get(conn, f"position:{code}", 0)
                slots.append(row)
    weather = life.get("weather")
    if isinstance(weather, dict) and weather.get("word") in ("晴", "多雲", "霧", "雨", "雷雨", "雪"):
        extra["weather"] = weather["word"]
    target = world.prices[goal] if goal else 0
    progress = min(100, max(balance * 100 // target, 0)) if target else int(bool(goal)) * 100
    # 公開只給 25% 一級的粗進度，免得從百分比反推出存款
    progress = 100 if progress >= 100 else progress // 25 * 25
    shown = use if not asleep and where == "home" and use in PUBLIC_USES else ""
    return dict(t=now, version=VERSION, asleep=asleep, where=where, use=shown, doing=doing, slots=slots,
                goal=dict(name=ITEMS[goal].name if goal else "", progress=progress), **extra)


def wallet_status(world, now):
    day = day_key(now)
    with world.ledger.connect() as conn:
        inventory, furniture = world.ledger.holdings(conn)
        if world.phase2_enabled:
            inventory.pop("flower_seeds", None)
        else:
            inventory = {code: quantity for code, quantity in inventory.items() if code not in FLOWERS}
        goal = world.goal(conn, inventory, furniture)
        balance = world.ledger.balance(conn)
        income, spending, water = conn.execute("""
            SELECT COALESCE(SUM(MAX(amount,0)),0), COALESCE(SUM(-MIN(amount,0)),0),
                   COALESCE(SUM(kind='drink_water'),0) FROM ledger WHERE day=? AND kind!='open'
        """, (day,)).fetchone()
        shifts = [dict(row) for row in conn.execute("""
            SELECT use, start, end, worked, planned, wage, result FROM shifts WHERE day=? ORDER BY start, use
        """, (day,))]
    return dict(balance=balance, goal=goal, furniture=furniture, inventory=inventory,
                today=dict(income=income, spending=spending, shifts=shifts, water=water))


def ledger_summary(world, now, room_basics=None):
    wallet = wallet_status(world, now)
    balance, goal, today = (wallet[key] for key in ("balance", "goal", "today"))
    target = (f"目前在存{ITEMS[goal].name}，售價 {world.prices[goal]} 元，還差 {max(world.prices[goal] - balance, 0)} 元。"
              if goal else "目前沒有待存的家具目標。")
    furniture = "、".join(ITEMS[code].name for code in wallet["furniture"].values() if code in ITEMS)
    details = []
    for row in today["shifts"][:3]:
        wage = f"入帳 {row['wage']} 元" if row["wage"] is not None else "待結算"
        details.append(f"{JOBS.get(row['use'], ('', '', '打工'))[2]}（上班 {row['worked']}/{row['planned']} 分鐘，{wage}）")
    shifts = "、".join(details)
    water = f"另有 {today['water']} 次因餘額不足改喝水。" if today["water"] else ""
    decor = f"另外添置了{furniture}。" if furniture else "其餘格位暫時空著。"
    extra = ""
    if world.phase2_enabled:
        with world.ledger.connect() as conn:
            yard = garden.public_state(world.ledger, conn, now)
            mates = bucket.tank(conn)
            fish = world.ledger.get(conn, "pet_fish")
            fish = fish if isinstance(fish, dict) else {}
            waiting = bucket.counts(conn, day_key(now), world.economy)
        beds = "、".join(f"{bed['plot']} 號{bed['flower']}{'（枯了）' if bed['withered'] else garden.STAGES[bed['stage']]}"
                         for bed in yard["garden"] if bed["flower"])
        extra = (f"前院花圃：{beds or '空著'}。" + (f"花瓶插著{yard['vase']}。" if yard["vase"] else "")
                 + (f"魚缸除了{fish.get('name') or '小魚'}還有缸友：{'、'.join(mates)}。" if mates else "")
                 + (f"水桶裡還有 {'、'.join(f'{k}×{v}' for k, v in waiting.items())} 等著決定。" if waiting else ""))
    return (f"小屋存款有 {balance} 元。{target}{ROOM_BASICS if room_basics is None else room_basics}{decor}{extra}"
            f"今天{shifts or '還沒上班'}。帳本今天入帳 {today['income']} 元，支出 {today['spending']} 元。{water}")
