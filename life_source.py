"""生活來源：小屋世界要知道「她現在在做什麼」，三種來源（設定 life_source_mode）。

- builtin：內建作息表＋隨機活動，不花錢；用 sha256(日期) 當種子，同一天結果固定。
- llm：每天第一次需要時請設定的模型排一次全天行程，驗證過才存檔；失敗退回 builtin。
- plugin：其他插件提供 `life-source` 服務；拿不到退回舊的同步方法，再不行就回空狀態（不退回 builtin，
  免得登記假打工、發薪、自動採買或送假事件）。

這個檔不 import astrbot，方便離線測試；服務、模型、已註冊插件都由 main.py 傳進來。
"""

import asyncio
from dataclasses import dataclass, field
from .local_time import local_time
from hashlib import sha256
import json
from pathlib import Path
import random
import re

from .economy import JOBS, STALL
from .public import ACTIVITIES
from .home_place import HomePlace, write_json

HOME = "xjhome"  # 小屋世界內部的「在家」地點代碼；來源給 home 一律換成這個
TIME_RE = re.compile(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]")
SERVICE = "life-source"
from astrbot.api import logger as log  # 插件市場規定只能從 astrbot.api 匯入（離線測試由 tests/conftest.py 提供假模組）

# 排行程時允許的活動代碼：基本活動＋打工＋睡覺（家具專屬活動要看有沒有那件家具，交給別的來源）
BASE_USES = {"idle", "nap", "meal", "fish", "feed_fish", "water_plant", "shower", "soak", "read_comic",
             "practice_song", "diary", "walk", "swim", "watch_fish", "play_game", "garden_water", "watch_sea"}
OUTDOORS = {"walk", "fish", "swim", "watch_sea", "garden_water", "job_fishing", STALL}
PLAN_USES = BASE_USES | set(JOBS) | {"sleep"}
OUT_PLACE = {"walk": "park", "fish": "park", "swim": "pool"}  # 其餘一律在家
DEFAULT_POOL = ["idle", "read_comic", "practice_song", "diary", "watch_fish", "play_game", "walk",
                "fish", "water_plant", "feed_fish", "watch_sea", "job_shop", "job_arcade", "job_onsen", "job_stall"]
SHIFT_STARTS = (540, 780, 900)  # 最早幾分開始上班：上午、午後、下午
SEA = "xj_beach"  # 海灘：地點仍算在家，靠 object 分辨（見 town_runtime.locate）
SEA_FISH_CHANCE = 30  # ％：釣魚的時段去海邊釣，其餘在公園碼頭
STALL_CHANCE = 30  # ％：這天去海邊擺攤（一週最多幾次看 economy）
MOODS = {"sleep": ["睡著"], "meal": ["滿足", "開心"], "idle": ["放空", "悠閒"], "nap": ["慵懶"],
         "fish": ["期待", "悠閒"], "walk": ["輕鬆", "開心"], "swim": ["清爽"], "shower": ["清爽"],
         "soak": ["放鬆"], "practice_song": ["投入", "開心"], "diary": ["平靜"], "read_comic": ["入迷", "開心"]}


def minutes(clock):
    hours, mins = clock.split(":")
    return int(hours) * 60 + int(mins)


def clock_text(total):
    total %= 1440
    return f"{total // 60:02d}:{total % 60:02d}"


def valid_clock(value):
    return isinstance(value, str) and bool(TIME_RE.fullmatch(value))


def rng_for(day, salt=""):
    return random.Random(int.from_bytes(sha256(f"{day}|{salt}".encode()).digest()[:8], "big"))


def place_for(use):
    if use in JOBS:
        return JOBS[use][0]
    return OUT_PLACE.get(use, HOME)


def sea_fishing(day, clock):
    """這天這個時間開始的釣魚是不是去海邊。只看日期與開始時間，不動排行程的抽籤。"""
    return int.from_bytes(sha256(f"{day}|{clock}|fish_spot".encode()).digest()[:8], "big") % 100 < SEA_FISH_CHANCE


def make_item(start, end, use, day=""):
    """start、end 是分鐘數（end 可為 1440）。有給 day 時，釣魚有時改去海邊；沒給就在公園。"""
    job = JOBS.get(use)
    sea = use == "watch_sea" or (use == "fish" and bool(day) and sea_fishing(day, clock_text(start)))
    return dict(start=clock_text(start), end=clock_text(end), use=use, place=HOME if sea else place_for(use),
                object=job[1] if job else SEA if sea else "", label="睡覺" if use == "sleep" else ACTIVITIES.get(use, "在家發呆"))


def _awake_spans(wake, sleep):
    """一天（0～1440 分鐘）裡醒著的區間。睡眠是從 sleep 到 wake 的環狀區間。"""
    if sleep > wake:
        return [(wake, sleep)], [(0, wake), (sleep, 1440)]
    return [(0, sleep), (wake, 1440)], [(sleep, wake)]


def _clock_setting(value, default):
    return value if valid_clock(value) else default


def day_blocks(rng, wake, sleep, pick, shifts=()):
    """排一天，大肥魚的內建作息和鎮上鄰居共用。回傳依時間排好的 [(開始, 結束, 做什麼)]，單位分鐘。

    睡覺（"sleep"）和三餐（"meal"）固定；shifts 是 [(最早幾分, 做什麼)]，每班 60～120 分鐘、20:00 前下班；
    其餘醒著的時間切成 45～120 分鐘，每段問 pick(開始, 前一件事)。
    """
    awake, asleep = _awake_spans(wake, sleep)
    items = [(start, end, "sleep") for start, end in asleep if end > start]
    meals = [(wake + 15, wake + 45), (720, 760), (1110, 1150)]
    fixed = []
    for a, b in meals:  # 起得晚時起床餐會撞到午餐、晚餐：只留先吃的那餐
        if any(s <= a and b <= e for s, e in awake) and all(b <= lo or a >= hi for lo, hi in fixed):
            fixed.append((a, b))
    items += [(a, b, "meal") for a, b in fixed]
    waiting = sorted(shifts, key=lambda row: row[0])
    for start, end in awake:
        cursor, gaps = start, []
        for a, b in sorted(row for row in fixed if start <= row[0] and row[1] <= end):
            gaps.append((cursor, a))
            cursor = b
        gaps.append((cursor, end))
        previous = ""
        for a, b in gaps:
            while b - a >= 15:
                length = min(b - a, rng.randrange(45, 121, 15))
                if b - a - length < 30:  # 剩的太短就併進這一段
                    length = b - a
                if waiting and waiting[0][0] <= a and a + 60 <= min(b, 1200):
                    use, length = waiting.pop(0)[1], min(max(length, 60), 120, b - a, 1200 - a)
                    if 0 < b - a - length < 30:  # 下班後別留一小段空檔
                        length = b - a if b - a <= 120 and b <= 1200 else max(60, b - a - 30)
                else:
                    use = pick(a, previous)
                items.append((a, a + length, use))
                previous = use
                a += length
            if b > a:
                items.append((a, b, pick(a, previous)))
    return sorted(row for row in items if row[1] > row[0])


def builtin_plan(day, wake="07:30", sleep="23:30", pool=None, job_chance=50, shifts=1):
    """內建行程。job_chance：今天有沒有打工（％）；shifts：有的話排幾班。擺攤另外算，不佔打工。"""
    wake_m = minutes(_clock_setting(wake, "07:30"))
    sleep_m = minutes(_clock_setting(sleep, "23:30"))
    if wake_m == sleep_m:
        wake_m, sleep_m = 450, 1410
    pool = [use for use in (pool or DEFAULT_POOL) if use in PLAN_USES and use != "sleep"] or ["idle"]
    jobs = [use for use in pool if use in JOBS and use != STALL]
    free_pool = [use for use in pool if use not in JOBS] or ["idle"]
    rng = rng_for(day, "builtin")
    work = []
    if jobs and rng.randrange(100) < job_chance:
        work = [(start, rng.choice(jobs)) for start in rng.sample(SHIFT_STARTS, min(shifts, len(SHIFT_STARTS)))]
    if STALL in pool and job_chance > 0 and rng.randrange(100) < STALL_CHANCE:
        work.append((rng.choice(SHIFT_STARTS), STALL))

    def pick(_start, previous):
        return rng.choice([use for use in free_pool if use != previous] or free_pool)

    return dict(day=day, source="builtin",
                items=[make_item(*row, day) for row in day_blocks(rng, wake_m, sleep_m, pick, work)])


def entry_at(plan, now):
    """行程裡涵蓋 now 的那一格；沒有回 None。"""
    local = local_time(now)
    if plan.get("day") != local.date().isoformat():
        return None
    current = local.hour * 60 + local.minute
    for row in plan.get("items") or []:
        if not (isinstance(row, dict) and valid_clock(row.get("start")) and valid_clock(row.get("end"))):
            continue
        start, end = minutes(row["start"]), minutes(row["end"]) or 1440
        if start <= current < end:
            return row
    return None


def state_from_plan(plan, now):
    """用行程算出「現在」的四欄（加選填）。沒有涵蓋的時段當在家發呆。"""
    row = entry_at(plan, now) or {}
    use = row.get("use") or "idle"
    day, start = plan.get("day", ""), row.get("start", "")
    mood = rng_for(f"{day}|{start}|{use}", "mood").choice(MOODS.get(use, ["悠閒", "平靜", "開心"]))
    return dict(activity=use, place=row.get("place") or place_for(use), mood=mood, note="",
                asleep=use == "sleep", label=row.get("label") or ACTIVITIES.get(use, ""), t=now,
                object=row.get("object") or "")


def snapshot_from_source(raw):
    """四欄（來源服務／內建）→ 小屋世界內部的 life 快照（use、doing、asleep、t…）。
    沒有 activity 回 None（activity 空字串但有 label 也收，例：剛開機還沒排行程）。
    選填欄位有給就原樣帶過去；asleep 沒給就不放，讓呼叫端比對文字。"""
    if not isinstance(raw, dict) or not isinstance(raw.get("activity"), str):
        return None
    if not raw["activity"] and not (isinstance(raw.get("label"), str) and raw["label"]):
        return None
    snap = {key: value for key, value in raw.items() if key not in {"activity", "label"}}
    snap["use"] = raw["activity"]
    label = raw.get("label")
    snap["doing"] = label if isinstance(label, str) and label else ACTIVITIES.get(raw["activity"], "")
    snap["label"] = snap["doing"]
    if "place" in snap:
        snap["place"] = HOME if snap["place"] in ("home", "", None) else snap["place"]
    if "asleep" in snap and not isinstance(snap["asleep"], bool):
        del snap["asleep"]
    if "t" in snap and type(snap["t"]) not in (int, float):
        del snap["t"]
    return snap


def clean_plan(raw, day):
    """服務／舊方法回來的行程：只收 dict，日期對得上才用，否則回 {}。"""
    return raw if isinstance(raw, dict) and raw.get("day") == day and isinstance(raw.get("items"), list) else {}


# ---- llm 排行程 ----------------------------------------------------------------

def llm_prompt(day, wake, sleep, pool):
    uses = "、".join(f"{use}（{ACTIVITIES.get(use, '睡覺')}）" for use in sorted(PLAN_USES - {"sleep"}))
    return (f"請為一個住在小屋裡的角色排 {day} 一整天的行程。起床約 {wake}、睡覺約 {sleep}，睡覺時段用 sleep。"
            f"可用活動代碼：{uses}、sleep。要有三餐（meal）、有休息，打工（job_ 開頭）一天最多一班、60～120 分鐘；job_stall 擺攤另外算。"
            f"只回傳 JSON 陣列，不要其他文字，每格格式 "
            f'{{"start":"HH:MM","end":"HH:MM","activity":"代碼"}}，時間 24 小時制、依序、不重疊，'
            f"最後一格可到 00:00 代表午夜。偏好的活動：{'、'.join(pool)}。")


def parse_llm_plan(text, day):
    """嚴格驗證模型回的行程，只允許已知活動代碼與 HH:MM；任何一格不對整份不收。回傳 plan 或拋 ValueError。"""
    if not isinstance(text, str):
        raise ValueError("回覆不是文字")
    match = re.search(r"\[.*\]", text, re.S)
    if not match:
        raise ValueError("找不到 JSON 陣列")
    rows = json.loads(match.group(0))
    if not isinstance(rows, list) or not 3 <= len(rows) <= 48:
        raise ValueError("行程格數不合理")
    items, last, jobs = [], 0, 0
    for row in rows:
        if not isinstance(row, dict) or row.keys() - {"start", "end", "activity", "use", "label", "place", "object"}:
            raise ValueError("格式錯誤")
        use = row.get("activity", row.get("use"))
        if use not in PLAN_USES or not valid_clock(row.get("start")) or not valid_clock(row.get("end")):
            raise ValueError("活動代碼或時間格式錯誤")
        start, end = minutes(row["start"]), minutes(row["end"]) or 1440
        if start < last or end <= start:
            raise ValueError("時間順序錯誤或重疊")
        jobs += use in JOBS and use != STALL
        last = end
        items.append((start, end, use))
    if jobs > 1:
        raise ValueError("打工超過一班")
    return dict(day=day, source="llm", items=[make_item(*row, day) for row in items])


# ---- 整合 ------------------------------------------------------------------------

@dataclass
class LifeResult:
    life: dict = field(default_factory=dict)  # 小屋世界內部快照（use、doing、asleep、t…）
    plan: dict = field(default_factory=dict)  # 今天的行程（world.tick 吃的格式）
    path: str = "builtin"                     # builtin／llm／service／legacy
    mood: str = ""
    note: str = ""


def _unavailable_error():
    try:
        from astrbot.core.star.plugin_service import ServiceUnavailableError

        return ServiceUnavailableError
    except Exception:  # 舊版 AstrBot、離線測試
        return RuntimeError


class LifeSourceHub:
    """依設定取得生活狀態。cfg(key, default)＝設定；require(plugin_id, name)＝取服務（拿不到回 None）；
    get_star(資料夾名)＝舊式取已註冊插件實例；ask(provider_id, prompt)＝請模型回文字。"""

    def __init__(self, cfg, directory, *, require=None, get_star=None, ask=None):
        self.cfg, self.directory = cfg, Path(directory)
        self.home = HomePlace(cfg, self.directory)
        self._require, self._get_star, self._ask = require, get_star, ask
        self._handle = self._handle_id = None
        self._lock = asyncio.Lock()
        self._llm_tried = float("-inf")
        self._warned = set()
        self._cache_plan = {}
        self.finish = lambda plan: plan  # main 接上：替內建／llm 行程補上澆花、餵魚、串門子（autolife.add_chores）
        self.work = ("", 1, 0, True)  # main 接上：（哪一天, 排幾班, 想打工的程度 0～2, 能不能擺攤）
        self.last_path = ""

    # -- 小工具
    def _warn_once(self, key, message):
        if key not in self._warned:
            self._warned.add(key)
            log.warning(f"[cabin_world] {message}")

    @staticmethod
    def _read(star, method, *args):
        try:
            value = getattr(star, method, None)
            return value(*args) if callable(value) else None
        except Exception as exc:
            log.warning(f"[cabin_world] 讀取 {method} 失敗（{type(exc).__name__}）")
            return None

    def _settings(self):
        pool = self.cfg("builtin_activities", None)
        pool = [str(use) for use in pool] if isinstance(pool, list) and pool else DEFAULT_POOL
        chance = self.cfg("builtin_job_chance", 50)
        return (_clock_setting(self.cfg("builtin_wake", "07:30"), "07:30"),
                _clock_setting(self.cfg("builtin_sleep", "23:30"), "23:30"), pool,
                chance if type(chance) is int and 0 <= chance <= 100 else 50)

    # -- builtin
    def builtin_plan(self, day):
        wake, sleep, pool, chance = self._settings()
        shifts, eager, stall = self.work[1:] if self.work[0] == day else (1, 0, True)
        if not stall:  # 這週擺滿了：不然會站在攤子前卻沒收入
            pool = [use for use in pool if use != STALL] or ["idle"]
        if chance and eager:  # 還有想買的東西：比平常更常去打工（設定填 0 就是不打工）
            chance = 100 if eager > 1 else max(chance, 80)
        key = (day, wake, sleep, tuple(pool), chance, shifts)
        if self._cache_plan.get("key") != key:
            self._cache_plan = dict(key=key, plan=self.finish(builtin_plan(day, wake, sleep, pool, chance, shifts)))
        return self._cache_plan["plan"]

    def from_builtin(self, now, plan=None, path="builtin"):
        day = local_time(now).date().isoformat()
        plan = self.finish(plan) if plan else self.builtin_plan(day)
        weather = self.home.weather(now)
        if self.home.place:
            row = entry_at(plan, now)
            if (row and row["use"] in OUTDOORS and not row.get("festival")
                    and self.home.indoors(day, row, weather)):
                indoor = make_item(minutes(row["start"]), minutes(row["end"]), "read_comic")
                plan = dict(plan, items=[indoor if item is row else item for item in plan["items"]])
        state = state_from_plan(plan, now)
        if weather:
            state["weather"] = weather
        # 給 world.tick 的行程：買賣決定由 main 每天醒來交給 autolife.decide，不走 world 的備援規則
        return LifeResult(snapshot_from_source(state), dict(plan, source="auto"), path,
                          state["mood"], state["note"])

    def today_items(self, now):
        """今天真正在用的行程（同步）：llm 模式讀存好的那份，沒有就內建作息。"""
        day, plan = local_time(now).date().isoformat(), None
        if str(self.cfg("life_source_mode", "builtin") or "builtin") == "llm":
            plan = self._saved_llm(day)["plan"]
        return (self.finish(plan) if plan else self.builtin_plan(day))["items"]

    def sync_snapshot(self, now):
        """同步版（公開房間用）：只有內建能同步算。"""
        return self.from_builtin(now)

    # -- llm
    def _saved_llm(self, day):
        """今天存好的模型行程 {"plan", "attempts"}；檔案不見、壞掉、不是今天的，plan 都是 None（照內建作息過）。"""
        try:
            saved = json.loads((self.directory / "life_plan_llm.json").read_text(encoding="utf-8"))
        except (OSError, ValueError, RecursionError):
            saved = None
        if not isinstance(saved, dict) or saved.get("day") != day:
            return dict(plan=None, attempts=0)
        plan, attempts = saved.get("plan"), saved.get("attempts")
        rows = plan.get("items") if isinstance(plan, dict) and plan.get("day") == day else None
        good = isinstance(rows, list) and rows and all(
            isinstance(row, dict) and valid_clock(row.get("start")) and valid_clock(row.get("end"))
            and all(isinstance(row.get(key), str) for key in ("use", "place", "object", "label")) for row in rows)
        return dict(plan=plan if good else None, attempts=attempts if type(attempts) is int else 0)

    async def from_llm(self, now):
        day = local_time(now).date().isoformat()
        path = self.directory / "life_plan_llm.json"
        saved = self._saved_llm(day)
        plan = saved["plan"]
        if not plan:
            provider = str(self.cfg("life_provider", "") or "")
            if (not provider or self._ask is None or saved["attempts"] >= 2
                    or now - self._llm_tried < 600):
                self._warn_once(f"llm-off:{day}", "llm 模式今天沒有可用行程（未設定模型、已失敗兩次或剛試過），退回內建作息")
                return None
            async with self._lock:
                again = self._saved_llm(day)["plan"]  # 等鎖時別人可能已經排好：重讀一次，免得重複呼叫模型
                if again:
                    return self.from_builtin(now, again, "llm")
                if now - self._llm_tried < 600:
                    return None
                self._llm_tried = now
                wake, sleep, pool, _ = self._settings()
                saved = dict(day=day, attempts=saved["attempts"] + 1, plan=None)
                try:
                    prompt = llm_prompt(day, wake, sleep, pool)
                    weather = self.home.weather(now)
                    if weather and "today_word" in weather:
                        prompt += f"當地今天{weather['today_word']}，最高降雨機率 {weather['rain_prob_max']}%。"
                    text = await self._ask(provider, prompt)
                    plan = parse_llm_plan(text, day)
                    saved["plan"] = plan
                except Exception as exc:
                    log.warning(f"[cabin_world] 模型排行程失敗，退回內建作息（{type(exc).__name__}: {exc}）")
                finally:
                    try:
                        self.directory.mkdir(parents=True, exist_ok=True)
                        write_json(path, saved)
                    except OSError as exc:
                        log.warning(f"[cabin_world] 存模型行程失敗（{type(exc).__name__}）")
            if not plan:
                return None
        return self.from_builtin(now, plan, "llm")

    # -- plugin
    def _plugin_id(self):
        return str(self.cfg("life_source_plugin", "") or "").strip()

    async def _call(self, method, *args):
        """呼叫服務方法；回 (有沒有拿到服務, 結果)。對方重載後舊 handle 失效，重取一次。"""
        plugin_id, err = self._plugin_id(), _unavailable_error()
        if self._handle_id != plugin_id:
            self._handle = None
        for _ in range(2):
            if self._handle is None:
                self._handle_id = plugin_id
                try:
                    self._handle = await self._require(plugin_id, SERVICE) if self._require else None
                except Exception:
                    self._handle = None
                if self._handle is None:
                    return False, None
            try:
                return True, await asyncio.wait_for(getattr(self._handle, method)(*args), timeout=5)
            except err:
                self._handle = None
        return False, None

    async def from_plugin(self, now, want_plan=True):
        plugin_id = self._plugin_id()
        if not plugin_id:
            self._warn_once("no-id", "life_source_mode=plugin 但沒填 life_source_plugin，生活狀態留空")
            return None
        day = local_time(now).date().isoformat()
        try:
            ok, raw = await self._call("now", now)
            snap = snapshot_from_source(raw) if ok else None
            if snap:
                plan = {}
                if want_plan:
                    ok_plan, raw_plan = await self._call("plan_today", day)
                    plan = clean_plan(raw_plan, day) if ok_plan else {}
                return LifeResult(snap, plan, "service", str(raw.get("mood") or ""), str(raw.get("note") or ""))
            if ok:
                self._warn_once("bad-now", "生活來源服務回的資料缺 activity，改用舊方法")
        except Exception as exc:
            log.warning(f"[cabin_world] 生活來源服務呼叫失敗（{type(exc).__name__}: {exc}）")
        # 過渡期備援：舊的同步公開方法（資料夾名取自 life_source_plugin 斜線後面那段）
        star = self._get_star(plugin_id.rsplit("/", 1)[-1]) if self._get_star else None
        life = self._read(star, "life_now") if star is not None else None
        if isinstance(life, dict) and life:
            plan = self._read(star, "plan_today") if want_plan else {}
            return LifeResult(life, plan if isinstance(plan, dict) else {}, "legacy")
        self._warn_once("plugin-missing", f"生活來源 {plugin_id} 拿不到（服務與舊方法都沒有），生活狀態留空")
        return None

    def legacy_star(self):
        plugin_id = self._plugin_id()
        return self._get_star(plugin_id.rsplit("/", 1)[-1]) if plugin_id and self._get_star else None

    # -- 入口
    async def snapshot(self, now, want_plan=True):
        result = await self._snapshot(now, want_plan)
        if result.path != self.last_path:  # 來源路徑變了才記一行（例：service → legacy 表示服務掉了）
            log.info(f"[cabin_world] 生活來源路徑：{self.last_path or '（啟動）'} → {result.path}")
            self.last_path = result.path
        return result

    async def _snapshot(self, now, want_plan=True):
        mode = str(self.cfg("life_source_mode", "builtin") or "builtin")
        result = None
        if mode == "plugin":  # 拿不到就回空，不退回內建（等同舊版沒有生活插件時什麼都不做）
            return await self.from_plugin(now, want_plan) or LifeResult({}, {}, "none")
        if mode == "llm":
            result = await self.from_llm(now)
        elif mode != "builtin":
            self._warn_once(f"mode:{mode}", f"未知的 life_source_mode：{mode}，用內建作息")
        return result or self.from_builtin(now)
