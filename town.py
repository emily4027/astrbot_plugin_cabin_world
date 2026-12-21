"""小鎮 NPC 純函式核心：行程、NPC 之間的事、跟小屋主人的互動、交情分數。

不 import astrbot、不碰網路、不呼叫模型。所有「亂數」都由 sha256(日期＋角色＋…) 決定，
同樣的輸入一定得到同樣的結果，重開機不會重排、也不會重複。

資料流：
    cast = load_cast()
    plans = plan_day(cast, day, weather, bonds)        # 每天早上排好全天
    events = npc_events(cast, plans, day, bonds)      # NPC 之間的事
    meet(...)                                          # 小屋主人換活動時，同地點的 NPC 事件
    gossip(...)                                        # NPC 轉述她沒看到的事
    bonds = update_bonds(bonds, events)                # 每天結算一次
"""

from datetime import date
from hashlib import sha256
import json
import re
from pathlib import Path

FISH = "fish"
DEFAULT_CAST = Path(__file__).with_name("town_cast.json")
PLAN_TRIES = 40
# 公開近況頁可能出現的固定活動代碼（除了行程表裡有的以外）
EXTRA_ACTS = ("sleep", "work", "dinner", "visit", "leave_note")


# ---------- 小工具 ----------

def _rand(*parts):
    """由內容決定的 0～1 亂數。"""
    digest = sha256("|".join(str(part) for part in parts).encode()).digest()
    return int.from_bytes(digest[:8], "big") / 2 ** 64


def _mins(hhmm):
    hour, minute = hhmm.split(":")
    return int(hour) * 60 + int(minute)


def _hhmm(mins):
    return f"{mins // 60:02d}:{mins % 60:02d}"


def _pair(a, b):
    return "|".join(sorted((a, b)))


def _npcs(cast):
    return {npc["id"]: npc for npc in cast["npcs"]}


def _seg_at(segs, now):
    for seg in segs:
        if _mins(seg["start"]) <= now < _mins(seg["end"]):
            return seg
    return None


def host_of(cast, her_place, her_act=None):
    """0.7.0 串門子：她醒著待在某位鄰居家時，回那位鄰居的 id（主人一定在家招待）；否則 None。"""
    if her_act == "sleep":
        return None
    return next((npc["id"] for npc in cast["npcs"] if npc["home"] == her_place), None)


def visit_choices(cast):
    """給她排行程用的串門子選項：(鄰居家, 物件, use) → 顯示文字。"""
    return {(npc["home"], "guest_seat", "visit"): f"去 {npc['name']}家串門子" for npc in cast["npcs"]}


def _weighted(options, rnd):
    total = sum(weight for _, weight in options)
    point = rnd * total
    for item, weight in options:
        point -= weight
        if point < 0:
            return item
    return options[-1][0]


# ---------- 載入與檢查 ----------

def load_cast(path=None):
    """讀角色、地點、行程表、句庫設定，並檢查必要欄位。"""
    cast = json.loads(Path(path or DEFAULT_CAST).read_text(encoding="utf-8"))
    places = cast["places"]
    for npc in cast["npcs"]:
        if npc["home"] not in places or npc["work"] not in places:
            raise ValueError(f"{npc['id']} 的家或打工地點不在地點表")
        if not 0 <= _mins(npc["wake"]) < _mins(npc["sleep"]) <= 1440:
            raise ValueError(f"{npc['id']} 的起床睡覺時間無效")
    last = None
    for slot in cast["slots"]:
        if last is not None and _mins(slot["start"]) != last:
            raise ValueError("時段必須首尾相接")
        last = _mins(slot["end"])
        for place, _act, weight in cast["schedule"][slot["name"]]:
            if place not in ("home", "$visit") and place not in places:
                raise ValueError(f"行程表有未知地點 {place}")
            if weight <= 0:
                raise ValueError("權重必須大於 0")
    for kind, lines in cast["lexicon"].items():
        if len(lines) < 8:
            raise ValueError(f"句庫 {kind} 少於 8 句")
    return cast


def initial_bonds(cast):
    """所有交情的起始分數：NPC 兩兩，以及每個 NPC 對小屋主人。"""
    ids = [npc["id"] for npc in cast["npcs"]]
    bonds = {}
    for i, a in enumerate(ids):
        for b in ids[i + 1:]:
            bonds[_pair(a, b)] = float(cast["bond_init"]["npc"])
        bonds[_pair(a, FISH)] = float(cast["bond_init"]["fish"])
    return bonds


# ---------- 行程 ----------

def _on_shift(cast, npc_id, day):
    """這一天是不是這個 NPC 的打工日：每週依雜湊排名取前 N 天。"""
    current = date.fromisoformat(day)
    year, week, weekday = current.isocalendar()
    ranked = sorted(range(7), key=lambda d: _rand(year, week, npc_id, d, "shift"))
    return weekday - 1 in ranked[:cast["shifts_per_week"]]


def _weather_mult(cast, weather, place):
    return cast["weather_mult"].get(weather or "sunny", {}).get(place, 1.0)


def _plan_once(cast, day, weather, bonds, salt):
    npcs = cast["npcs"]
    friday = date.fromisoformat(day).weekday() == 4
    shifts = {npc["id"]: _on_shift(cast, npc["id"], day) for npc in npcs}
    rows = {npc["id"]: [] for npc in npcs}
    prev = {npc["id"]: npc["home"] for npc in npcs}
    for slot in cast["slots"]:
        lo, hi = _mins(slot["start"]), _mins(slot["end"])
        choice = {}
        for npc in npcs:
            nid = npc["id"]
            start, end = max(lo, _mins(npc["wake"])), min(hi, _mins(npc["sleep"]))
            if end <= start:
                continue
            if slot["name"] in cast["work_slots"] and shifts[nid]:
                pick = [npc["work"], "work"]
            elif friday and slot["name"] in cast["friday_slots"]:
                pick = ["restaurant", "dinner"]
            else:
                options = []
                for place, act, weight in cast["schedule"][slot["name"]]:
                    real = npc["home"] if place == "home" else place
                    weight *= npc["mult"].get(place, 1.0) * _weather_mult(cast, weather, place)
                    if real == prev[nid]:
                        weight *= cast["stay_penalty"]
                    options.append(((real, act), weight))
                pick = list(_weighted(options, _rand(day, salt, slot["name"], nid, "pick")))
            choice[nid] = {"start": start, "end": end, "place": pick[0], "act": pick[1], "with": []}
        _resolve_visits(cast, day, salt, slot["name"], choice, bonds)
        for nid, item in choice.items():
            prev[nid] = item["place"]
            rows[nid].append(item)
    return {nid: _merge(items) for nid, items in rows.items()}


def _resolve_visits(cast, day, salt, slot_name, choice, bonds):
    """$visit 改成實際去處：交情最高、而且當下人在家的鄰居（或小屋主人家）。"""
    npcs = _npcs(cast)
    hosts = [nid for nid, item in choice.items() if item["place"] == npcs[nid]["home"]]
    for nid, item in choice.items():
        if item["place"] != "$visit":
            continue
        options = []
        for host in hosts:
            if host != nid:
                score = bonds.get(_pair(nid, host), 0) + _rand(day, salt, slot_name, nid, host) * 10
                options.append((score, host))
        fish_score = bonds.get(_pair(nid, FISH), 0) - 15 + _rand(day, salt, slot_name, nid, FISH) * 10
        options.append((fish_score, FISH))
        _, target = max(options)
        if target == FISH:
            item["place"], item["with"] = "xjhome", [FISH]
        else:
            item["place"], item["with"] = npcs[target]["home"], [target]
            choice[target]["with"].append(nid)


def _merge(items):
    merged = []
    for item in items:
        if merged and all(merged[-1][k] == item[k] for k in ("place", "act", "with")) \
                and merged[-1]["end"] == item["start"]:
            merged[-1]["end"] = item["end"]
        else:
            merged.append(dict(item))
    out = []
    for seg in merged:
        row = {"start": _hhmm(seg["start"]), "end": _hhmm(seg["end"]), "place": seg["place"], "act": seg["act"]}
        if seg["with"]:
            row["with"] = sorted(seg["with"])
        out.append(row)
    return out


def _changes(segs):
    return sum(1 for a, b in zip(segs, segs[1:]) if a["place"] != b["place"])


def plan_day(cast, day, weather=None, bonds=None):
    """每個 NPC 當天全天行程 {npc_id: [{start,end,place,act,with?}]}，涵蓋起床到睡覺。

    同輸入同結果。為了讓每人每天換地點 4～7 次，會用固定順序的「鹽」重排，
    取第一組符合的；40 次都不符合就用最後一組。
    """
    bonds = bonds if bonds is not None else initial_bonds(cast)
    low, high = cast["target_changes"]
    plans = None
    for salt in range(PLAN_TRIES):
        plans = _plan_once(cast, day, weather, bonds, salt)
        if all(low <= _changes(segs) <= high for segs in plans.values()):
            break
    return plans


# ---------- 事件 ----------

def _template(cast, kind, day, seed, speaker=None, used=None, offset=0):
    """挑句型：依日期單雙拆成兩組，連續兩天一定不同組，所以同句不會連兩天。"""
    parity = date.fromisoformat(day).toordinal() % 2
    pool = [t for i, t in enumerate(cast["lexicon"][kind]) if i % 2 == parity]
    quirk = cast["quirk_lines"].get(speaker, {}).get(kind) if speaker else None
    if quirk and _rand(seed, "quirk") < 0.4:
        pool = [t for i, t in enumerate(quirk) if i % 2 == parity] or pool
    start = int(_rand(seed, "line") * len(pool)) + offset
    choice = pool[start % len(pool)]
    for step in range(len(pool)):
        candidate = pool[(start + step) % len(pool)]
        if used is None or candidate not in used:
            choice = candidate
            break
    if used is not None:
        used.add(choice)
    return choice


def _names(cast, ids):
    npcs = _npcs(cast)
    names = [cast["fish_name"] if i == FISH else npcs[i]["name"] for i in ids]
    names += [""] * (3 - len(names))
    return {"a": names[0], "b": names[1], "c": names[2]}


def _event(cast, day, t, place, who, kind, seed, used=None, speaker=None, fish=False, key=None, offset=0):
    speaker = speaker or (who[0] if who else None)
    order = [speaker] + [i for i in who if i != speaker] if who else []
    if kind == "dinner":
        order = list(who)
    template = _template(cast, kind, day, seed, speaker if speaker != FISH else None, used, offset)
    names = _names(cast, order + ([FISH] if fish else []))
    event = {
        "key": key or f"{day}|{t}|{'+'.join(sorted(who))}|{kind}",
        "day": day, "t": t, "place": place, "who": sorted(who), "kind": kind,
        "text": template.format(**names),
    }
    if fish:
        event["fish"] = True
    return event


def npc_events(cast, plans, day, bonds):
    """NPC 之間同地點同時段的事件，已排序；每天最多 max_npc_events 件，key 不重複。"""
    points = sorted({_mins(s[k]) for segs in plans.values() for s in segs for k in ("start", "end")})
    raw = []
    for lo, hi in zip(points, points[1:]):
        by_place = {}
        for nid, segs in plans.items():
            seg = _seg_at(segs, lo)
            if seg:
                by_place.setdefault(seg["place"], []).append((nid, seg["act"]))
        for place, members in by_place.items():
            if len(members) < 2:
                continue
            ids = tuple(sorted(m[0] for m in members))
            acts = {m[1] for m in members}
            if raw and raw[-1][0] == place and raw[-1][1] == ids and raw[-1][3] == lo:
                raw[-1][3] = hi
                raw[-1][4] |= acts
            else:
                raw.append([place, ids, lo, hi, acts])
    used = set()
    candidates = []
    for place, ids, lo, hi, acts in raw:
        if hi - lo < 30:
            continue
        if "dinner" in acts:
            kind, who = "dinner", list(ids)
        else:
            who = list(ids)
            if len(who) > 2:
                who = list(max(((a, b) for i, a in enumerate(ids) for b in ids[i + 1:]),
                               key=lambda p: bonds.get(_pair(*p), 0)))
            kind = "visit" if "visit" in acts else cast["place_kind"].get(place, "chat")
        t = _hhmm(lo)
        seed = (day, t, place, "+".join(who), kind)
        if kind != "dinner" and _rand(*seed, "gate") >= cast["event_chance"]:
            continue
        speaker = who[int(_rand(*seed, "speaker") * len(who))]
        event = _event(cast, day, t, place, who, kind, seed, used, speaker)
        candidates.append((kind != "dinner", _rand(day, event["key"], "cap"), event))
    candidates.sort(key=lambda c: c[:2])
    kept = [c[2] for c in candidates[:cast["max_npc_events"]]]
    return sorted(kept, key=lambda e: (e["t"], e["key"]))


# 她打工的地點 → (客人, 同事幫忙, 路人) 句庫；0.8.0 加電玩城、湯屋
SHIFT_KINDS = {"shop": ("customer", "help_stock", "passer"),
               "arcade": ("customer_arcade", "help_arcade", "passer_arcade"),
               "onsen": ("customer_onsen", "help_onsen", "passer_onsen")}


SHIFT_SPAN = 120  # 一班最長 120 分鐘（排程規則）


def _shop_shift_events(cast, plans, day, place="shop", start=None):
    """小屋主人在 place 打工那一班的客人與幫手事件（1～4 位，NPC 加路人合計）。
    start（0.8.0）：她這班實際開始的 HH:MM，事件排在開工後 120 分鐘內；沒給就用 cast["shift"]（舊行為）。"""
    customer_kind, help_kind, passer_kind = SHIFT_KINDS[place]
    tag = "" if place == "shop" else place + "_"
    if start is None:
        begin, finish = (_mins(x) for x in cast["shift"])
    else:
        begin = _mins(start) // 30 * 30
        finish = min(begin + SHIFT_SPAN, 1440)
    blocks = list(range(begin, finish, 30))
    target = int(_weighted([(int(n), w) for n, w in cast["shop_customers"].items()],
                           _rand(day, f"{tag}shop_count" if tag else "shop_count")))

    def first_block(seg):
        lo, hi = _mins(seg["start"]), _mins(seg["end"])
        return next((b for b in blocks if b + 30 > lo and b < hi), None)

    customers, helpers = [], []
    for nid, segs in plans.items():
        for seg in segs:
            if seg["place"] != place:
                continue
            block = first_block(seg)
            if block is None:
                continue
            (helpers if seg["act"] == "work" else customers).append((block, nid))
    customers.sort()
    customers = customers[:4]
    events = []
    for block, nid in customers:
        t = _hhmm(block)
        events.append(_event(cast, day, t, place, [nid], customer_kind, (day, t, nid, customer_kind), fish=True))
    for block, nid in helpers[:1]:
        t = _hhmm(block)
        events.append(_event(cast, day, t, place, [nid], help_kind, (day, t, nid, help_kind), fish=True))
    used = {block for block, _ in customers}
    free = sorted((b for b in blocks if b not in used), key=lambda b: _rand(day, b, tag + "passer"))
    passers = sorted(free[:max(0, target - len(customers))])
    base = int(_rand(day, tag + "passer_start") * 1000)
    parity = date.fromisoformat(day).toordinal() % 2
    pool = [t for i, t in enumerate(cast["lexicon"][passer_kind]) if i % 2 == parity]
    for n, block in enumerate(passers):
        t = _hhmm(block)
        events.append({
            "key": f"{day}|{t}|{tag}passer{n}|passer", "day": day, "t": t, "place": place, "who": [],
            "kind": "passer", "text": pool[(base + n) % len(pool)], "fish": True,
        })
    return sorted(events, key=lambda e: (e["t"], e["key"]))


def meet(cast, plans, day, hhmm, her_place, her_act, seen_keys, shift_start=None):
    """小屋主人在某地點做某事時，同地點的 NPC 事件（已出現過的 key 不再產生）。

    - 她在小賣部、電玩城、湯屋打工（act=work）：這班的客人、路人、同事幫忙，只回傳 t <= hhmm 的。
    - 其他地點：每個跟她同地點的 NPC 區段回傳一件事（t 是 NPC 區段起點）。
    - 到她家：只在她在家且醒著（act != sleep）時。
    """
    seen = set(seen_keys)
    now = _mins(hhmm)
    if her_act == "sleep" or her_place not in cast["places"]:
        return []
    found = []
    host = host_of(cast, her_place, her_act)
    if host:  # 去鄰居家串門子：主人一定在，每天每位主人一件
        found.append(_event(cast, day, hhmm, her_place, [host], "fish_guest", (day, host, "fish_guest"),
                            fish=True, key=f"{day}|guest|{host}"))
    if her_place in SHIFT_KINDS and her_act == "work":
        floor = _mins(shift_start) // 30 * 30 if shift_start else 0
        found = [e for e in _shop_shift_events(cast, plans, day, her_place, shift_start)
                 if floor <= _mins(e["t"]) <= now]
    else:
        for nid, segs in plans.items():
            if nid == host:
                continue
            seg = _seg_at(segs, now)
            if not seg or seg["place"] != her_place or _mins(seg["end"]) - _mins(seg["start"]) < 30:
                continue
            if her_place == "xjhome":
                kind = "fish_visit"
            elif seg["act"] == "work":
                kind = "fish_clerk"
            else:
                kind = "fish_chat"
            seed = (day, seg["start"], nid, kind)
            if _rand(*seed, "gate") >= cast["meet_chance"]:
                continue
            found.append(_event(cast, day, seg["start"], her_place, [nid], kind, seed, fish=True))
    return [e for e in found if e["key"] not in seen]


def gossip(cast, events_today, events_yesterday, npc_id, seen_keys, day=None, hhmm=None):
    """NPC 跟她見面時，有機率轉述她沒看到的事，回傳標 heard=True 的事件，沒有則 None。

    day 沒給時由事件推得；hhmm 有給時，今天只轉述 t <= hhmm 的事。
    """
    seen = set(seen_keys)
    if day is None:
        sample = (events_today or events_yesterday or [None])[0]
        if sample is None:
            return None
        day = sample["day"] if events_today else \
            date.fromordinal(date.fromisoformat(sample["day"]).toordinal() + 1).isoformat()
    now = _mins(hhmm) if hhmm else None
    pool = []
    for event in list(events_yesterday) + list(events_today):
        if npc_id not in event["who"] or event.get("fish") or event.get("heard"):
            continue
        if now is not None and event["day"] == day and _mins(event["t"]) > now:
            continue
        key = f"gossip|{event['key']}|{npc_id}"
        if event["key"] in seen or key in seen:
            continue
        pool.append((event, key))
    if not pool or _rand(day, npc_id, hhmm or "", "gossip") >= cast["gossip_chance"]:
        return None
    event, key = pool[int(_rand(day, npc_id, hhmm or "", "gossip_pick") * len(pool))]
    teller = _npcs(cast)[npc_id]["name"]
    inner = event["text"].replace(teller, "我")
    template = _template(cast, "gossip", day, (day, npc_id, key))
    return {
        "key": key, "day": day, "t": hhmm or event["t"], "place": event["place"], "who": [npc_id],
        "kind": "gossip", "heard": True, "from": event["key"],
        "text": template.format(a=teller, text=inner),
    }


# ---------- 交情 ----------

def update_bonds(bonds, events, cast=None):
    """每天結算一次：同事件的兩人加分，今天沒一起出現的組合慢慢降；範圍 0～100。"""
    cast = cast or load_cast()
    touched = set()
    new = dict(bonds)
    for event in events:
        if event.get("heard"):
            continue
        who = list(event["who"])
        if event.get("fish"):
            who.append(FISH)
        gain = cast["bond_gain"].get(event["kind"], 1)
        for i, a in enumerate(who):
            for b in who[i + 1:]:
                key = _pair(a, b)
                if key in new:
                    new[key] = min(100.0, new[key] + gain)
                    touched.add(key)
    for key in new:
        if key not in touched:
            new[key] = max(0.0, new[key] - cast["bond_decay"])
    return {key: round(value, 2) for key, value in new.items()}


# ---------- 名冊與公開資料 ----------

def roster_text(cast):
    """鄰居名冊固定片段：三人各一句，並說明跟產品、影片圖片裡同名的角色不同。"""
    return cast["roster_header"] + "\n" + "\n".join(npc["roster"] for npc in cast["npcs"])


def public_codes(cast):
    """公開資料可能出現的全部代碼（給測試與前端白名單用）。"""
    acts = {act for rows in cast["schedule"].values() for _, act, _ in rows} | set(EXTRA_ACTS)
    acts.discard("$visit")
    return {"ids": {npc["id"] for npc in cast["npcs"]}, "places": set(cast["places"]), "acts": acts}


HER_ACT_RE = re.compile(r"^[a-z][a-z_]{0,23}$")  # 她的活動只收固定代碼（行程 use，例：meal、soak、job_shop）


def public_town(cast, plans, hhmm, her_place, her_act=None):
    """給公開近況頁：只有角色 id、地點代碼、活動代碼，沒有任何句子。
    her_act（0.6.1）：她的活動代碼，給近況頁場景擺姿勢；不是固定代碼格式就給空字串。"""
    now = _mins(hhmm)
    npcs = []
    host = host_of(cast, her_place, her_act)
    for npc in cast["npcs"]:
        seg = _seg_at(plans.get(npc["id"], []), now)
        if npc["id"] == host:
            place, act = her_place, "visit"  # 0.7.0：她來串門子，主人在家招待
        elif seg is None:
            place, act = npc["home"], "sleep"
        else:
            place, act = seg["place"], seg["act"]
            if place == "xjhome" and her_place != "xjhome":
                act = "leave_note"
        npcs.append({"id": npc["id"], "place": place, "act": act})
    act = her_act if isinstance(her_act, str) and HER_ACT_RE.match(her_act) else ""
    return {"time": hhmm, "her": her_place if her_place in cast["places"] else None, "her_act": act, "npcs": npcs}
