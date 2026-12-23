"""自由釣魚的水桶、缸友和料理折抵。"""

from collections import Counter
from datetime import date

from .ledger import day_key


DEFAULT_NOTE = "沒特別決定"
STALL_NOTE = "擺攤"
ACTIONS = {"sell", "keep", "eat", "stall"}  # stall：先留在水桶，今天擺攤時原價賣；沒擺成就照過期處理


def tank(conn):
    return [row[0] for row in conn.execute(
        "SELECT fish FROM bucket WHERE disposition='keep' ORDER BY decided_day, rowid")]


def capacity(conn, economy):
    plants = conn.execute("SELECT 1 FROM inventory WHERE item='aquarium_plants'").fetchone()
    return economy["tank_capacity"] + int(plants is not None)


def pending(conn, day, economy, *, expired=False):
    rows = conn.execute("SELECT * FROM bucket WHERE disposition='pending' AND day<? ORDER BY rowid", (day,))
    today = date.fromisoformat(day)
    return [row for row in rows
            if ((today - date.fromisoformat(row["day"])).days > economy["bucket_days"]) == expired]


def counts(conn, day, economy):
    return Counter(row["fish"] for row in pending(conn, day, economy))


def resolve(ledger, conn, now, economy, decisions, *, expired=False):
    day = day_key(now)
    key = f"fish_pick:{day}"
    if not expired and ledger.entry(conn, key):
        return
    rows = pending(conn, day, economy, expired=expired)
    choices = decisions or {}
    available = {row["fish"] for row in rows}
    if (not isinstance(decisions, dict) or choices.keys() - available
            or any(type(act) is not str or act not in ACTIONS for act in choices.values())):
        ledger.reject(conn, now, "fish", "invalid_fish")
        choices = {}

    room = capacity(conn, economy) - len(tank(conn))
    sold = conn.execute("SELECT COALESCE(SUM(amount),0) FROM ledger WHERE day=? AND kind='fish_sell' AND note!=?",
                        (day, STALL_NOTE)).fetchone()[0]
    remaining = economy["free_sell_cap"] - sold
    for row in rows:
        name = row["fish"]
        action, amount = choices.get(name, "eat"), 0
        note = "" if name in choices else DEFAULT_NOTE
        if action == "stall":
            continue
        if action == "keep":
            if room > 0:
                room -= 1
                ledger.discover(conn, "fish", name, day)
            else:
                action, note = "sell", "缸滿改賣"
        if action == "sell":
            price = max(1, (economy["fish_prices"][name] * economy["free_sell_percent"] + 50) // 100)
            if price <= remaining:
                amount = price
                remaining -= price
            else:
                action, note = "eat", f"{note}，達賣魚上限改吃" if note else "達賣魚上限改吃"
        ledger.post(conn, f"fish:{row['key']}", now, f"fish_{action}", amount, name, note)
        conn.execute("UPDATE bucket SET disposition=?, decided_day=? WHERE key=?", (action, day, row["key"]))
    if rows and not expired:
        ledger.post(conn, key, now, "fish_pick")


def sell_at_stall(ledger, conn, now, economy, day, room):
    """擺攤：水桶裡到那天為止還沒處理的魚照原價賣，貴的先賣，賣到 room 元為止；賣剩的留在水桶。"""
    rows = conn.execute("SELECT * FROM bucket WHERE disposition='pending' AND day<=? ORDER BY rowid", (day,)).fetchall()
    for row in sorted(rows, key=lambda row: -economy["fish_prices"][row["fish"]]):
        price = economy["fish_prices"][row["fish"]]
        if price > room:
            continue
        room -= price
        ledger.post(conn, f"fish:{row['key']}", now, "fish_sell", price, row["fish"], STALL_NOTE)
        conn.execute("UPDATE bucket SET disposition='sell', decided_day=? WHERE key=?", (day_key(now), row["key"]))


def charge_snack(ledger, conn, now, key, code):
    credits, used = conn.execute("""
        SELECT COALESCE(SUM(kind='fish_eat'),0), COALESCE(SUM(kind='eat_own_fish'),0)
        FROM ledger WHERE day=? AND kind IN ('fish_eat','eat_own_fish')
    """, (day_key(now),)).fetchone()
    if credits <= used:
        return False
    return ledger.post(conn, key, now, "eat_own_fish", item=code, note="吃自己的魚")
