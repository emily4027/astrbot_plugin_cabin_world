"""小魚和窗邊花的主狀態。生活插件的 fish.py／plant.py 供獨立運作時退回。"""

from datetime import date, datetime, timedelta
from math import isfinite

from .ledger import day_key

DEFAULT_NAME = "泡泡"
HUNGER_PER_HOUR = 2.0
STAGES = ("幼苗", "長葉", "花苞", "開花")
DRY_PER_HOUR = 1.5

_KEYS = {"fish": "pet_fish", "plant": "window_plant"}
_RATE_KEY = "pet_fish_hunger_per_hour"


def _midnight(t, offset):
    day = datetime.fromtimestamp(t).date() + timedelta(days=offset)
    return datetime.combine(day, datetime.min.time()).timestamp()


def _hunger_rate(value):
    if type(value) in (int, float):
        try:
            if isfinite(value):
                return value
        except OverflowError:
            pass
    return HUNGER_PER_HOUR


def fish_new(now):
    return dict(name="", born=now, satiety=80.0, size_cm=3.0, fed_at=None, last_t=now, named_by="")


def fish_advance(state, now, hunger_per_hour=HUNGER_PER_HOUR):
    """以每個當地午夜的飽足結算前一天，讀取時也可估算而不落盤。"""
    last = state["last_t"]
    if now <= last:
        return state.copy()
    rate = max(0, _hunger_rate(hunger_per_hour))
    satiety = state["satiety"]
    size = state["size_cm"]
    boundary = _midnight(last, 1)
    while boundary <= now and size < 15 and satiety - (boundary - last) * rate / 3600 >= 50:
        size = min(15, round(size + 0.2, 1))
        boundary = _midnight(boundary, 1)
    return dict(state, satiety=max(0.0, satiety - (now - last) * rate / 3600), size_cm=size, last_t=now)


def fish_feed(state, now):
    return dict(state, satiety=min(100.0, state["satiety"] + 60), fed_at=now)


def _last_fed_text(fed_at, date):
    if fed_at is None:
        return "還沒餵過"
    fed = datetime.fromtimestamp(fed_at)
    days = (date - fed.date()).days
    if days <= 0:
        part = ("凌晨", "早上", "下午", "晚上")[fed.hour // 6]
        return "今天" + part
    if days <= 2:
        return ("昨天", "兩天前")[days - 1]
    return f"{days} 天前"


def fish_status(state, now, hunger_per_hour=HUNGER_PER_HOUR):
    current = fish_advance(state, now, hunger_per_hour)
    today = datetime.fromtimestamp(now).date()
    age = (today - datetime.fromtimestamp(current["born"]).date()).days
    return dict(name=current["name"], age_days=max(0, age), size_cm=current["size_cm"], satiety=current["satiety"],
                hungry=current["satiety"] < 30, fed_at=current["fed_at"],
                last_fed_text=_last_fed_text(current["fed_at"], today), born=current["born"],
                named_by=current.get("named_by", ""), name_note=current.get("name_note", ""))


def plant_new(now):
    return dict(moisture=70, stage=0, dry_since=None, planted_at=now,
                withered=False, t=now, dried_today=False)


def plant_advance(state, now):
    if state is None:
        return plant_new(now)
    stamp = state["t"]
    now = max(stamp, now)
    dry_since = state["dry_since"]
    runs_out = stamp + state["moisture"] * 3600 / DRY_PER_HOUR
    if dry_since is None and runs_out <= now:
        dry_since = runs_out
    growth_end = min(now, dry_since) if dry_since is not None else now
    days = (date.fromisoformat(day_key(growth_end)) - date.fromisoformat(day_key(stamp))).days
    growth = max(0, days - int(state["dried_today"]))
    moisture = 0 if dry_since is not None else state["moisture"] - (now - stamp) * DRY_PER_HOUR / 3600
    return dict(state, moisture=moisture, stage=min(3, state["stage"] + growth),
                dry_since=dry_since, withered=dry_since is not None and now - dry_since >= 48 * 3600,
                t=now, dried_today=(dry_since is not None
                                    or state["dried_today"] and day_key(stamp) == day_key(now)))


def plant_water(state, now):
    current = plant_advance(state, now)
    if current["withered"]:
        return plant_new(now), "枯掉的花換了新苗"
    return dict(current, moisture=min(100, current["moisture"] + 60), dry_since=None), "澆了窗邊的花"


def plant_status(state, now):
    current = plant_advance(state, now)
    return dict(moisture=current["moisture"], stage=current["stage"],
                stage_name=STAGES[current["stage"]], withered=current["withered"],
                thirsty=current["moisture"] < 40, name=current.get("name", ""),
                name_note=current.get("name_note", ""), named_at=current.get("named_at"),
                named_by=current.get("named_by", ""),
                planted_at=current.get("planted_at"))


def read(ledger, kind):
    with ledger.connect() as conn:
        return ledger.get(conn, _KEYS[kind])


def _validate_time(now):
    if type(now) not in (int, float):
        raise ValueError("寵物時間格式錯誤")
    datetime.fromtimestamp(now)


def import_states(ledger, fish_state, plant_state):
    """兩筆舊資料一起提交；已存在的鍵原樣保留。"""
    written = False
    missing = object()
    with ledger.connect(write=True) as conn:
        for kind, state in (("fish", fish_state), ("plant", plant_state)):
            key = _KEYS[kind]
            if state is None or ledger.get(conn, key, missing) is not missing:
                continue
            if not isinstance(state, dict):
                raise ValueError("舊寵物狀態格式錯誤")
            if kind == "fish":
                fish_status(state, state["last_t"])
                if not isfinite(state["size_cm"]):
                    raise ValueError("小魚身長格式錯誤")
            else:
                plant_status(state, state["t"])
            ledger.put(conn, key, state)
            written = True
    return written


def update_fish(ledger, now, hunger_per_hour, *, feed=False, create=True):
    _validate_time(now)
    with ledger.connect(write=True) as conn:
        saved = ledger.get(conn, _KEYS["fish"])
        if saved is None and not create:
            return None
        current = fish_advance(fish_new(now) if saved is None else saved, now, hunger_per_hour)
        if feed:
            current = fish_feed(current, now)
        if current != saved:
            ledger.put(conn, _KEYS["fish"], current)
        # 寵物魚的狀態直接讀帳本，沿用生活最近交來的飽足消耗速率。
        rate = _hunger_rate(hunger_per_hour)
        if rate != ledger.get(conn, _RATE_KEY, HUNGER_PER_HOUR):
            ledger.put(conn, _RATE_KEY, rate)
        return current


def update_plant(ledger, now, *, water=False):
    _validate_time(now)
    with ledger.connect(write=True) as conn:
        saved = ledger.get(conn, _KEYS["plant"])
        current, description = plant_water(saved, now) if water else (plant_advance(saved, now), None)
        if current != saved:
            ledger.put(conn, _KEYS["plant"], current)
        return description if water else current


AUTO = "auto"  # 內建規則幫忙取的預設名字


def save_name(ledger, kind, *, name=None, name_note=None, named_by=None, named_at=None,
              expected_born=None, expected_name=None):
    """模型回覆期間可能換了新苗或已有人取名，只更新原本那一筆。"""
    changes = {key: value for key, value in dict(name=name, name_note=name_note, named_by=named_by,
                                                  named_at=named_at).items() if value is not None}
    if any(not isinstance(changes[key], str) for key in ("name", "name_note", "named_by") if key in changes):
        raise ValueError("寵物名字資料格式錯誤")
    if named_at is not None:
        _validate_time(named_at)
    if name == "" or (name is None and name_note is None):
        return False
    with ledger.connect(write=True) as conn:
        key = _KEYS[kind]
        state = ledger.get(conn, key)
        if not state:
            return False
        born = state.get("born" if kind == "fish" else "planted_at")
        if expected_born is not None and born != expected_born:
            return False
        if name is not None:
            if state.get("name") and (state.get("named_by") != AUTO or named_by == AUTO):
                return False  # 內建規則取的預設名字，別人可以改一次
            changes.setdefault("named_by", "")
        elif not state.get("name") or "name_note" in state or (
                expected_name is not None and state.get("name") != expected_name):
            return False
        ledger.put(conn, key, dict(state, **changes))
        return True


def read_fish_status(ledger, now, hunger_per_hour):
    _validate_time(now)
    with ledger.connect() as conn:
        state = ledger.get(conn, _KEYS["fish"])
        if hunger_per_hour is None:
            hunger_per_hour = ledger.get(conn, _RATE_KEY, HUNGER_PER_HOUR)
    return fish_status(state, now, hunger_per_hour) if state and state.get("name") else {}


def read_plant_status(ledger, now):
    _validate_time(now)
    return plant_status(read(ledger, "plant"), now)
