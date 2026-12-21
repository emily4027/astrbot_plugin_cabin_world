"""規則版的她：沒有外部插件幫忙排行程、做決定時（內建作息、llm 模式）才用，不呼叫模型。

- add_chores：在當天行程裡切出澆花、餵魚、吃點心、去鄰居家串門子的時段。
- decide：每天醒著時做一次買賣、種花、養魚的決定，格式跟外部插件交給 plan_picked 的 JSON 一樣，
  所以金額、額度、庫存都走同一套檢查。接了外部插件（plugin 模式）時兩個都不會被呼叫。
"""

from datetime import date
import json

from . import bucket, garden
from .economy import FLOWERS, ITEMS, JOBS
from .ledger import day_key
from .life_source import clock_text, make_item, minutes, rng_for

KEEP_WHOLE = {"sleep", "meal", "nap", "shower", "soak", "visit", *JOBS}  # 不從這些時段裡切
SPARE = 50  # 元：家具買齊後，存款超過這個數的一半，週六拿去上餐廳（存越多花越多，錢才不會一直堆）
SATURDAY = 5


def _carve(items, use, length, earliest, latest, **extra):
    """從第一個放得下的自由時段開頭切一段給 use；前後都落在 earliest～latest。切不出來就算了。"""
    for index, row in enumerate(items):
        start, end = minutes(row["start"]), minutes(row["end"]) or 1440
        begin = max(start, earliest)
        if row["use"] in KEEP_WHOLE or row.get("chore") or begin + length > min(end, latest):
            continue
        pieces = [dict(row, start=clock_text(start), end=clock_text(begin))] if begin > start else []
        pieces.append(dict(make_item(begin, begin + length, use), chore=True, **extra))
        if end > begin + length:
            pieces.append(dict(row, start=clock_text(begin + length), end=clock_text(end)))
        items[index:index + 1] = pieces
        return


def add_chores(plan, *, garden_on=True, homes=()):
    """回傳加了家事的新行程；同一天結果固定。行程裡已經有的就不重複加。homes：可以串門子的鄰居家。"""
    day, items = plan["day"], [dict(row) for row in plan["items"]]
    rng, have = rng_for(day, "chores"), {row["use"] for row in items}
    if homes and "visit" not in have and rng.randrange(100) < 35:
        home = rng.choice(sorted(homes))
        _carve(items, "visit", rng.choice((45, 60)), rng.choice((600, 780, 900)), 1200, place=home, object="guest_seat")
    chores = [("feed_fish", 10, 0), ("water_plant", 10, 0)]
    if garden_on:
        chores.insert(0, ("garden_water", 15, 0))
    for use, length, earliest in chores:
        if use not in have:
            _carve(items, use, length, earliest, 1440)
    if "snack" not in have and "drink" not in have:
        kind = rng.choice(("snack", "drink"))
        code = rng.choice([code for code, item in ITEMS.items() if item.kind == kind and code != "water"])
        _carve(items, kind, 15, rng.choice((840, 900, 960)), 1320, object=code,
               label=("吃" if kind == "snack" else "喝") + ITEMS[code].name)
    if date.fromisoformat(day).weekday() == SATURDAY:  # 週六晚餐上餐廳
        dinner = next((row for row in reversed(items) if row["use"] == "meal" and minutes(row["start"]) >= 960), None)
        if dinner:
            dinner.update(place="restaurant", label="上餐廳吃飯")
    return dict(plan, items=items)


def eat_out(world, now):
    """週六在餐廳吃飯：沒有要存的家具時，把超過 SPARE 的一半花掉；還在存錢就不花。"""
    with world.ledger.connect(write=True) as conn:
        extra = world.ledger.balance(conn) - SPARE
        if extra >= 2 and not world.goal(conn):
            world.ledger.post(conn, f"eat_out:{day_key(now)}", now, "eat_out", -(extra // 2), note="上餐廳吃好一點")


def _fish(conn, day, economy, saving):
    """沒養過的留著養（缸還有位子才留）；還在存家具就賣，不然就吃掉。"""
    room = bucket.capacity(conn, economy) - len(bucket.tank(conn))
    known = {row[0] for row in conn.execute("SELECT item FROM dex WHERE kind='fish'")}
    picks = {}
    for name, count in bucket.counts(conn, day, economy).items():
        if name not in known and room > 0:
            picks[name], room = "keep", max(0, room - count)  # 放不下的那幾尾會自動賣掉
        else:
            picks[name] = "sell" if saving else "eat"
    return picks


def decide(world, now):
    """今天的決定（JSON 陣列字串，給 plan_picked）。要在 plan_extension 之後呼叫：候選清單由它寫進帳本。"""
    day, economy, prices = day_key(now), world.economy, world.prices
    rng, today = rng_for(day, "decide"), date.fromisoformat(day)
    pick = {"buy": "", "goal": "", "why": ""}
    with world.ledger.connect() as conn:
        owned, placements = world.ledger.holdings(conn)
        goal, balance = world.goal(conn, owned, placements), world.ledger.balance(conn)
        offered = [code for code in world.ledger.get(conn, f"candidates:{day}", []) if prices[code] <= balance]
        if world.ledger.entry(conn, f"buy:{day}"):
            offered = []  # 今天已經買過（例如升級當天）
        beds = garden.plots(world.ledger, conn) if world.phase2_enabled else {}
        empty = [plot for plot, state in beds.items() if not state or state["withered"]]
        if goal in offered:
            pick["buy"] = goal
        elif empty and not any(owned.get(seed) for seed in FLOWERS):
            grown = {row[0] for row in conn.execute("SELECT item FROM dex WHERE kind='flower'")}
            seeds = [code for code in offered if code in FLOWERS]  # 還沒種過的先種，好湊圖鑑
            pick["buy"] = rng.choice([code for code in seeds if code not in grown] or seeds or [""])
        elif not goal and today.weekday() == 2:  # 家具買齊後，每週三買個小東西
            fun = [code for code in offered if code == "star_stickers" or code == "aquarium_plants" and not owned.get(code)]
            pick["buy"] = max(fun, key=lambda code: prices[code], default="")
        if not world.phase2_enabled:
            return json.dumps([pick], ensure_ascii=False)
        pick["fish"] = _fish(conn, day, economy, bool(goal))
        ready = garden.ready_ids(world.ledger, conn)
        vase = world.ledger.get(conn, "garden_vase")
        pick["flowers"] = {}
        for plot, state in beds.items():
            if state and state["id"] in ready:
                pick["flowers"][str(plot)] = ("sell" if goal else "keep") if vase else "vase"
                vase = True
        pick["clear"] = [plot for plot, state in beds.items() if state and state["withered"]]
        seeds = [seed for seed in FLOWERS if owned.get(seed)] or [code for code in [pick["buy"]] if code in FLOWERS]
        free = empty + [int(plot) for plot, act in pick["flowers"].items() if act != "keep"]
        if seeds and free:  # 今天剪掉的那塊可以馬上再種
            pick["plant"] = {"seed": rng.choice(seeds), "plot": free[0]}
        if today.weekday() == SATURDAY and placements:  # 週六換一下擺設
            pick["move"] = {"item": rng.choice(sorted(placements.values())), "pos": rng.randrange(3)}
    return json.dumps([pick], ensure_ascii=False)
