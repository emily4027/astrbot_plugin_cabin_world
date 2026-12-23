"""小鎮執行層：把 town.py 的純函式接到帳本 kv，重開機不重排、不重複。

不 import astrbot、不呼叫模型。狀態存在帳本 kv：
- town_state：{day, plans, npc_events, known, seen}，今天的行程、NPC 之間的事、小屋主人知道的事、已出現過的 key
- town_bonds：交情分數
- town_prev：{day, npc_events, known}，換日前的那一天（給「昨天」的見聞與結算用）
"""

from datetime import date, timedelta
from .local_time import local_time
import time

from . import town
from .economy import JOBS
from .zh import same

DEFAULT_KEYWORDS = ("GPT娘", "Gemini娘", "Claude娘", "鄰居", "鎮上", "小鎮", "客人", "店裡")
# 只講名字（「GPT他們現在在幹嘛」）時，句子裡要同時有這些把她當人講的詞才算問鄰居
PERSON_CUES = ("她們", "他們", "在幹嘛", "在幹麻", "在做什麼", "在哪", "去哪", "串門")
STATE, BONDS, PREV = "town_state", "town_bonds", "town_prev"
KEEP_TODAY, KEEP_YESTERDAY = 3, 2  # 聊天附的見聞：每位鄰居今天、昨天各最多帶最近幾件
WITNESS_WINDOW = 60  # 分鐘：在場看到，只算最近這麼久開始的事


def weather_code(raw):
    """生活快照的 weather（dict 或字串或 None）轉成 rain／cloudy／sunny，沒有就 None。"""
    if not raw:
        return None
    word = raw.get("word", "") if isinstance(raw, dict) else str(raw)
    precip = raw.get("precip", 0) if isinstance(raw, dict) else 0
    word = str(word or "")
    if "雨" in word or "雷" in word or (isinstance(precip, (int, float)) and precip > 0):
        return "rain"
    if "雲" in word or "陰" in word:
        return "cloudy"
    return "sunny" if word or isinstance(raw, dict) else None


def locate(life):
    """她現在的 (地點代碼, 活動)。life 為空時當作在家。"""
    life = life or {}
    use = life.get("use")
    asleep = life.get("asleep")
    if not isinstance(asleep, bool):
        asleep = life.get("doing") == "睡覺"
    if use == "countdown" or life.get("object") == "xj_beach":  # 生活資料把海邊算在家裡，小鎮有自己的海灘
        place, act = "beach", "work" if use in JOBS else use or "idle"
    elif use in JOBS:
        place, act = JOBS[use][0], "work"
    else:
        place = life.get("place")
        place = "xjhome" if place in (None, "", "home") else place
        act = use or "idle"
    return place, "sleep" if asleep else act


def _squeeze(text):
    return same("".join(str(text).split()).lower())


def matches(text, keywords=None, names=()):
    """去空白、不分大小寫與繁簡後比對關鍵字。單獨的「GPT」「Claude」不在預設詞裡，不會觸發；
    names（鄰居名字）要跟 PERSON_CUES 同句才觸發。"""
    if not isinstance(text, str):
        return False
    squeezed = _squeeze(text)
    words = [_squeeze(w) for w in (keywords or DEFAULT_KEYWORDS)]
    if any(w and w in squeezed for w in words):
        return True
    short = [_squeeze(n).removesuffix("娘") for n in names]
    return any(n and n in squeezed for n in short) and any(_squeeze(c) in squeezed for c in PERSON_CUES)


def _local(now):
    moment = local_time(now)
    return moment.date().isoformat(), f"{moment.hour:02d}:{moment.minute:02d}"


def _yesterday(day):
    return (date.fromisoformat(day) - timedelta(days=1)).isoformat()


def _when(event_day, hhmm, day):
    """見聞發生的時間，寫成「昨天晚上 18:00」；聊天常問「昨晚」，只寫 18:00 模型對不起來。"""
    days = (date.fromisoformat(day) - date.fromisoformat(event_day)).days
    hour = int(hhmm[:2])
    part = "凌晨" if hour < 5 else "早上" if hour < 12 else "中午" if hour < 13 else "下午" if hour < 18 else "晚上"
    return f"{({0: '今天', 1: '昨天', 2: '前天'}.get(days, event_day))}{part} {hhmm}"


def _dated(cast, event, day):
    """見聞加上時間地點。轉述先寫事情發生的時間，再寫什麼時候聽說的。"""
    text = event["text"].rstrip("。")
    spot = event.get("at") if event.get("heard") else event["place"]  # 0.9.0 以前的轉述沒記在哪聽到，就不寫
    here = _when(*_met(event), day) + (f" 在{cast['places'].get(spot, '鎮上')}" if spot else "")
    if not event.get("heard"):
        return f"{here}，{text}"
    source = str(event.get("from") or "").split("|")  # 事件 key 開頭是「日期|時間|」
    try:
        return f"{_when(source[0], source[1], day)} 的事（{here}聽說的）：{text}"
    except (ValueError, IndexError):
        return f"{here} 聽說：{text}"


def _met(event):
    """她實際碰到這件事的 (日期, 時間)；舊存檔沒記 met 就用事件時間。"""
    return event["day"], event.get("met") or event["t"]


def _telling(events):
    """依時間排好；同一件事只留一次：親眼看到的優先，否則留最後聽說的那次。"""
    best = {}
    for event in sorted(events, key=lambda e: (not e.get("heard"), *_met(e))):
        best[event.get("from") or event["key"]] = event
    return sorted(best.values(), key=_met)


def _newest(events, day):
    """昨天、今天各留最近幾件，免得昨天的被今天擠光。回傳 (留下的, 有沒有刪掉)。"""
    old, new = [e for e in events if e["day"] != day], [e for e in events if e["day"] == day]
    kept = old[-KEEP_YESTERDAY:] + new[-KEEP_TODAY:]
    return kept, len(kept) < len(events)


def _line(event):
    return ("聽說" if event.get("heard") else "") + event["text"]


class TownRuntime:
    def __init__(self, ledger, cast):
        self.ledger = ledger
        self.cast = cast

    # ---------- 狀態 ----------

    def _ensure(self, conn, now, weather=None):
        """確保今天已排程（換日時結算昨天的交情），回傳今天的 state。"""
        day, _ = _local(now)
        state = self.ledger.get(conn, STATE, None)
        if isinstance(state, dict) and state.get("day") == day:
            return state
        bonds = self.ledger.get(conn, BONDS, None) or town.initial_bonds(self.cast)
        old_day = state.get("day") if isinstance(state, dict) else None
        seen = []
        if old_day:
            merged = {}
            for event in list(state.get("npc_events", [])) + [e for e in state.get("known", []) if not e.get("heard")]:
                merged.setdefault(event["key"], event)
            bonds = town.update_bonds(bonds, list(merged.values()), self.cast)
            self.ledger.put(conn, PREV, {"day": old_day, "npc_events": state.get("npc_events", []),
                                         "known": state.get("known", [])})
            seen = [key for key in state.get("seen", []) if old_day in key or day in key]
        plans = town.plan_day(self.cast, day, weather, bonds)
        state = {"day": day, "plans": plans, "npc_events": town.npc_events(self.cast, plans, day, bonds),
                 "known": [], "seen": seen}
        self.ledger.put(conn, STATE, state)
        self.ledger.put(conn, BONDS, bonds)
        return state

    def _known_of(self, conn, day):
        for key in (STATE, PREV):
            data = self.ledger.get(conn, key, None)
            if isinstance(data, dict) and data.get("day") == day:
                return data.get("known", [])
        return []

    # ---------- 每分鐘 ----------

    def tick(self, now, life):
        """換日排程；有生活快照就處理她遇到的人、轉述與在場看到。回傳這輪新加的事件。"""
        day, hhmm = _local(now)
        with self.ledger.connect(write=True) as conn:
            state = self._ensure(conn, now, weather_code((life or {}).get("weather")))
            if not life:
                return []
            place, act = locate(life)
            seen, known, new = set(state["seen"]), state["known"], []
            now_min = town._mins(hhmm)
            dirty = self._host_visit(state, place, act, hhmm)
            shift = state.get("shift")  # 0.8.0：記這班從幾點開始，客人事件排在這班裡
            if act == "work" and place in town.SHIFT_KINDS:
                if not (isinstance(shift, dict) and shift.get("place") == place and isinstance(shift.get("since"), str)):
                    shift = state["shift"] = {"place": place, "since": hhmm}
                    dirty = True
            elif shift is not None:
                state.pop("shift", None)
                shift, dirty = None, True

            def add(event):
                # t 是鄰居那段行程的起點、轉述的 place 是原事件的地點；另記她實際碰到的時間地點給聊天用
                event = dict(event, met=hhmm, at=place)
                known.append(event)
                seen.add(event["key"])
                new.append(event)

            witness = []
            if act != "sleep" and place in self.cast["places"]:
                witness = [event for event in state["npc_events"]
                           if event["place"] == place and event["key"] not in seen
                           and now_min - WITNESS_WINDOW <= town._mins(event["t"]) <= now_min]
            # 0.7.0：這輪會親眼看到的事不拿來轉述，免得同一件事同時記成聽說和看到
            no_gossip = {event["key"] for event in witness}
            for event in town.meet(self.cast, state["plans"], day, hhmm, place, act, seen,
                                   shift["since"] if shift else None):
                add(event)
                for nid in event["who"]:
                    marker = f"gossipday|{day}|{nid}"
                    if marker in seen:
                        continue
                    yesterday = self.ledger.get(conn, PREV, {})
                    yesterday = yesterday.get("npc_events", []) if yesterday.get("day") == _yesterday(day) else []
                    told = town.gossip(self.cast, state["npc_events"], yesterday, nid, seen | no_gossip, day, hhmm)
                    if told:
                        add(told)
                        seen.add(marker)
            for event in witness:
                if event["key"] not in seen:
                    add(dict(event, witness=True))
            if new or dirty:
                state["seen"] = sorted(seen)
                self.ledger.put(conn, STATE, state)
            return new

    def _host_visit(self, state, place, act, hhmm):
        """0.7.0 串門子：她在鄰居家時主人被留在家招待，主人在這段時間排在別處的事件作廢
        （不轉述、不目擊、不算交情）。回傳 state 有沒有改。"""
        host = town.host_of(self.cast, place, act)
        away = [host] if host else town.party_guests(self.cast, state["plans"], hhmm, place, act)  # 被留住的鄰居
        host = host or (town.PARTY if away else None)
        guest = state.get("guest")
        if not host:
            if guest is None:
                return False
            state.pop("guest", None)
            return True
        dirty = False
        if not (isinstance(guest, dict) and guest.get("host") == host and isinstance(guest.get("since"), str)):
            guest = state["guest"] = {"host": host, "since": hhmm}
            dirty = True
        since, now_min = town._mins(guest["since"]), town._mins(hhmm)
        keep = [event for event in state["npc_events"]
                if not (set(away) & set(event["who"]) and event["place"] != place
                        and since <= town._mins(event["t"]) <= now_min)]
        if len(keep) != len(state["npc_events"]):
            state["npc_events"] = keep
            dirty = True
        return dirty

    # ---------- 讀取 ----------

    def public(self, now, her_place, her_act=None):
        """公開近況頁用：只有角色 id、地點代碼、活動代碼；時間往下取整到 15 分。"""
        _, hhmm = _local(now)
        minutes = town._mins(hhmm) // 15 * 15
        with self.ledger.connect(write=True) as conn:
            state = self._ensure(conn, now)
        return town.public_town(self.cast, state["plans"], town._hhmm(minutes), her_place, her_act)

    def peek(self, now, her_place, her_act=None):
        """同 public()，但只讀：今天還沒排好就回 None，不替每分鐘的更新換日排程（/鎮上 用）。"""
        day, hhmm = _local(now)
        with self.ledger.connect() as conn:
            state = self.ledger.get(conn, STATE, None)
        if not isinstance(state, dict) or state.get("day") != day:
            return None
        minutes = town._mins(hhmm) // 15 * 15
        return town.public_town(self.cast, state["plans"], town._hhmm(minutes), her_place, her_act)

    def plan_digest(self, now=None):
        day, _ = _local(time.time() if now is None else now)
        with self.ledger.connect() as conn:
            known = self._known_of(conn, _yesterday(day))[-2:]
        if not known:
            return ""
        return "【鎮上見聞】昨天：" + "；".join(_line(e) for e in known) + "（只寫你看到或聽說的，沒寫的就不知道）"

    def chat_context(self, now):
        """附給聊天模型的見聞：每位鄰居一行，寫這兩天看到或聽說的時間、地點、事情，再寫明其他時間不知道。
        只列事件、把「不知道」留給模型自己推，小模型會拿名冊的個性和打工地點去編（12/22 試問 14 次只有 1 次老實說）。"""
        day, hhmm = _local(now)
        owner = self.cast["fish_name"]
        with self.ledger.connect() as conn:
            events = _telling([*self._known_of(conn, _yesterday(day)), *self._known_of(conn, day)])
        parts = [town.roster_text(self.cast), f"現在是今天 {hhmm}。這兩天{owner}看到或聽說她們的紀錄："]
        for npc in self.cast["npcs"]:
            about = [e for e in events if npc["id"] in e["who"] or (e.get("heard") and npc["name"] in e["text"])]
            kept, more = _newest(about, day)
            rows = "；".join(_dated(self.cast, e, day) for e in kept) + ("；還有幾件小事沒列出來" if more else "")
            if not about:
                rest = "昨天和今天都沒看到，也沒聽人提起"
            elif about[-1]["day"] != day:
                rest = "今天還沒看到，也沒聽人提起"
            else:
                rest = "之後沒再看到，也沒聽人提起"
            parts.append(f"{npc['name']}：{rows + '。' if rows else ''}{rest}；其他時間她在做什麼，{owner}不知道。")
        others, _ = _newest([e for e in events if not e["who"]], day)
        if others:
            parts.append("其他人：" + "；".join(_dated(self.cast, e, day) for e in others))
        parts.append("被問到上面沒寫的時間或事情，就直接說沒看到、不知道；不可以猜，也不可以用她們的個性或打工地點推測。")
        return "\n".join(parts)
