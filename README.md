# 小屋世界（astrbot_plugin_cabin_world）

讓 AI 角色在一間像素小屋裡「有自己的生活」：領零用錢、去打工、釣魚、種花、存錢買家具，群友用 `/參觀` 就能看到小屋現在的樣子。**只裝這一個插件就能跑**，也能把你自己的插件或模型接成「生活來源」，或訂閱小屋發生的事（去睡、起床、買了家具……）。

> **致謝**：靈感與美術來自 **VADS** 的開源作品《小屋世界 Cabin World》（<https://github.com/BabyBus2022/cabin-world>）。讓 AI 角色在像素小世界裡有身體、打工、釣魚、存錢佈置家，這些點子是原作的；房子、家具、角色造型與動作圖也是 VADS 畫的（美術 CC BY 4.0，程式 MIT）。本插件依 CC BY 4.0 使用並修改了美術（縮放、裁切、重新組合），玩法改寫成 AstrBot／Discord 用的程式，沒有使用原作程式碼。原作的 Naiwa 店員圖不在授權範圍內，沒有使用。原作與 VADS 沒有參與、也沒有背書本插件。

## 功能

- **像素小屋**：`/參觀` 合成一張 960×640 的小屋照片（角色依活動換姿勢、家具照擺放位置畫、睡覺時關燈），另可輸出公開房間 JSON 給網頁用。
- **小帳本**：零用錢、點心與飲料費、打工薪水、存錢目標與家具採買，全部記在一個 SQLite 帳本，每日自動稽核餘額。
- **打工與釣魚**：水族角照護、顧小賣部、釣魚賣魚，按實際上班分鐘結薪；自由釣到的魚進隔夜水桶，可賣、可養、可做料理。
- **前院花圃**：兩塊花圃、三種種子，澆水、開花、收成、插花瓶，圖鑑收錄養過的魚和種到開花的花。
- **聊天接帳本**：群友聊到「存款、家具、小屋」這類關鍵字時，自動把一小段帳本摘要放進該次對話（暫時片段，不改人格）。
- **群組公告**：買到家具、存夠錢時可以在指定頻道主動說一聲。
- **生活來源三選一**：內建作息表、每天請模型排一次行程、或交給別的插件（見下）。
- **事件往外送**：以服務 `cabin-events` 提供，別的插件可以接話、發動態。

## 安裝

1. 需要 AstrBot **4.30.4 以上**（用到插件之間的服務機制）。
2. 把本資料夾放進 AstrBot 的 `data/plugins/`（或從插件市場安裝），重啟或在 WebUI 載入。相依套件只有 `Pillow`（`requirements.txt`）。
3. 不用設定就能跑：預設用內建作息，角色會自己起床、吃飯、打工、睡覺，帳本會自己累積。要讓群友看到，在 Discord 打 `/參觀`。

## 設定（WebUI 的插件設定）

| 設定 | 預設 | 說明 |
|---|---|---|
| `enabled` | 開 | 總開關。關閉後帳本 SQLite 仍保留，日後可接續 |
| `character_name` | 小屋主人 | 角色名，用在 `/參觀` 的提示文字 |
| `life_source_mode` | `builtin` | 生活來源：`builtin`／`llm`／`plugin`，見下一節 |
| `life_provider` | 空 | `llm` 模式用的模型（WebUI 下拉選單） |
| `life_source_plugin` | 空 | `plugin` 模式的來源插件，填「作者/插件名」 |
| `builtin_wake`、`builtin_sleep` | 07:30、23:30 | 內建作息的起床、睡覺時間（`HH:MM`） |
| `builtin_activities` | 見 WebUI | 內建作息白天輪流做的活動代碼清單 |
| `builtin_job_chance` | 50 | 內建作息每天排一班打工的機率（％） |
| `announce_umo` | 空 | 要公告買家具、存夠錢的群組，格式「機器人名:GroupMessage:頻道ID」（在該頻道打 `/sid` 可查）。留空＝不公告 |
| `announce_bought`、`announce_saved` | 內建句 | 公告句，`{name}` 是家具名；寫錯格式會退回內建句 |
| `announce_min_interval_min` | 60 | 不用接話閘門時，兩則公告至少相隔幾分鐘 |
| `announce_use_gate` | 關 | 有裝接話閘門就打開：一定經過閘門才發公告，閘門暫時找不到（例：重載中）先排隊，不會繞過 |
| `visit_cooldown_sec` | 60 | 同一頻道 `/參觀` 的冷卻秒數 |
| `chat_keywords` | 見 WebUI | 聊天命中這些詞（兩字以上）才附帳本摘要；空＝內建清單 |
| `room_basics` | 房間有床、書桌、魚缸和窗。 | 帳本摘要裡的固定家具那句 |
| `font_path` | 空 | 房間圖的字型檔；空＝自動找（Windows 微軟正黑體、Linux Noto Sans CJK），找不到中文會變方塊 |
| `economy` | 內建 JSON | 價格、薪水、額度、水桶與花圃參數，可只填想改的欄位，例如 `{"prices":{"painting":32}}`；錯誤設定會記警告並用預設值 |
| `phase2_enabled` | 開 | 水桶、花圃、搬家具；關閉後回到第一期玩法，資料仍保留 |
| `plan_hook_enabled` | 開 | 行程選項、採買、上班取樣與結算 |
| `chat_inject_enabled`、`visit_enabled`、`public_enabled`、`announce_enabled` | 開 | 各功能單獨開關 |

資料放在 `plugin_data/astrbot_plugin_cabin_world/`：`cabin_world.sqlite3`（唯一帳本）、`public_room.json`（約每五分鐘覆寫）、`events.jsonl`（事件，最近 500 筆）、`life_plan_llm.json`（`llm` 模式當天的行程）、`visit.png`（參觀時重產）。

### 接話閘門（選用）

如果你另外裝了「接話閘門」類的插件（需提供 `can_speak`、`reserve_proactive` 兩個公開方法），請打開 `announce_use_gate`，公告會先過閘門的額度；關著時直接送，靠 `announce_min_interval_min` 擋頻率。確定沒送出（含重載中斷）會放回佇列下次再講，結果不明則不重送，避免講兩次；超過 12 小時的公告就不講了。

## 生活來源三種模式

小屋世界每分鐘問一次「現在在做什麼」，需要四個東西：**活動**（`idle`、`meal`、`job_shop`、`practice_song`……）、**地點**（在家或外出）、**心情**（一兩個字）、**一句備註**。來源由 `life_source_mode` 決定：

- **`builtin`（預設）**：內建作息表加隨機活動，**不花模型費用**。睡覺與三餐固定，其餘醒著的時間用「日期的 sha256」當種子切段、從 `builtin_activities` 挑活動，所以同一天重開機結果一樣。活動代碼可用：`idle`、`nap`、`meal`、`fish`、`feed_fish`、`water_plant`、`shower`、`soak`、`read_comic`、`practice_song`、`diary`、`walk`、`swim`、`watch_fish`、`play_game`、`garden_water`，打工用 `job_shop`、`job_aquarium`、`job_fishing`（一天最多一班，60～120 分鐘）。這個模式下沒有 AI 做買賣決定，小屋照備援規則：存錢目標連續買得起超過三天就自動買。
- **`llm`**：設定 `life_provider`。每天第一次需要時請該模型排一次全天行程（**一天一次呼叫**），回傳必須是 JSON 陣列、只允許已知活動代碼與 `HH:MM` 時間、不可重疊、打工最多一班，任何一格不對整份不收；通過後存檔，重開機不重排。失敗最多再試一次，之後當天退回 `builtin` 並記警告。
- **`plugin`**：設定 `life_source_plugin`（例：`someone/astrbot_plugin_my_life`）。小屋世界用 AstrBot 服務機制取對方提供的 `life-source`，對方重載後會自動重取。過渡期備援：沒有服務時改讀對方插件的舊式同步公開方法 `life_now()`、`plan_today()`；都拿不到就讓生活狀態留空（不退回 `builtin`，免得登記假打工、發薪、自動採買或送假事件），等對方恢復。

任何模式拿不到資料都不會中斷，只會降級到內建作息並在日誌留一次警告。

## 用自己的插件當生活來源

在你的插件的 `initialize()` 裡提供 `life-source` 服務即可。最小可跑範例：

```python
from typing import Protocol

from astrbot.api.star import Context, Star, service_contract


@service_contract("life-source")
class CabinLifeSource(Protocol):
    async def now(self, ts: float) -> dict: ...
    async def plan_today(self, day: str) -> dict: ...


class MyLife:
    async def now(self, ts: float) -> dict:
        # 必回四欄：activity、place、mood、note
        return dict(activity="practice_song", place="home", mood="開心", note="練新歌")
        # 選填：asleep(bool)、label(給人看的活動名)、t(資料時間，epoch 秒)、object(家具代碼)、weather(dict)

    async def plan_today(self, day: str) -> dict:
        # 沒有行程就回 {}；有的話格式如下（打工要帶 place、object 才會算班）
        return {"day": day, "source": "mine", "items": [
            {"start": "10:00", "end": "11:30", "use": "job_shop", "place": "shop", "object": "counter", "label": "顧小賣部"},
        ]}


class MyLifePlugin(Star):
    def __init__(self, context: Context):
        super().__init__(context)

    async def initialize(self):
        self.context.service.provide((CabinLifeSource, MyLife()))
```

然後在小屋世界設定 `life_source_mode = plugin`、`life_source_plugin = 你的作者/你的插件名`。

契約說明：

- `now(ts)` 必回 `activity`（活動代碼，未知代碼會被當成一般在家活動）、`place`（`home` 或外出地點，例如 `shop`、`park`）、`mood`、`note`（可空字串）。`asleep` 有給就以它為準，沒給才用 `label` 是否為「睡覺」判斷。`label` 沒給就用內建活動名。`object`、`weather` 等其餘欄位原樣保留給小屋用。
- `t` 是這筆資料的時間，如果距離現在超過 2 分鐘，小屋會當成「來源讀不到」，那一輪不採信。
- `plan_today(day)` 的 `day` 是 `YYYY-MM-DD`；`items` 每格要有 `start`、`end`（`HH:MM`）、`use`，打工另外要 `place`、`object` 與小屋的打工定義相同（`job_shop`＝`shop`/`counter`、`job_aquarium`＝`shop`/`aquarium`、`job_fishing`＝`park`/`pier`）。
- 服務方法只能是 `async`。

## 訂閱小屋事件（`cabin-events`）

小屋世界提供服務 `cabin-events`：

```python
async def events_since(cursor: int = 0, limit: int = 50) -> dict
# {"cursor": int, "events": [{"id": int, "t": float, "kind": str, "data": dict}]}
async def room() -> dict   # 跟 public_room() 同內容
```

| kind | 何時送 | data |
|---|---|---|
| `sleep`、`wake` | 生活來源的睡著狀態翻轉 | 空 |
| `bought` | 買了家具 | `item`：家具代碼 |
| `saved` | 存夠錢可以買目標家具 | `item`：家具代碼 |
| `shift_start`、`shift_end` | 打工開始、結束 | `use`：打工代碼 |
| `caught_fish` | 釣到魚（含舊鞋） | `count`、`fish`（魚種名稱清單） |

事件只放代碼與數字，不含任何群友資料；存在 `events.jsonl`，只留最近 500 筆，id 單調遞增，重開機不重複。訂閱者自己記住 `cursor`，下次帶回來就只拿到新的事件。範例：

```python
import asyncio

from astrbot.api import logger
from astrbot.api.star import Context, Star

CABIN = ("emily4027/astrbot_plugin_cabin_world", "cabin-events")


class MyListener(Star):
    def __init__(self, context: Context):
        super().__init__(context)
        self.cursor, self.task = 0, None

    async def initialize(self):
        self.task = asyncio.create_task(self._poll())

    async def terminate(self):
        if self.task:
            self.task.cancel()

    async def _poll(self):
        while True:
            try:  # 每次才取服務（對方重載後舊 handle 會失效，重取即可）
                handle = await self.context.service.require(*CABIN, timeout=0)
                page = await handle.events_since(self.cursor, 50)
                for event in page["events"]:
                    logger.info(f"小屋事件：{event['kind']} {event['data']}")
                self.cursor = page["cursor"]  # 實際使用請把 cursor 存檔
            except Exception:
                pass  # 小屋世界沒載入或剛重載：下一輪再試
            await asyncio.sleep(30)
```

## 進階：讓你的 AI 決定買什麼

排行程的插件可以呼叫 `plan_extension(date, now)` 取得當天的採買候選與提示，再用 `plan_picked(date, raw, source)` 交回模型的原始 JSON（`source` 用 `ai` 或 `fallback`）。第二期的決定放在行程 JSON 末尾的物件，例如 `{"buy":"","fish":{"鯉魚":"keep"},"plant":{"seed":"seed_cosmos","plot":0},"flowers":{"1":"vase"},"move":{"item":"desk_lamp","pos":2},"clear":[]}`，各欄獨立驗證，並和採買、庫存、收支在同一筆 SQLite 交易提交。其他公開方法（`public_room`、`wallet_status`、`ledger_summary`、寵物魚與釣魚紀錄等）都是同步方法，可由同一程序內的其他插件呼叫。

## 玩法細節

- 起始 20 元，每日零用錢 5 元；打工每天最多一班、每週最多四班，按實際上班分鐘結薪（達標 80% 全薪、40% 半薪）。
- 自由釣到的魚進隔夜水桶，隔天可半價賣出（每日有上限）、留作缸友（預設三尾）或做成料理抵點心。
- 花圃：波斯菊、向日葵、繡球花，每滿 24 小時結算生長，每日首次澆水或下雨補水，乾滿 48 小時枯萎；花可留在花圃、賣掉或插花瓶。
- 每天可以免費移動一件已擁有的家具（每件有三個擺放位置，任何組合都不重疊）。
- 重載後以帳本接著取樣，已進帳的薪水與零用錢不會重領；每天 00:05 起第一次更新會稽核前一日的收支。

## 離線驗證

在插件目錄執行 `python -m pytest -q tests`。

## 授權

- **程式**：MIT（見 `LICENSE`，作者 emily4027）。
- **`assets/` 原版美術**（房子、家具、角色姿勢）：VADS 的《小屋世界 Cabin World》，**CC BY 4.0**，本插件已縮放、裁切、重新組合；授權說明見 `assets/LICENSE-NOTES_CabinWorld.md`，請保留。前院花圃、花、花瓶、河魚、澆水壺、飲水機為另外生成的新圖。`/參觀` 圖右下角的署名請保留。
- **AI 娘角色包與大肥魚圖**（若隨版附帶）：**CC BY-NC-SA 4.0**（可以用、可以改，不能商用，改了要用同樣授權），署名：造型 ZipZipPipe（DeepSeek 娘再加上善無形），場景 VADS。與上面程式的 MIT 授權分開。
- **商標聲明**：GPT、Gemini、Claude、DeepSeek 等名稱屬各自公司所有；這裡的角色是社群同人的擬人角色，與各公司官方無關。
