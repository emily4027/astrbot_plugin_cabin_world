"""AstrBot 的小屋世界事件與讀取介面。"""

import asyncio
from datetime import datetime
from pathlib import Path
import time

from astrbot.api import AstrBotConfig, logger
from astrbot.api.event import AstrMessageEvent, MessageChain, filter
from astrbot.api.provider import ProviderRequest
from astrbot.api.star import Context, Star
from astrbot.core.agent.message import TextPart
from astrbot.core.utils.astrbot_path import get_astrbot_plugin_data_path

from . import contracts, delivery, fishing as fishing_log, pets, public, render
from .events import EventLog
from .economy import ITEMS, JOBS, load_economy
from .life_source import LifeSourceHub
from .ledger import Ledger, pack
from .world import World


PLUGIN = "astrbot_plugin_cabin_world"
GATE = "astrbot_plugin_wake_gate"  # 接話閘門：選用，有裝就照它的額度發話，沒有就用自己的冷卻
ANNOUNCE_TTL = 12 * 3600  # 秒：閘門一直不讓講，超過這麼久就不講了


def warn(message, exc):
    logger.warning(f"[cabin_world] {message}（{type(exc).__name__}）")


ANNOUNCE = {"bought": "我買到{name}了，已經擺進小屋裡！", "saved": "我存夠買{name}的錢了！"}  # 設定 announce_bought／announce_saved 可改


def announce_line(config, kind, name):
    """群組公告句；範本寫錯（任何格式錯誤）就用內建句。"""
    key = "bought" if kind == "bought" else "saved"
    try:
        return str(config.get(f"announce_{key}") or ANNOUNCE[key]).format(name=name)
    except Exception:
        return ANNOUNCE[key].format(name=name)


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
        self.events = None
        self._life_cache = None  # (時間, 生活快照)：_tick 每輪更新，給同步的 public_room() 用
        self._fish_slot = None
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
        self.world = World(Ledger(self.directory / "cabin_world.sqlite3", now, economy["opening"]), economy,
                           phase2_enabled=self.config.get("phase2_enabled", True))
        self.events = EventLog(self.directory, clock=self._clock)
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

    def _room(self, now, life):
        asleep = life.get("asleep")  # 來源有給 asleep 就用；沒給才比對文字
        if not isinstance(asleep, bool):
            asleep = life.get("doing") == "睡覺"
        room = public.public_room(self.world, now, life, asleep)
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
        hook = self._active("plan_hook_enabled")
        result = await self.hub.snapshot(now, hook)
        life = result.life
        self._life_cache = (now, life)
        plan = result.plan if hook and isinstance(result.plan, dict) else {}
        snapshot = life
        if type(life.get("t")) in (int, float) and not 0 <= now - life["t"] <= 120:
            snapshot = {}
        self._track_events(now, snapshot)
        if result.path in ("builtin", "llm"):  # 沒有外部插件幫忙擲漁獲：自己每 30 分鐘擲一次
            self._roll_fishing(now, snapshot.get("use"))
        fish = self.fish_status(now) if hook and snapshot.get("use") == "job_aquarium" else None
        # 帳本已有釣魚紀錄（生活搬過家）就讀自己的，否則退回讀生活。
        own = self._fishing_call(lambda ledger, t: fishing_log.read_status(ledger, t)
                                 if fishing_log.available(ledger) else None, now)
        if isinstance(own, dict):
            fishing = own
        elif hook and result.path in ("legacy", "service"):  # 過渡期備援：帳本還沒有釣魚紀錄，來源插件的舊方法有就讀它的
            fishing = self._read(self.hub.legacy_star(), "fishing_status", {}, now)
        else:
            fishing = {}
        audit_ok = self.world.tick(now, snapshot, plan, fish if isinstance(fish, dict) else {},
                                   fishing.get("today") if isinstance(fishing, dict) else None, plan_hook=hook)
        if audit_ok is False:
            logger.warning("[cabin_world] 每日帳本稽核未通過")
        if self._active("public_enabled") and now - self._public_written >= 300:
            try:
                room = self._room(now, life)
                with render.atomic_output(self.directory / "public_room.json") as path:
                    path.write_text(pack(room) + "\n", encoding="utf-8")
                self._public_written = now
            except Exception as exc:
                warn("寫入公開房間檔失敗", exc)
        await self._announce()

    def _roll_fishing(self, now, use):
        slot = int(now // 1800)
        if use in ("fish", "job_fishing") and slot != self._fish_slot:
            self._fish_slot = slot
            self.record_fishing(now, 30, False, 6 <= datetime.fromtimestamp(now).hour < 18)

    async def _announce(self, now=None):
        pending = self.world.take_announcements()
        if not pending or not self._active("announce_enabled"):
            return
        now = self._clock() if now is None else now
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

    def plan_extension(self, date: str, now: float) -> dict:
        if self._active("plan_hook_enabled"):
            try:
                return self.world.plan_extension(date, now)
            except Exception as exc:
                warn("取排行程選項失敗", exc)
        return {"choices": {}, "prompt": ""}

    def plan_picked(self, date: str, raw: str, source: str) -> dict:
        reason = "disabled"
        if self._active("plan_hook_enabled"):
            try:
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
                clock = datetime.fromtimestamp(now).strftime("%H:%M")
                # 放暫時片段、不碰 system prompt：不改人格，也不讓前綴快取落空（同小屋、型態的寫法）
                req.extra_user_content_parts.append(TextPart(
                    text=f"（系統資訊，不要說出來）[小屋帳本 {clock}：{summary}照這份講，不要自己編數字或家具。]"
                ).mark_as_temp())

    @filter.command("參觀")
    async def visit(self, event: AstrMessageEvent):
        if not self._active("visit_enabled"):
            return
        now = self._clock()
        cooldown = self.config.get("visit_cooldown_sec", 60)
        cooldown = cooldown if type(cooldown) is int and cooldown >= 0 else 60
        self._visits = {key: t for key, t in self._visits.items() if now - t < cooldown}
        umo = event.unified_msg_origin
        if umo in self._visits:
            yield event.plain_result(f"剛參觀過{self._owner()}的小屋，等一下再來吧。")
            return
        path = self.directory / "visit.png"
        try:
            life = (await self.hub.snapshot(now, False)).life
            pet = self.get_pet_state("fish")  # 有名字就畫進魚缸
            room = dict(self._room(now, life), pet_fish=isinstance(pet, dict) and bool(pet.get("name")))
            render.compose(room, life, path)
        except Exception as exc:
            warn("合成小屋圖片失敗", exc)
            yield event.plain_result("現在拍不到小屋，晚一點再來參觀吧。")
            return
        self._visits[umo] = now
        yield event.image_result(str(path))


class CabinEventsService:
    """`cabin-events` 服務：把小屋事件與公開房間給其他插件讀。"""

    def __init__(self, plugin):
        self._plugin = plugin

    async def events_since(self, cursor: int = 0, limit: int = 50) -> dict:
        log = self._plugin.events
        return log.since(cursor, limit) if log is not None else dict(cursor=0, events=[])

    async def room(self) -> dict:
        return self._plugin.public_room()
