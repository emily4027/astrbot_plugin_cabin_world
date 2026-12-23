"""AstrBot 的小屋世界事件與讀取介面。"""

import asyncio
from .local_time import local_time
from pathlib import Path
import re
import time

from astrbot.api import AstrBotConfig, logger
from astrbot.api.event import AstrMessageEvent, MessageChain, filter
from astrbot.api.message_components import Image
from astrbot.api.provider import LLMResponse, ProviderRequest
from astrbot.api.star import Context, Star
from astrbot.core.agent.message import TextPart
from astrbot.core.utils.astrbot_path import get_astrbot_plugin_data_path

from . import ask, autolife, contracts, delivery, festival, fishing as fishing_log, jobs, pets, public, render, town as town_core
from . import town_map, town_runtime
from .events import EventLog
from .economy import FESTIVAL_CHOICES, GATHERINGS, ITEMS, JOBS, load_economy
from .life_source import LifeSourceHub
from .home_place import raining
from .ledger import Ledger, pack
from .town_runtime import TownRuntime
from .world import World


PLUGIN = "astrbot_plugin_cabin_world"
GATE = "astrbot_plugin_wake_gate"  # 接話閘門：選用，有裝就照它的額度發話，沒有就用自己的冷卻
ANNOUNCE_TTL = 12 * 3600  # 秒：閘門一直不讓講，超過這麼久就不講了


def warn(message, exc):
    logger.warning(f"[cabin_world] {message}（{type(exc).__name__}）")


OUTSIDE_SEC = 3 * 86400  # 別的插件呼叫過 plan_extension／plan_picked 後，這段時間規則版不做買賣種花的決定
ANNOUNCE = {"bought": "我買到{name}了，已經擺進小屋裡！", "saved": "我存夠買{name}的錢了！"}  # 設定 announce_bought／announce_saved 可改


def announce_line(config, kind, name):
    """群組公告句；範本寫錯（任何格式錯誤）就用內建句。"""
    key = "bought" if kind == "bought" else "saved"
    try:
        return str(config.get(f"announce_{key}") or ANNOUNCE[key]).format(name=name)
    except Exception:
        return ANNOUNCE[key].format(name=name)


SHOW_HINT = {ask.HOME: "對方想看你的小屋，你這就給他看：用一句話大方回應就好，不用介紹細節，也不要說「稍後」。",
             ask.TOWN: "對方想看小鎮，你這就給他看：用一句話大方回應就好，不用介紹細節，也不要說「稍後」。"}


class CabinWorldPlugin(Star):
    def __init__(self, context: Context, config: AstrBotConfig):
        super().__init__(context)
        self.config = config
        render.FONT_PATH = str(config.get("font_path", "") or "") if config else ""
        self.directory = Path(get_astrbot_plugin_data_path()) / PLUGIN
        self.world = None
        self._loop_task = None
        self._clock = time.time
        self._public_written = float("-inf")
        self._visits = {}
        self._town_views = {}
        self._now_pictures = {}  # 聊天室 → 上次聊天貼圖的時間
        self.events = None
        self.town = None  # 小鎮執行層：town_enabled 開著且載入成功才有
        self._life_cache = None  # (時間, 生活快照)：_tick 每輪更新，給同步的 public_room() 用
        self._shift_zone = object()
        self._fish_slot = None
        self._pet_slot = self._ate_out = None
        self._festival_told = set()
        self.hub = LifeSourceHub(self.config.get, self.directory, require=self._require, get_star=self._star,
                                 ask=self._ask_llm)

    async def initialize(self):
        if not self.config.get("enabled", True) or not self.config.get("public_enabled", True):
            self._remove_public_file()
        if not self.config.get("enabled", True):
            return
        try:
            economy = load_economy(self.config.get("economy"))
        except (TypeError, ValueError, RecursionError) as exc:
            warn("economy 設定無效，採用預設值", exc)
            economy = load_economy()
        now = self._clock()
        self.directory.mkdir(parents=True, exist_ok=True)
        await self.hub.home.start(now)
        self.world = World(Ledger(self.directory / "cabin_world.sqlite3", now, economy["opening"]), economy,
                           phase2_enabled=self.config.get("phase2_enabled", True))
        self.events = EventLog(self.directory, clock=self._clock)
        self.town = None
        if self.config.get("town_enabled", False) is True:
            try:
                cast = town_core.load_cast()
                owner = str(self.config.get("character_name", "") or cast["fish_name"])  # 角色名走設定
                cast["fish_name"], cast["places"]["xjhome"] = owner, f"{owner}的家"
                self.town = TownRuntime(self.world.ledger, cast)
            except Exception as exc:
                warn("載入小鎮失敗，小鎮功能停用", exc)
        self.hub.finish = self._finish_plan
        self.world.on_event = self._world_event
        self._provide_services()
        self._loop_task = asyncio.create_task(self._loop())

    def _provide_services(self):
        """提供 cabin-events 服務（AstrBot 4.30.4 起才有）；失敗只記警告，不影響小屋本身。"""
        service = getattr(self.context, "service", None)
        if contracts.AVAILABLE and service is not None:
            try:
                service.provide((contracts.CabinEvents, CabinEventsService(self)))
            except Exception as exc:
                warn("提供 cabin-events 服務失敗", exc)

    async def _require(self, plugin_id, name):
        service = getattr(self.context, "service", None)
        if service is None:
            return None
        try:
            return await service.require(plugin_id, name, timeout=0)
        except Exception:  # 對方沒載入或還沒註冊：下次再取
            return None

    async def _ask_llm(self, provider_id, prompt):
        provider = await self.context.provider_manager.get_provider_by_id(provider_id)
        if provider is None:
            raise RuntimeError(f"找不到提供商 {provider_id}")
        response = await asyncio.wait_for(provider.text_chat(prompt=prompt), timeout=90)
        return str(getattr(response, "completion_text", "") or "")

    def _emit(self, kind, data=None, t=None):
        if self.events is not None:
            try:
                self.events.append(kind, data, t)
            except Exception as exc:
                warn(f"寫入事件失敗（{kind}）", exc)

    def _world_event(self, kind, code, now):
        self._emit("bought" if kind == "bought" else "saved", dict(item=code), now)

    def _track_events(self, now, life):
        """生活來源 asleep 翻轉送 sleep／wake；打工開始、結束送 shift_start／shift_end。第一次看到只記狀態不送。"""
        if self.events is None or not life:
            return
        asleep = life.get("asleep")
        asleep = asleep if isinstance(asleep, bool) else life.get("doing") == "睡覺"
        job = life.get("use") if life.get("use") in JOBS and not asleep else ""
        state = self.events.state
        if "asleep" in state and state["asleep"] != asleep:
            self._emit("sleep" if asleep else "wake", {}, now)
        if "job" in state and state["job"] != job:
            if state["job"]:
                self._emit("shift_end", dict(use=state["job"]), now)
            if job:
                self._emit("shift_start", dict(use=job), now)
        if state.get("asleep") != asleep or state.get("job") != job:
            state.update(asleep=asleep, job=job)
            try:
                self.events.save_state()
            except OSError as exc:
                warn("存事件狀態失敗", exc)

    async def terminate(self):
        if self._loop_task:
            self._loop_task.cancel()
            await asyncio.gather(self._loop_task, return_exceptions=True)
            self._loop_task = None
        await self.hub.home.stop()
        self.world = None

    def _owner(self):
        return str(self.config.get("character_name", "") or "小屋主人")

    def _words(self):
        words = self.config.get("chat_keywords") or []
        return [str(w) for w in words if str(w).strip()] if isinstance(words, list) else []

    def _active(self, setting="enabled"):
        return self.world is not None and self.config.get("enabled", True) and self.config.get(setting, True)

    def pets_available(self):
        return self._active()

    def _pet_call(self, operation, *args, **kwargs):
        if self.pets_available():
            try:
                return operation(self.world.ledger, *args, **kwargs)
            except Exception as exc:
                warn(f"寵物資料操作失敗（{operation.__name__}）", exc)
        return None

    def get_pet_state(self, kind):
        return self._pet_call(pets.read, kind)

    def fish_status(self, now, hunger_per_hour=None):
        return self._pet_call(pets.read_fish_status, now, hunger_per_hour)

    def plant_status(self, now):
        return self._pet_call(pets.read_plant_status, now)

    def feed_fish(self, now, hunger_per_hour=pets.HUNGER_PER_HOUR):
        return self._pet_call(pets.update_fish, now, hunger_per_hour, feed=True)

    def advance_fish(self, now, hunger_per_hour=pets.HUNGER_PER_HOUR, *, create=True):
        return self._pet_call(pets.update_fish, now, hunger_per_hour, create=create)

    def water_plant(self, now):
        return self._pet_call(pets.update_plant, now, water=True)

    def advance_plant(self, now):
        return self._pet_call(pets.update_plant, now)

    def set_pet_name(self, kind, *, name=None, name_note=None, named_by=None, named_at=None,
                     expected_born=None, expected_name=None):
        return self._pet_call(pets.save_name, kind, name=name, name_note=name_note, named_by=named_by,
                              named_at=named_at, expected_born=expected_born, expected_name=expected_name)

    def import_pets(self, fish_state, plant_state):
        return self._pet_call(pets.import_states, fish_state, plant_state)

    def fishing_available(self):
        return self._active()

    def _fishing_call(self, operation, *args, **kwargs):
        if self.fishing_available():
            try:
                return operation(self.world.ledger, *args, **kwargs)
            except Exception as exc:
                warn(f"釣魚紀錄操作失敗（{operation.__name__}）", exc)
        return None

    def record_fishing(self, now, minutes, raining, is_day):
        catches = self._fishing_call(fishing_log.record, now, minutes, raining, is_day)
        if catches:
            self._emit("caught_fish", dict(count=len(catches), fish=list(catches)), now)
        return catches

    def fishing_status(self, now):
        return self._fishing_call(fishing_log.read_status, now)

    def fishing_daily(self, date):
        return self._fishing_call(fishing_log.read_daily, date)

    def import_fishing(self, state):
        return self._fishing_call(fishing_log.import_state, state)

    def _star(self, name):
        return getattr(self.context.get_registered_star(name), "star_cls", None)

    def _release(self, gate, rid):
        """預約過但確定沒送出：退回閘門額度（沒有 id 就不用退）。"""
        if rid:
            self._read(gate, "release_proactive", False, rid)

    @staticmethod
    def _read(star, method, default, *args):
        try:
            value = getattr(star, method, None)
            return value(*args) if callable(value) else value if value is not None else default
        except Exception as exc:
            warn(f"讀取 {method} 失敗", exc)
            return default

    def _cached_life(self, now):
        """同步讀生活快照（公開房間用）：優先用 _tick 剛算的；沒有就內建作息現算，舊式來源直接讀一次。"""
        cached = self._life_cache
        if cached and 0 <= now - cached[0] <= 180:
            return cached[1]
        if str(self.config.get("life_source_mode", "builtin") or "builtin") == "plugin":
            star = self.hub.legacy_star()
            life = self._read(star, "life_now", {}) if star is not None else {}
            return life if isinstance(life, dict) else {}
        return self.hub.sync_snapshot(now).life

    @staticmethod
    def _asleep(life):
        asleep = life.get("asleep")  # 來源有給 asleep 就用；沒給才比對文字
        return asleep if isinstance(asleep, bool) else life.get("doing") == "睡覺"

    def _public_room(self, now, life):
        """公開房間加上今天的節日擺飾代碼與布置階段；不是節日就沒有這兩個欄位。"""
        room = public.public_room(self.world, now, life, self._asleep(life))
        today = self._festival(now)
        code, stage = today.get("decoration"), today.get("stage")
        if isinstance(code, str) and code:
            room["festival"] = code[:20]
            if type(stage) is int and 1 <= stage <= 3:
                room["festival_stage"] = stage
        return room

    def _festival(self, now):
        """今天的節日 {"name", "decoration"}，沒有就空的。接了生活來源插件就聽它的 festival_today()，不看自己的節日表。"""
        if str(self.config.get("life_source_mode", "builtin") or "builtin") != "plugin":
            clock = local_time(now)
            found = festival.find(self.config.get("festivals"), clock.date().isoformat())
            if not found:
                return {}
            items = self.hub.today_items(now) if found["was"] is not None else ()  # 今天要動手的才需要看行程
            return festival.look(found, items, clock.hour * 60 + clock.minute)
        today = self._read(self.hub.legacy_star(), "festival_today", {}, now)
        return today if isinstance(today, dict) else {}

    def _room(self, now, life):
        room = self._public_room(now, life)
        if self.town is not None:
            try:
                room["town"] = self.town.public(now, *town_runtime.locate(life))
                if room["town"] and room["town"]["her"] == "beach" and not room["asleep"]:  # 網站另有海灘場景，家裡就不畫她
                    room.update(where="work" if room["where"] == "work" else "out", use="")
                    with self.world.ledger.connect() as conn:
                        room["stall"] = jobs.stall_level(conn)
            except Exception as exc:
                warn("讀取小鎮公開資料失敗", exc)
        # t 只在內容變動時更新，免得近況頁每輪都因時間戳不同而推送
        content = pack({key: value for key, value in room.items() if key != "t"})
        if content != getattr(self, "_room_content", None):
            self._room_content, self._room_t = content, now
        room["t"] = self._room_t
        return room

    def _remove_public_file(self):
        try:
            (self.directory / "public_room.json").unlink(missing_ok=True)
        except OSError as exc:
            warn("清除公開房間檔失敗", exc)

    async def _loop(self):
        while True:
            try:
                if self._active():
                    await self._tick(self._clock())
            except Exception as exc:
                warn("小屋更新失敗", exc)
            await asyncio.sleep(60)

    async def _tick(self, now):
        self.hub.home.poll(now)
        zone = getattr(local_time(now).tzinfo, "key", None)
        if self._shift_zone != zone:
            jobs.rebase_shifts(self.world.ledger, zone)
            self._shift_zone = zone
        hook = self._active("plan_hook_enabled")
        if hook and self.config.get("life_source_mode", "builtin") != "plugin":
            try:
                self.hub.work = self.world.auto_work(now)
            except Exception as exc:
                warn("決定今天排幾班失敗，照平常排", exc)
        result = await self.hub.snapshot(now, hook)
        life = result.life
        self._life_cache = (now, life)
        plan = result.plan if hook and isinstance(result.plan, dict) else {}
        snapshot = life
        if type(life.get("t")) in (int, float) and not 0 <= now - life["t"] <= 120:
            snapshot = {}
        self._track_events(now, snapshot)
        if result.path in ("builtin", "llm"):  # 沒有外部插件幫忙擲漁獲：自己每 30 分鐘擲一次
            self._roll_fishing(now, snapshot.get("use"), snapshot.get("weather"))
        # 帳本已有釣魚紀錄（生活搬過家）就讀自己的，否則退回讀生活。
        own = self._fishing_call(lambda ledger, t: fishing_log.read_status(ledger, t)
                                 if fishing_log.available(ledger) else None, now)
        if isinstance(own, dict):
            fishing = own
        elif hook and result.path in ("legacy", "service"):  # 過渡期備援：帳本還沒有釣魚紀錄，來源插件的舊方法有就讀它的
            fishing = self._read(self.hub.legacy_star(), "fishing_status", {}, now)
        else:
            fishing = {}
        audit_ok = self.world.tick(now, snapshot, plan, fishing.get("today") if isinstance(fishing, dict) else None, plan_hook=hook)
        if audit_ok is False:
            logger.warning("[cabin_world] 每日帳本稽核未通過")
        alone = result.path in ("builtin", "llm")
        if alone and hook and snapshot:  # 零用錢、薪水入帳後再決定
            self._live_alone(now, snapshot)
        if self.town is not None:  # 小鎮壞了不能拖垮小屋
            try:
                self.town.tick(now, snapshot)
            except Exception as exc:
                warn("小鎮更新失敗", exc)
        if self._active("public_enabled") and now - self._public_written >= 300:
            try:
                room = self._room(now, life)
                with render.atomic_output(self.directory / "public_room.json") as path:
                    path.write_text(pack(room) + "\n", encoding="utf-8")
                self._public_written = now
            except Exception as exc:
                warn("寫入公開房間檔失敗", exc)
        await self._announce(wait_awake=alone)

    def _festival_warn(self, message):
        if message not in self._festival_told:  # llm 模式每分鐘都會重算，同一句只記一次
            self._festival_told.add(message)
            logger.warning(f"[cabin_world] {message}")

    def _finish_plan(self, plan):
        homes = [npc["home"] for npc in self.town.cast["npcs"]] if self.town is not None else []
        try:
            today = festival.find(self.config.get("festivals"), plan["day"], self._festival_warn)
            if today:
                visits = town_core.visit_choices(self.town.cast) if self.town is not None else {}
                plan = festival.place(plan, today, festival.options(visits, self.town is not None), self._festival_warn)
        except Exception as exc:
            warn("排節日活動失敗，照平常過", exc)
        return autolife.add_chores(plan, garden_on=bool(self.config.get("phase2_enabled", True)), homes=homes)

    def _care_pets(self, now, use):
        ledger = self.world.ledger
        fish = pets.update_fish(ledger, now, pets.HUNGER_PER_HOUR)
        if use == "feed_fish" and fish["satiety"] <= 70:  # 吃飽了就不再餵
            pets.update_fish(ledger, now, pets.HUNGER_PER_HOUR, feed=True)
        if not fish.get("name"):
            pets.save_name(ledger, "fish", name=str(self.config.get("pet_fish_name") or pets.DEFAULT_NAME),
                           named_by=pets.AUTO)
        plant = pets.update_plant(ledger, now)
        if use == "water_plant" and (plant["withered"] or plant["moisture"] <= 70):
            pets.update_plant(ledger, now, water=True)

    def _live_alone(self, now, life):
        """沒接外部插件時替她過日子：照顧魚和窗邊花，每天醒著時做一次買賣、種花、養魚的決定。"""
        try:
            use, slot = life.get("use"), int(now // 1800)
            if use in ("feed_fish", "water_plant") or slot != self._pet_slot:  # 平常半小時結算一次，不必每分鐘寫帳本
                self._pet_slot = slot
                self._care_pets(now, use)
            day = local_time(now).date().isoformat()
            if life.get("asleep") is not False:
                return
            if life.get("use") == "meal" and life.get("place") == "restaurant" and self._ate_out != day:
                self._ate_out = day
                autolife.eat_out(self.world, now)
            with self.world.ledger.connect() as conn:
                if self.world.ledger.get(conn, "auto_day") == day or self.world.ledger.get(conn, f"auto_day:{day}"):
                    return
                if now - self.world.ledger.get(conn, "outside_picker", 0) < OUTSIDE_SEC:
                    return  # 有別的插件在幫她決定，規則不搶
            self.world.plan_extension(day, now)
            self.world.plan_picked(day, autolife.decide(self.world, now), "ai", now)
            with self.world.ledger.connect(write=True) as conn:
                previous = self.world.ledger.get(conn, "auto_day")
                if previous:
                    self.world.ledger.put(conn, f"auto_day:{previous}", True)
                self.world.ledger.put(conn, "auto_day", day)
        except Exception as exc:
            warn("自動過日子失敗", exc)

    def _roll_fishing(self, now, use, weather=None):
        slot = int(now // 1800)
        if use in ("fish", "job_fishing") and slot != self._fish_slot:
            self._fish_slot = slot
            is_day = weather["is_day"] if weather else 6 <= local_time(now).hour < 18
            self.record_fishing(now, 30, raining(weather), is_day)

    async def _announce(self, now=None, wait_awake=False):
        pending = self.world.take_announcements()
        if not pending or not self._active("announce_enabled"):
            return
        now = self._clock() if now is None else now
        if wait_awake and self._life_cache and self._asleep(self._life_cache[1]):
            self.world.requeue(pending)  # 睡著了，醒來再講
            return
        umo = self.config.get("announce_umo", "")  # 沒設就不主動宣布
        if not isinstance(umo, str) or ":GroupMessage:" not in umo:
            return
        gate = self._star(GATE)
        can_speak, reserve = getattr(gate, "can_speak", None), getattr(gate, "reserve_proactive", None)
        use_gate = callable(can_speak) and callable(reserve)
        if not use_gate and self.config.get("announce_use_gate", False) is True:
            self.world.requeue(pending)  # 要用閘門但現在找不到（例：閘門重載中）：先排隊，不繞過閘門
            return
        if not use_gate:  # 設定不用閘門：直接送，自己用冷卻擋（announce_min_interval_min 分鐘一則）
            gate = None
            interval = self.config.get("announce_min_interval_min", 60)
            interval = interval if type(interval) in (int, float) and interval >= 0 else 60
            with self.world.ledger.connect() as conn:
                last = self.world.ledger.get(conn, "announce_last", 0)
            if now - (last if type(last) in (int, float) else 0) < interval * 60:
                self.world.requeue(pending)
                return
        got = {row[1] for row in pending if wait_awake and row[0] == "bought"}
        pending = [row for row in pending if row[0] == "bought" or row[1] not in got]  # 已經買到就不必再說「存夠了」
        keep, round_done = [], False
        for index, row in enumerate(pending):
            kind, code, queued = (list(row) + [None])[:3]
            queued = queued if type(queued) in (int, float) else now
            if code not in ITEMS or now - queued > ANNOUNCE_TTL:
                continue  # 太舊的公告不講了
            if round_done:
                keep.append([kind, code, queued])  # 一輪最多講一則（或閘門已擋），其餘排隊
                continue
            name = ITEMS[code].name
            line = announce_line(self.config, kind, name)
            rid, started = "", []  # started：進到真的送出那一步才記；之後被取消就當結果不明
            try:
                if use_gate:
                    allowed = can_speak(source="cabin_world", umo=umo, kind="group")
                    if not (isinstance(allowed, dict) and allowed.get("ok")):
                        keep.append([kind, code, queued])
                        round_done = True
                        continue
                    reservation = reserve(source="cabin_world", umo=umo)
                    if not (isinstance(reservation, dict) and reservation.get("ok")):
                        keep.append([kind, code, queued])
                        round_done = True
                        continue
                    rid = str(reservation.get("id") or "")
                state, _ = await delivery.send_text(self.context, umo, line,
                                                    before_send=lambda: started.append(1) or True)
                round_done = True
                if state in ("sent", "unknown") and not use_gate:
                    with self.world.ledger.connect(write=True) as conn:  # 記下送出時間當冷卻（結果不明也算，免得重講）
                        self.world.ledger.put(conn, "announce_last", now)
                if state == "sent":
                    if use_gate:
                        self._read(gate, "note_bot_post", False, umo, line, "cabin_world")
                elif state in ("failed", "deferred"):  # 確定沒送出：退額度、下次再講；結果不明就不重送，免得講兩次
                    self._release(gate, rid)
                    keep.append([kind, code, queued])
            except asyncio.CancelledError:  # 重載或停止：沒送出的放回去（含後面還沒輪到的），再往外拋
                if not started:
                    self._release(gate, rid)
                    keep.append([kind, code, queued])
                self.world.requeue([*keep, *pending[index + 1:]])
                raise
            except Exception as exc:
                warn("小屋主動宣布失敗", exc)
                round_done = True
                self._release(gate, rid)
                keep.append([kind, code, queued])
        self.world.requeue(keep)

    def _note_outside(self):
        with self.world.ledger.connect(write=True) as conn:
            self.world.ledger.put(conn, "outside_picker", self._clock())

    def plan_extension(self, date: str, now: float) -> dict:
        if self._active("plan_hook_enabled"):
            try:
                self._note_outside()
                result = self.world.plan_extension(date, now)
            except Exception as exc:
                warn("取排行程選項失敗", exc)
            else:
                today = self._festival(now)
                if today:  # 節日當天才有：布置、買蛋糕；鄰居來慶祝要開著小鎮。前後幾天只有布置和收拾
                    extra = {key: label for key, label in FESTIVAL_CHOICES.items()
                             if (key[2] in {"decorate", "tidy_up"} if today.get("near") else key[2] not in GATHERINGS or self.town)}
                    result = dict(result, choices={**result["choices"], **extra})
                if self.town is None:
                    return result
                digest = self._town_call(self.town.plan_digest, now) or ""
                # 0.7.0：可以去鄰居家串門子（她到了主人一定在家招待）
                visits = self._town_call(town_core.visit_choices, self.town.cast) or {}
                visit_hint = ("想找鄰居玩可以排一次串門子（use 是 visit 的選項），白天 10:00～20:00、30～90 分鐘。"
                              if visits else "")
                return dict(result, choices={**result["choices"], **visits},
                            prompt=result["prompt"] + visit_hint + digest)
        return {"choices": {}, "prompt": ""}

    def _town_call(self, operation, *args):
        try:
            return operation(*args)
        except Exception as exc:
            warn("讀取小鎮資料失敗", exc)
            return ""

    def plan_picked(self, date: str, raw: str, source: str) -> dict:
        reason = "disabled"
        if self._active("plan_hook_enabled"):
            try:
                self._note_outside()
                return self.world.plan_picked(date, raw, source, self._clock())
            except Exception as exc:
                warn("套用排行程決定失敗", exc)
                reason = "error"
        return dict(bought="", goal="", reason=reason)

    def ledger_summary(self, now=None) -> str:
        if self._active():
            try:
                basics = self.config.get("room_basics")
                return public.ledger_summary(self.world, self._clock() if now is None else now,
                                             str(basics) if basics else None)
            except Exception as exc:
                warn("讀取帳本摘要失敗", exc)
        return ""

    def public_room(self, now=None) -> dict:
        if self._active("public_enabled"):
            try:
                now = self._clock() if now is None else now
                return self._room(now, self._cached_life(now))
            except Exception as exc:
                warn("讀取公開房間失敗", exc)
        return {}

    def wallet_status(self) -> dict:
        if self._active():
            try:
                return public.wallet_status(self.world, self._clock())
            except Exception as exc:
                warn("讀取錢包失敗", exc)
        return dict(balance=0, goal="", furniture={}, inventory={}, today={})

    @filter.on_llm_request()
    async def inject_ledger(self, event: AstrMessageEvent, req: ProviderRequest):
        if self._active("chat_inject_enabled") and public.chat_matches(event.get_message_str(), self._words()):
            now = self._clock()
            summary = self.ledger_summary(now)
            if summary:
                clock = local_time(now).strftime("%H:%M")
                # 放暫時片段、不碰 system prompt：不改人格，也不讓前綴快取落空（同小屋、型態的寫法）
                req.extra_user_content_parts.append(TextPart(
                    text=f"（系統資訊，不要說出來）[小屋帳本 {clock}：{summary}照這份講，不要自己編數字或家具。]"
                ).mark_as_temp())

    @filter.on_llm_request()
    async def inject_town(self, event: AstrMessageEvent, req: ProviderRequest):
        """鎮上見聞：獨立的 handler，不受帳本的 chat_inject_enabled 與關鍵字影響；寫法同帳本（暫時片段、不碰 system prompt）。"""
        if self.town is None or not self._active():
            return
        words = self.config.get("town_keywords")
        words = [str(w) for w in words if str(w).strip()] if isinstance(words, list) else []
        names = [npc["name"] for npc in self.town.cast["npcs"]]
        if town_runtime.matches(event.get_message_str(), words, names):
            context = self._town_call(self.town.chat_context, self._clock())
            if context:
                req.extra_user_content_parts.append(TextPart(
                    text=f"（系統資訊，不要說出來）[鎮上見聞：\n{context}]"
                ).mark_as_temp())

    def _asked(self, event):
        """這句是不是在問她現在的狀況：回 (種類, 可不可以貼圖)。要真的在叫她（名字、@、回覆她、私訊）才算；
        別的插件讓她主動插話時也會設喚醒旗標，所以不看 is_at_or_wake_command。"""
        text, me = event.get_message_str(), str(event.get_self_id())
        if not isinstance(text, str):
            return "", False
        parts = event.get_messages()
        raw = getattr(getattr(event, "message_obj", None), "raw_message", None)
        tagged = {str(part.qq) for part in parts if type(part).__name__ == "At"}
        tagged |= {str(getattr(user, "id", "")) for user in getattr(raw, "mentions", None) or ()}  # Discord 的 @ 不會變成 At
        mine = getattr(getattr(getattr(raw, "guild", None), "me", None), "roles", None) or ()
        if any(role in mine for role in getattr(raw, "role_mentions", None) or ()):
            tagged.add(me)  # @ 到她的身分組，也是在叫她
        quoted = {str(part.sender_id) for part in parts if type(part).__name__ == "Reply"}
        if tagged - {me} or quoted - {me}:
            return "", False  # 同時 @ 了別人、或在回別人的話：「你」可能是在講那個人
        called = event.get_extra("_consumed_wake_prefix") or ""  # AstrBot 會先拿掉句首的「大肥魚」，補回來才看得出在問誰
        called = "" if called == "/" else called
        nicknames = [str(name).strip() for name in (self.context.get_config(event.unified_msg_origin) or {}).get("wake_prefix") or ()]
        names = [name for name in (self._owner(), called, *nicknames) if re.search(r"\w", name)]  # 「/」不是名字
        text = called + text.replace(f"<@{me}>", " ")
        if names and me in tagged and not quoted and not called:
            text = names[0] + ("，" if "你" in ask.plain(text) else "") + text.lstrip()  # 「@她 在幹嘛」＝「大肥魚在幹嘛」
        if not (event.is_private_chat() or tagged or quoted or any(ask.plain(name) in ask.plain(text) for name in names)):
            return "", False
        kind, picture = ask.understand(text, names)
        return ("", False) if kind == ask.TOWN and self.town is None else (kind, picture)

    @filter.on_llm_request()
    async def inject_now(self, event: AstrMessageEvent, req: ProviderRequest):
        """被問「你在哪」「你在幹嘛」：附上真實狀態；可以貼圖就記下來，等話回完再貼（send_now_picture）。"""
        if not self._active():
            return
        kind, picture = self._asked(event)
        if not kind:
            return
        now, notes = self._clock(), []
        life = self._shown_life(now)
        if life and self.config.get("now_inject_enabled", True):
            when = "" if self.hub.home.place else f"（{local_time(now):%H:%M}）"
            notes.append(f"你現在的狀況{when}：{self._now_text(life)}照這個用自己的話回答，不要編別的地點或活動。")
        if picture and life and self._picture_ready(event, now):
            event.set_extra("cabin_world_picture", kind)
            if notes and kind in SHOW_HINT:  # 只問在哪、在幹嘛的不提圖：小模型會把「系統會貼圖」照著說出來
                notes.append(SHOW_HINT[kind])
        if notes:
            req.extra_user_content_parts.append(TextPart(text=f"（系統資訊，不要說出來）[{''.join(notes)}]").mark_as_temp())

    def _now_text(self, life):
        place, act = town_runtime.locate(life)
        names = self.town.cast["places"] if self.town is not None else town_core.load_cast()["places"]
        where = "自己家" if place == "xjhome" else names.get(place, "外面")
        context = ""
        if self.hub.home.place:
            context = f"所在地是{self.hub.home.label}，當地時間 {local_time(self._clock()):%H:%M}。"
            weather = life.get("weather")
            if weather:
                context += f"現在{weather['word']}，氣溫 {weather['temp']}°C。"
        if act == "sleep":
            return context + f"在{where}睡覺（被叫醒的話，就說剛剛還在睡）。"
        doing = str(life.get("doing") or "休息")
        alone = str(self.config.get("life_source_mode", "builtin") or "builtin") != "plugin"  # 接了生活插件就由它自己說
        today = self._festival(self._clock()).get("name") if alone else ""
        if today and f"（{today}）" not in doing:
            where = f"{where}（今天是{today}）"
        return context + (f"在{where}，正在{doing}。" if not doing.startswith(("去", "在", "到")) else f"人在{where}：{doing}。")

    def _picture_ready(self, event, now):
        cooldown = self.config.get("now_picture_cooldown_min", 10)
        cooldown = cooldown if type(cooldown) is int and cooldown >= 0 else 10
        return (self._active("visit_enabled") and self.config.get("now_picture_enabled", True)
                and now - self._now_pictures.get(event.unified_msg_origin, float("-inf")) >= cooldown * 60)

    @filter.on_llm_response()
    async def note_answer(self, event: AstrMessageEvent, resp: LLMResponse):
        """模型真的回了話才准貼圖；失敗，或只是要先用工具，都還不算。"""
        if event.get_extra("cabin_world_picture") and resp.role == "assistant" and not resp.tools_call_name:
            event.set_extra("cabin_world_answered", True)

    @filter.on_decorating_result()
    async def picture_after_stream(self, event: AstrMessageEvent):
        """串流回覆不會觸發 after_message_sent；AstrBot 串流送完後會帶 STREAMING_FINISH 走到這裡。"""
        kind = getattr(getattr(event.get_result(), "result_content_type", None), "name", "")
        if kind == "STREAMING_FINISH":
            await self.send_now_picture(event)

    @filter.after_message_sent()
    async def send_now_picture(self, event: AstrMessageEvent):
        """話已經送出後才貼圖。"""
        kind = event.get_extra("cabin_world_picture")
        if not kind or not event.get_extra("cabin_world_answered"):
            return
        event.set_extra("cabin_world_picture", None)
        now = self._clock()
        if not self._picture_ready(event, now):
            return
        before = self._now_pictures.get(event.unified_msg_origin)
        self._now_pictures[event.unified_msg_origin] = now  # 先占冷卻，同時問只貼一張
        try:
            life = self._shown_life(now)
            at_home = life is not None and (town_runtime.locate(life)[0] == "xjhome" or self._has_scene(life))  # 有實景圖就貼實景
            if kind == ask.HOME:  # 指名要看小屋：她出門也貼小屋
                image = await self._draw_home(now, scene=False)
            else:
                home = kind != ask.TOWN and at_home
                image = await (self._draw_home if home or self.town is None else self._draw_town)(now)
            if isinstance(image, bytes):
                await event.send(event.chain_result([Image.fromBytes(image)]))
                return
        except Exception as exc:
            warn("聊天貼圖失敗", exc)
        if before is None:
            self._now_pictures.pop(event.unified_msg_origin, None)
        else:
            self._now_pictures[event.unified_msg_origin] = before

    def _shown_life(self, now):
        """看圖指令用的生活狀態：只讀每分鐘更新留下的，不呼叫模型。還不知道她在做什麼就回 None：
        資料超過 5 分鐘，或 llm／plugin 模式剛重載、每分鐘更新還沒跑。"""
        life, cached = self._cached_life(now), self._life_cache
        if type(life.get("t")) in (int, float) and not 0 <= now - life["t"] <= 300:
            return None
        if not (cached and 0 <= now - cached[0] <= 180):
            mode = str(self.config.get("life_source_mode", "builtin") or "builtin")
            if mode == "llm" or (mode == "plugin" and not life):
                return None
        return life

    async def _picture(self, event, views, busy, failed, draw):
        """看圖指令共用的冷卻與出圖。draw(now) 回圖檔 bytes，或回一句話表示現在沒有圖。"""
        now = self._clock()
        cooldown = self.config.get("visit_cooldown_sec", 60)
        cooldown = cooldown if type(cooldown) is int and cooldown >= 0 else 60
        for key in [key for key, t in views.items() if now - t >= cooldown]:
            del views[key]
        umo = event.unified_msg_origin
        if umo in views:
            return event.plain_result(busy)
        views[umo] = now  # 先占冷卻，同時打指令只畫一張；沒畫成再放掉
        image = None
        try:
            image = await draw(now)
        except Exception as exc:
            warn("合成圖片失敗", exc)
            image = failed
        finally:  # 含被取消；只放掉自己占的，不動別人後來占的
            if not isinstance(image, bytes) and views.get(umo) is now:
                del views[umo]
        if not isinstance(image, bytes):
            return event.plain_result(image)
        return event.chain_result([Image.fromBytes(image)])  # 直接給圖檔內容，不共用檔案，才不會送成別人的那張

    @staticmethod
    def _has_scene(life):
        """她醒著在有實景圖的地點（海灘、公園、店裡、鄰居家……）；小鎮關著也適用。"""
        place, act = town_runtime.locate(life)
        return act != "sleep" and render.scene_data(place) is not None

    def _neighbors(self, now, life):
        """跟她在同一個地方的鄰居 [(id, 活動)]，只給畫圖用。唯讀；小鎮關著、今天還沒排好或出錯就當沒有人。"""
        if self.town is None:
            return []
        try:
            place, act = town_runtime.locate(life)
            view = self.town.peek(now, place, act)
            return [(npc["id"], npc["act"]) for npc in (view or {}).get("npcs", ())
                    if npc["place"] == place and npc["act"] != "leave_note"]
        except Exception as exc:
            warn("讀取鄰居位置失敗，只畫她", exc)
            return []

    def _draw_place(self, now, life, npcs):
        with self.world.ledger.connect() as conn:
            stall = jobs.stall_level(conn)
        clock = local_time(now)
        return render.compose_place(*town_runtime.locate(life), stall, npcs, clock.hour * 2 + clock.minute // 30)

    async def _draw_home(self, now, scene=True):
        """她在的地方；scene=False 就算她出門也畫小屋。"""
        life = self._shown_life(now)
        if life is None:
            return "小屋的狀態還在更新，過一兩分鐘再來吧。"
        npcs = self._neighbors(now, life)
        try:
            if self._has_scene(life):
                if scene:
                    return await asyncio.to_thread(self._draw_place, now, life, npcs)
                npcs = []  # 她在外面，身邊的人不在小屋
        except Exception as exc:  # 素材缺檔、Pillow 讀不了 webp：照舊畫小屋
            warn("實景圖畫不出來，改畫小屋", exc)
            npcs = []
        pet = self.get_pet_state("fish")  # 有名字就畫進魚缸
        # 不走 _room()：那會順便替小鎮換日排程，也會動到公開房間的時間戳
        room = self._public_room(now, life)
        room["pet_fish"] = isinstance(pet, dict) and bool(pet.get("name"))
        try:
            return await asyncio.to_thread(render.compose, room, life, npcs=npcs)
        except Exception as exc:
            if not npcs:
                raise
            warn("鄰居的圖讀不了，只畫她", exc)
            return await asyncio.to_thread(render.compose, room, life)

    async def _draw_town(self, now):
        life = self._shown_life(now) or {}
        place, act = town_runtime.locate(life)
        view = self.town.peek(now, place, act)  # 只讀，不換日排程
        if view is None:
            return "鎮上今天的行程還沒排好，過一兩分鐘再來吧。"
        doing = public.public_room(self.world, now, life, act == "sleep")["doing"]
        return await asyncio.to_thread(town_map.compose, self.town.cast, view, doing)

    @filter.command("參觀")
    async def visit(self, event: AstrMessageEvent):
        """看角色小屋現在的樣子"""
        if self._active("visit_enabled"):
            yield await self._picture(event, self._visits, f"剛參觀過{self._owner()}的小屋，等一下再來吧。",
                                      "現在拍不到小屋，晚一點再來參觀吧。", self._draw_home)

    @filter.command("鎮上")
    async def town_view(self, event: AstrMessageEvent):
        """看小鎮地圖：鄰居和小屋主人現在在哪"""
        if not self._active("visit_enabled"):
            return
        if self.town is None:
            yield event.plain_result("小鎮還沒打開，請管理員到「肥魚谷物語」的設定打開「小鎮鄰居」。")
            return
        yield await self._picture(event, self._town_views, "剛看過鎮上，等一下再來吧。",
                                  "現在看不到鎮上，晚一點再來吧。", self._draw_town)


class CabinEventsService:
    """`cabin-events` 服務：把小屋事件與公開房間給其他插件讀。"""

    def __init__(self, plugin):
        self._plugin = plugin

    async def events_since(self, cursor: int = 0, limit: int = 50) -> dict:
        log = self._plugin.events
        return log.since(cursor, limit) if log is not None else dict(cursor=0, events=[])

    async def room(self) -> dict:
        return self._plugin.public_room()
