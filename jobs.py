"""生活行程的取樣、漁獲批次與工作結算。"""

from datetime import datetime, timedelta
import json
import math
import re

from . import bucket
from .economy import ITEMS, JOBS, STALL, STALL_STEPS, shift_pay, week_start
from .ledger import pack
from .local_time import local_stamp


def active_entry(plan, local):
    """從今天的行程取出目前時段。午夜 00:00 作為結束時刻時代表日末。"""
    items = plan.get("items")
    if plan.get("day") != local.date().isoformat() or not isinstance(items, (list, tuple)):
        return None
    current = local.strftime("%H:%M")
    for row in items:
        if not isinstance(row, dict):
            continue
        start, end = row.get("start", ""), row.get("end", "")
        if not all(isinstance(value, str) and re.fullmatch(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]", value)
                   for value in (start, end)):
            continue
        if start <= current < (end if end != "00:00" else "24:00"):
            return row
    return None


def _paid(conn, day, use_test):
    """這天、這週已經領過薪水的班數。"""
    start = week_start(day)
    end = (datetime.fromisoformat(start).date() + timedelta(days=7)).isoformat()
    return conn.execute(f"""
        SELECT COALESCE(SUM(day=?),0), COUNT(*) FROM shifts
        WHERE day>=? AND day<? AND wage>0 AND use{use_test}?
    """, (day, start, end, STALL)).fetchone()


def shifts_left(conn, day, daily, weekly):
    """今天還能排幾班有薪水的工（擺攤另外算）。"""
    today, week = _paid(conn, day, "!=")
    return max(0, min(daily - today, weekly - week))


def stall_open(conn, economy, day):
    today, week = _paid(conn, day, "=")
    return today < 1 and week < economy["stall_weekly"]


def stall_level(conn):
    done = conn.execute("SELECT COUNT(*) FROM shifts WHERE use=? AND wage>0", (STALL,)).fetchone()[0]
    return 1 + sum(done >= step for step in STALL_STEPS)


def day_caps(ledger, conn, economy, day):
    """結算用的上限：照那天排行程時說好的；沒有紀錄（重裝、關機隔日）就用最寬的。"""
    told = ledger.get(conn, "job_cap") or {}
    if told.get("day") == day:
        return told["daily"], told["weekly"]
    if not economy["daily_shifts"] or not economy["weekly_shifts"]:
        return 0, 0
    return (max(economy["daily_shifts"], economy["busy_daily_shifts"]),
            max(economy["weekly_shifts"], economy["busy_weekly_shifts"]))


def _minutes(clock):
    hours, minutes = map(int, clock.split(":"))
    return hours * 60 + minutes


def rebase_shifts(ledger, zone):
    """換區只重算未結算的當地班末，保留班次鍵、實做分鐘和已付薪水。"""
    with ledger.connect(write=True) as conn:
        if ledger.get(conn, "shift_zone") == zone:
            return
        rows = conn.execute("SELECT key, day, end FROM shifts WHERE wage IS NULL").fetchall()
        for key, day, end in rows:
            stamp = local_stamp(datetime.fromisoformat(day).date(), _minutes(end) or 1440)
            conn.execute("UPDATE shifts SET ends_at=? WHERE key=?", (stamp, key))
        ledger.put(conn, "shift_zone", zone)


def register_shifts(conn, plan, local, min_shift=30):
    """行程一出來就把今天的班照「原始」起訖登記；之後臨時活動截短或改動都不改 planned。"""
    items = plan.get("items")
    day = local.date().isoformat()
    if plan.get("day") != day or not isinstance(items, (list, tuple)):
        return
    for entry in items:
        if not isinstance(entry, dict) or entry.get("use") not in JOBS:
            continue
        use, start, end = entry.get("use"), entry.get("start"), entry.get("end")
        if (entry.get("place"), entry.get("object")) != JOBS[use][:2]:
            continue
        if not all(isinstance(v, str) and re.fullmatch(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]", v) for v in (start, end)):
            continue
        end_minute = _minutes(end) or 1440
        planned = end_minute - _minutes(start)
        if planned < min_shift:  # 排班太短不算一班（防臨時活動把班切成一兩分鐘就領全薪）
            continue
        # 已有同一班（原始時段重疊）就不再登記，截短後的片段不會變成新的一班
        overlap = conn.execute("""SELECT 1 FROM shifts WHERE day=? AND use=? AND start<? AND
                                  (CASE end WHEN '00:00' THEN '24:00' ELSE end END)>?""",
                               (day, use, end if end != "00:00" else "24:00", start)).fetchone()
        if overlap:
            continue
        ends_at = local_stamp(local.date(), end_minute)
        conn.execute("""INSERT OR IGNORE INTO shifts(key,day,start,end,ends_at,use,planned,last_minute)
                        VALUES (?,?,?,?,?,?,?,?)""",
                     (f"shift:{day}:{start}:{use}", day, start, end, ends_at, use, planned, 0))


def observe_shift(conn, now, local, entry, use_now):
    """她現在的 use 是打工，就把這一分鐘記到「原始時段涵蓋現在」的那一班。"""
    if use_now not in JOBS:
        return None
    day = local.date().isoformat()
    current = local.strftime("%H:%M")
    row = conn.execute("""SELECT key FROM shifts WHERE day=? AND use=? AND wage IS NULL AND start<=?
                          AND (CASE end WHEN '00:00' THEN '24:00' ELSE end END)>? ORDER BY start LIMIT 1""",
                       (day, use_now, current, current)).fetchone()
    if row is None:
        return None
    minute = math.floor(now / 60)
    conn.execute("""
        UPDATE shifts SET worked=MIN(worked+1, planned), last_minute=?
        WHERE key=? AND wage IS NULL AND last_minute < ?
    """, (minute, row["key"], minute))
    return row["key"]


def observe_catches(ledger, conn, local, entry, use_now, today_fish, shift_key, fish_prices, *, phase2=False):
    if not isinstance(today_fish, list) or any(not isinstance(name, str) for name in today_fish):
        return
    day = local.date().isoformat()
    cursor = ledger.get(conn, "fishing_cursor")
    # 首次讀取只立基線。隔日從空清單開始，同一天的清單縮短沿用已記的長度。
    previous = len(today_fish) if cursor is None else cursor["length"] if cursor["day"] == day else 0
    if cursor and cursor["day"] > day:
        return
    if use_now is None and cursor is not None and len(today_fish) > previous:
        # 生活快照暫時讀不到（過期）時，用行程上這段的活動歸帳；行程也對不上就先不推進游標，等快照恢復再算
        use_now = entry.get("use") if entry and entry.get("use") in {"fish", "job_fishing"} else None
        if use_now is None or (use_now == "job_fishing" and not shift_key):
            return
    ledger.put(conn, "fishing_cursor", dict(day=day, length=max(previous, len(today_fish))))
    added = [name for name in today_fish[previous:] if name in fish_prices]
    if not added or use_now not in {"fish", "job_fishing"} or (use_now == "job_fishing" and not shift_key):
        return
    if entry and entry.get("use") == use_now:
        start = entry["start"]
    else:
        # 玩家臨時要求釣魚時，使用這次觀測到漁獲的分鐘。
        start = local.strftime("%H:%M")
    key = f"catch:{day}:{start}:{use_now}"
    if phase2 and use_now == "fish":
        for index, name in enumerate(today_fish[previous:], start=previous):
            if name in fish_prices and name != "舊鞋子":
                conn.execute("INSERT OR IGNORE INTO bucket(key,day,fish) VALUES (?,?,?)",
                             (f"{key}:{index}", day, name))
        added = [name for name in added if name == "舊鞋子"]
        if not added:
            return
        key += ":discard"
    row = conn.execute("SELECT fish, shift_key FROM catches WHERE key=?", (key,)).fetchone()
    fish = [*json.loads(row["fish"]), *added] if row else added
    link = row["shift_key"] if row else shift_key
    disposition = "sell" if link else "eat" if any(kind != "舊鞋子" for kind in fish) else "discard"
    conn.execute("""
        INSERT INTO catches VALUES (?,?,?,?,?) ON CONFLICT(key) DO UPDATE
        SET fish=excluded.fish, disposition=excluded.disposition
    """, (key, day, disposition, pack(fish), link))


def charge_food(ledger, conn, economy, now, local, entry, life, *, phase2=False):
    use, code = life.get("use"), life.get("object")
    if use not in {"snack", "drink"} or code not in ITEMS or ITEMS[code].kind != use:
        return
    day = local.date().isoformat()
    # 只扣行程上找得到的那一格（key 用行程開始時刻）；行程讀不到就這分鐘不扣，恢復後同一 key 不會重複
    if not entry or (entry.get("use"), entry.get("object")) != (use, code):
        return
    start = entry["start"]
    key = f"eat:{day}:{start}:{use}"
    if ledger.entry(conn, key) or (phase2 and use == "snack" and bucket.charge_snack(ledger, conn, now, key, code)):
        return
    price = economy["prices"][code]
    if price > ledger.balance(conn):
        ledger.post(conn, key, now, "drink_water", item="water", note="餘額不足，改喝水")
    else:
        ledger.post(conn, key, now, "eat", -price, code)


def settle_due(ledger, conn, economy, now):
    shifts = conn.execute("SELECT * FROM shifts WHERE wage IS NULL AND ends_at<=? ORDER BY ends_at, key",
                          (now,)).fetchall()
    for shift in shifts:
        key, use = shift["key"], shift["use"]
        if use == STALL:
            allowed = stall_open(conn, economy, shift["day"])
        else:
            allowed = shifts_left(conn, shift["day"], *day_caps(ledger, conn, economy, shift["day"])) > 0
        if allowed:
            fish = [name for row in conn.execute("SELECT fish FROM catches WHERE shift_key=? AND disposition='sell'",
                                                (key,)) for name in json.loads(row[0])]
            wage, result = shift_pay(economy, key, use, shift["planned"], shift["worked"], fish)
        else:
            wage, result = 0, "unpaid_cap"
        ledger.post(conn, key, now, "shift" if result != "unpaid_cap" else result, wage, use, result)
        conn.execute("UPDATE shifts SET wage=?, result=? WHERE key=?", (wage, result, key))
        if use == STALL and wage > 0:
            bucket.sell_at_stall(ledger, conn, now, economy, shift["day"], max(0, economy["stall_cap"] - wage))
