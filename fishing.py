"""釣魚紀錄的主狀態（原生活插件 fishing.py 搬入；生活的版本供獨立運作時退回）。

狀態格式 {total, by_kind, log:[{date, t, catches}][-30:]}，存帳本 kv `fishing_log`。
"""

import random
from collections import Counter

from .ledger import day_key

KEY = "fishing_log"
KINDS = ("小鯽魚", "溪哥", "吳郭魚", "鯉魚", "舊鞋子", "大鯉魚")
WEIGHTS = (36, 24, 20, 13, 6, 1)
BASE_CHANCE = 0.65
PENALTY = 0.6  # 下雨、夜晚各乘一次


def _check_state(state):
    if not isinstance(state, dict) or not isinstance(state.get("log", []), list) \
            or not isinstance(state.get("by_kind", {}), dict) or type(state.get("total", 0)) is not int:
        raise ValueError("舊釣魚紀錄格式錯誤")


def available(ledger):
    with ledger.connect() as conn:
        return ledger.get(conn, KEY) is not None


def record(ledger, now, minutes, raining, is_day, rng=None):
    """每 30 分鐘擲一次；回傳本次漁獲清單。"""
    rng = rng or random
    chance = BASE_CHANCE
    if raining:
        chance *= PENALTY
    if not is_day:
        chance *= PENALTY
    catches = [rng.choices(KINDS, weights=WEIGHTS)[0] for _ in range(int(minutes) // 30)
               if rng.random() < chance]
    with ledger.connect(write=True) as conn:
        state = ledger.get(conn, KEY) or {}
        counts = Counter(state.get("by_kind", {}))
        counts.update(catches)
        row = dict(date=day_key(now), t=now, catches=catches)
        ledger.put(conn, KEY, dict(total=state.get("total", 0) + len(catches), by_kind=dict(counts),
                                   log=[*state.get("log", []), row][-30:]))
    return catches


def read_daily(ledger, date):
    with ledger.connect() as conn:
        state = ledger.get(conn, KEY) or {}
    return [row for row in state.get("log", []) if row["date"] == date]


def read_status(ledger, now):
    date = day_key(now)
    with ledger.connect() as conn:
        state = ledger.get(conn, KEY) or {}
    return dict(today=[kind for row in state.get("log", []) if row["date"] == date for kind in row["catches"]],
                total=state.get("total", 0), by_kind=state.get("by_kind", {}))


def import_state(ledger, state):
    """帳本已有就不覆蓋，回 False；成功寫入回 True。"""
    if state is None:
        return False
    _check_state(state)
    with ledger.connect(write=True) as conn:
        if ledger.get(conn, KEY) is not None:
            return False
        ledger.put(conn, KEY, state)
    return True
