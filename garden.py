"""前院兩塊花圃的生長、收成與公開狀態。"""

from .economy import FLOWERS
from .ledger import day_key


DAY = 86400
PLOTS = (0, 1)
STAGES = ("種子", "發芽", "長葉", "開花")
WATER_CHOICE = ("xjhome", "garden", "garden_water")
RAIN_CODES = frozenset(range(51, 68)) | frozenset(range(80, 83)) | frozenset(range(95, 100))


def migrate_seeds(ledger, conn):
    # 保留原品項數量給第一期，另外記住已換算的舊種子，避免每次開機重複補種子。
    migrated = ledger.get(conn, "legacy_seeds_migrated", 0)
    quantity = conn.execute("SELECT quantity FROM inventory WHERE item='flower_seeds'").fetchone()
    delta = (quantity[0] if quantity else 0) - migrated
    if delta > 0:
        conn.execute("""
            INSERT INTO inventory VALUES ('seed_cosmos', ?)
            ON CONFLICT(item) DO UPDATE SET quantity=quantity+excluded.quantity
        """, (delta,))
        ledger.put(conn, "legacy_seeds_migrated", migrated + delta)


def plots(ledger, conn):
    return {plot: ledger.get(conn, f"garden:{plot}") for plot in PLOTS}


def dry_at(state, economy):
    rate = economy["garden_dry_per_hour"]
    return state["watered"] + 360000 / rate if rate else float("inf")


def moisture(state, now, economy):
    hours = max(0, now - state["watered"]) / 3600
    return max(0, 100 - hours * economy["garden_dry_per_hour"])


def stage(state):
    if not state or not state["growth"]:
        return 0
    days = FLOWERS[state["seed"]][1]
    return max(1, (3 * state["growth"] + days // 2) // days)


def advance(ledger, conn, now, economy, life):
    beds = plots(ledger, conn)
    weather = life.get("weather")
    code = weather.get("code") if isinstance(weather, dict) else None
    wants_water = life.get("use") == WATER_CHOICE[2] or (type(code) is int and code in RAIN_CODES)
    water = wants_water and any(state and not state["withered"] for state in beds.values())
    water = water and ledger.post(conn, f"garden_water:{day_key(now)}", now, "garden_water")
    for plot, state in beds.items():
        if not state:
            continue
        before = state.copy()
        seed = state["seed"]
        dry = dry_at(state, economy)
        wither = dry + 2 * DAY
        while not state["withered"] and not state["bloomed"] and state["next_growth"] <= min(now, wither):
            check = state["next_growth"]
            state["next_growth"] += DAY
            if check < dry and not state["dry_in_period"]:
                state["growth"] += 1
                if state["growth"] == FLOWERS[seed][1]:
                    state["bloomed"] = check
                    ledger.discover(conn, "flower", seed, day_key(check))
                    ledger.post(conn, f"bloom:{state['id']}", now, "flower_bloom", item=seed, note=str(plot))
            state["dry_in_period"] = False
        if state["bloomed"] and state["bloomed"] + 4 * DAY <= now:
            if not state["kept"]:
                ledger.post(conn, f"harvest:{state['id']}", now, "flower_keep", item=seed, note="沒特別決定")
            ledger.put(conn, f"garden:{plot}", None)
            continue
        if state["withered"]:
            continue
        if now >= wither:
            state["withered"] = True
            ledger.post(conn, f"wither:{state['id']}", now, "flower_wither", item=seed, note=str(plot))
        elif water and now >= state["watered"]:
            state["dry_in_period"] |= now >= dry and now > state["next_growth"] - DAY
            state["watered"] = now
        if state != before:
            ledger.put(conn, f"garden:{plot}", state)
    vase = ledger.get(conn, "garden_vase")
    if vase and now >= vase["until"]:
        ledger.put(conn, "garden_vase", None)


def ready_ids(ledger, conn):
    return [state["id"] for state in plots(ledger, conn).values()
            if state and state["bloomed"] and not state["withered"] and not state["kept"]]


def harvest(ledger, conn, now, choices, offered=()):
    """只處理排行程提示裡給她看過的那批開花（offered＝植株 id）。"""
    key = f"flowers:{day_key(now)}"
    if ledger.entry(conn, key):
        return
    ready = {str(plot): state for plot, state in plots(ledger, conn).items()
             if state and state["bloomed"] and not state["withered"] and not state["kept"] and state["id"] in offered}
    if (not isinstance(choices, dict) or choices.keys() - ready.keys()
            or any(act not in ("vase", "sell", "keep") for act in choices.values())):
        ledger.reject(conn, now, "flowers", "invalid_flowers")
        choices = {}
    for plot, state in ready.items():
        seed = state["seed"]
        action = choices.get(plot, "keep")
        amount = FLOWERS[seed][2] if action == "sell" else 0
        ledger.post(conn, f"harvest:{state['id']}", now, f"flower_{action}", amount, seed,
                    "" if plot in choices else "沒特別決定")
        if action == "vase":
            ledger.put(conn, "garden_vase", dict(seed=seed, until=now + 3 * DAY))
        if action == "keep":
            state["kept"] = True
        ledger.put(conn, f"garden:{plot}", state if action == "keep" else None)
    if ready:
        ledger.post(conn, key, now, "flowers_pick")


def clear(ledger, conn, now, selected):
    key = f"clear:{day_key(now)}"
    if ledger.entry(conn, key):
        return
    beds = plots(ledger, conn)
    if (not isinstance(selected, list) or len(selected) > len(PLOTS)
            or any(type(plot) is not int or plot not in beds or not (beds[plot] and beds[plot]["withered"])
                   for plot in selected)
            or len(set(selected)) != len(selected)):
        ledger.reject(conn, now, "clear", "invalid_clear")
    elif selected:
        ledger.post(conn, key, now, "garden_clear")
        for plot in selected:
            ledger.put(conn, f"garden:{plot}", None)


def plant(ledger, conn, now, choice):
    key = f"plant:{day_key(now)}"
    if choice == {} or ledger.entry(conn, key):
        return
    if not isinstance(choice, dict) or choice.keys() != {"seed", "plot"}:
        ledger.reject(conn, now, "plant", "invalid_plant")
        return
    seed, plot = choice["seed"], choice["plot"]
    if type(seed) is not str or seed not in FLOWERS or type(plot) is not int or plot not in PLOTS:
        ledger.reject(conn, now, "plant", "invalid_plant")
        return
    state = ledger.get(conn, f"garden:{plot}")
    if state and not state["withered"]:
        ledger.reject(conn, now, "plant", "plot_full")
        return
    row = conn.execute("SELECT quantity FROM inventory WHERE item=?", (seed,)).fetchone()
    if not row:
        ledger.reject(conn, now, "plant", "seed_unavailable")
        return
    ledger.post(conn, key, now, "garden_plant", item=seed, note=str(plot))
    if row[0] == 1:
        conn.execute("DELETE FROM inventory WHERE item=?", (seed,))
    else:
        conn.execute("UPDATE inventory SET quantity=quantity-1 WHERE item=?", (seed,))
    ledger.put(conn, f"garden:{plot}", dict(id=key, seed=seed, watered=now, growth=0,
                                           next_growth=now + DAY, dry_in_period=False,
                                           bloomed=None, withered=False, kept=False))


def public_state(ledger, conn, now):
    beds = [dict(plot=plot, flower=FLOWERS[state["seed"]][0] if state else "",
                 stage=stage(state), withered=bool(state and state["withered"]))
            for plot, state in plots(ledger, conn).items()]
    vase = ledger.get(conn, "garden_vase")
    blooms = conn.execute("SELECT item FROM dex WHERE kind='flower' ORDER BY item")
    return dict(garden=beds, vase=FLOWERS[vase["seed"]][0] if vase and now < vase["until"] else "",
                flowers=[FLOWERS[row[0]][0] for row in blooms])


def prompt(ledger, conn, now, economy, inventory):
    beds, harvests = [], []
    seeds = "、".join(f"{seed}×{inventory[seed]}" for seed in FLOWERS if seed in inventory)
    for plot, state in plots(ledger, conn).items():
        if not state:
            beds.append(f"{plot} 空")
            continue
        name, _, price = FLOWERS[state["seed"]]
        progress = "枯萎，可 clear" if state["withered"] else (
            f"{STAGES[stage(state)]}（水 {int(moisture(state, now, economy))}%）")
        beds.append(f"{plot} {name} {progress}")
        if state["bloomed"] and not state["withered"] and not state["kept"]:
            harvests.append(f"{plot} 號{name}可插花(vase)、賣(sell {price} 元)、留著(keep)")
    flowering = "；".join(harvests) + "。" if harvests else ""
    return f"花圃：{'、'.join(beds)}。庫存種子：{seeds or '無'}。{flowering}"
