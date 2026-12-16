"""小屋世界的服務契約（AstrBot 4.30.4 起的 `@service_contract`；只放 async 方法）。

- `life-source`：由別的插件提供，小屋世界來讀「她現在在做什麼」（生活來源，設定 life_source_mode=plugin）。
- `cabin-events`：由小屋世界提供，別的插件訂閱小屋發生的事。

AstrBot 太舊（沒有 service_contract）時 `AVAILABLE` 為 False，契約仍能 import，只是不註冊服務。
"""

from typing import Protocol

try:
    from astrbot.api.star import service_contract

    AVAILABLE = True
except ImportError:  # AstrBot < 4.30.4、離線測試
    AVAILABLE = False

    def service_contract(name):
        return lambda cls: cls


@service_contract("life-source")
class CabinLifeSource(Protocol):
    """生活來源：由其他插件實作，`provide((CabinLifeSource, impl))`。"""

    async def now(self, ts: float) -> dict:
        """現在的狀態。必回：
        activity 活動代碼（例 idle／meal／job_shop／practice_song；未知代碼當一般在家活動）、
        place 地點代碼（home 或外出地點，例 shop／park）、mood 一兩個字的心情、note 一句備註（可空）。
        選填：asleep(bool)、label(給人看的活動名)、t(資料時間，epoch 秒)、
        object(家具／物件代碼)、weather(dict 或 None)，其餘欄位原樣帶過去。
        """
        ...

    async def plan_today(self, day: str) -> dict:
        """今天的行程：{"day": "YYYY-MM-DD", "source": str,
        "items": [{"start": "HH:MM", "end": "HH:MM", "use": 活動代碼, "place": 地點, "object": 物件, "label": ...}]}；沒有就回 {}。
        """
        ...


@service_contract("cabin-events")
class CabinEvents(Protocol):
    """事件往外送：由小屋世界提供。"""

    async def events_since(self, cursor: int = 0, limit: int = 50) -> dict:
        """回 {"cursor": int, "events": [{"id": int, "t": float, "kind": str, "data": dict}]}；
        下次把回傳的 cursor 帶回來就只拿新事件。kind：sleep、wake、bought、saved、shift_start、shift_end、caught_fish。"""
        ...

    async def room(self) -> dict:
        """跟 public_room() 同內容。"""
        ...
