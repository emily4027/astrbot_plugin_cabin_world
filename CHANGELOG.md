# 版本紀錄

## 0.5.1（2026-12-17）
- 配合插件市場審核：logger 一律從 `astrbot.api` 匯入，拿掉 Python 內建 logging 的回退寫法（`delivery.py`、`life_source.py`）。功能不變。

## 0.5.0（2026-12-17）早期公開版
- **一裝就能用**：不再需要任何其他插件。新增 `contracts.py`（服務契約）、`life_source.py`（生活來源）、`events.py`（事件紀錄）、`delivery.py`（內嵌的主動發訊，原本借用共用副本）。
- **生活來源三選一**（設定 `life_source_mode`）：`builtin`（預設，內建作息表加隨機活動，同一天結果固定、不花錢）、`llm`（每天第一次請 `life_provider` 排一次全天行程，嚴格驗證後存檔，失敗退回 builtin）、`plugin`（`life_source_plugin` 指定的插件提供 `life-source` 服務；過渡期備援讀它舊的同步 `life_now()`／`plan_today()`；都拿不到就留空、不退回 builtin，免得記假打工與假事件）。
- **事件往外送**：提供 `cabin-events` 服務（`events_since(cursor, limit)`、`room()`），事件有 `sleep`、`wake`、`bought`、`saved`、`shift_start`、`shift_end`、`caught_fish`，存在 `events.jsonl`（留最近 500 筆，id 不重複）。
- 接話閘門改成選用（設定 `announce_use_gate`，預設關）：關著時直接送公告，用 `announce_min_interval_min`（預設 60 分鐘）當冷卻；打開時一定經過閘門預約額度，閘門暫時找不到就排隊，不繞過。
- 服務名照 AstrBot 規定用小寫 kebab-case：`life-source`、`cabin-events`（底線會讓提供方插件載入失敗）。生活來源路徑改變時記一行日誌（例：`service → legacy` 表示服務掉了）。
- 審查修正：events.jsonl 尾端截在中文字中間也不會讓插件起不來；llm 模式並發時只呼叫模型一次；events.jsonl 最後一行沒換行時先補換行；服務路徑在帳本還沒有釣魚紀錄時也讀來源插件的舊 `fishing_status`。
- 新設定：`character_name`（預設「小屋主人」，用在 /參觀 提示）、`life_source_mode`、`life_provider`、`life_source_plugin`、`builtin_wake`、`builtin_sleep`、`builtin_activities`、`builtin_job_chance`、`announce_min_interval_min`。
- 程式裡不再寫死別的插件名稱（生活插件的資料夾名改由 `life_source_plugin` 推出）。
- 新增 `LICENSE`（MIT）、重寫 `README.md`、`metadata.yaml` 要求 AstrBot `>=4.30.4`、`export.json`。
- 升級注意：預設生活來源變成 `builtin`。原本接別的生活插件的安裝要把 `life_source_mode` 設成 `plugin`、`life_source_plugin` 填對方「作者/插件名」。

## 0.4.5（2026-12-16）
- 拆層第 5 階段（原地去寫死）：聊天關鍵字 `chat_keywords`、帳本房間固定句 `room_basics`、群組公告句 `announce_bought`／`announce_saved`、字型 `font_path` 改設定，預設都等於原值，行為不變。
- 本插件沒有角色字樣，也不直接讀別人的檔案（讀生活、閘門都走公開方法），這階段不另做服務。
- 回滾：還原該階段前的備份（插件資料夾＋設定）後重載。

## 0.4.4（2026-12-16）
- 聊天帳本摘要改放暫時片段（`extra_user_content_parts`，標 temp），不再加進 system prompt：不改人格，也不讓前綴快取落空。
- 關鍵字收窄成兩字以上的詞（拿掉錢、買、擺、花、目標等單字），「花時間」「買不到」不再觸發；加帳本、飲水機。
- 摘要的小魚名字改讀實際名字（沒有就寫「小魚」），不再寫死「泡泡」。

## 0.4.3（2026-12-16）
- 房間圖畫出飲水機（新圖 xj-water-dispenser.png，Codex 生圖、三方評分後使用者選 2 號木色飾邊；原創素材，不屬 Cabin World）：新格位 kitchen，放在客廳相簿櫃右邊、窗戶左邊的牆邊（482,277），三個位置都在原地。check_layout 重疊 0、網站與參觀圖比對 500 種不同 0。
- 使用者 12/16 給 7 元（帳本 gift）湊錢買飲水機。

## 0.4.2（2026-12-16）

- 新增家具「飲水機」（`water_dispenser`，kitchen 格位，預設 20 元，不附活動），沒擁有且買得起時排在採買候選第一個；生活插件偵測到擁有後，口渴會自動喝白開水。舊設定缺價格鍵時沿用預設值。

## 0.4.1（2026-12-15）

- 背景主動發訊改用共用 `_shared_delivery.py`（repo shared/delivery.py 的同步副本），刪掉自帶 delivery.py。回執一律嚴格判定（Discord message_id 要是正整數）、無附圖不帶 files=、記錄前綴自動是插件名。

## 0.4.0（2026-12-15）

- 釣魚紀錄從生活插件搬進小屋世界（`fishing.py`，帳本 kv `fishing_log`），公開 `fishing_available`、`record_fishing`、`fishing_status`、`fishing_daily`、`import_fishing`；`_tick` 讀自己的漁獲，帳本還沒有紀錄（生活尚未搬家）才退回讀生活。

## 0.2.1（2026-12-15）

- 魚缸畫出生活插件養的寵物魚（例：藍飯飯）：`/參觀` 讀生活插件 `fish_status()`，網站讀近況頁 `pets.fish`，有名字才畫，固定在缸中間；圖用原版小鯨魚家的藍魚。缸友位置微調，四隻加寵物魚不重疊。

## 0.2.0（2026-12-14）

- 自由漁獲進隔夜水桶，可選擇賣、養或吃。加入缸友容量、賣魚額度與自煮料理抵點心。
- 新增兩格前院花圃、三種種子、雨天與活動澆水、開花收成、花瓶和公開圖鑑。
- 排行程決定可每天移動一件家具，並得到水桶、花圃及前一天結果提示。
- `public_room` 增加家具位置、花圃、缸友、花瓶和圖鑑。加入第二期回歸測試與兩種 28 天日程模擬。
- 設 `phase2_enabled=false` 可回第一期行為，保留 SQLite 資料。
- 畫面改用原版 Cabin World 美術（VADS，CC BY 4.0，已縮放、裁切、重新組合；署名印在 /參觀 圖右下角），960×640。她依活動換姿勢與朝向（坐電腦椅側面打字、背對看書櫃、坐沙發、睡覺被子蓋到肩膀），站位跟著家具位置走；每件家具 3 個擺放位置，任何組合都不重疊（`docs/notes/cabin_world/tools/check_layout.py`）。前院花圃、三種花四階段、花瓶、河魚、澆水壺為 Codex 生圖的原創素材。
- 聊天帳本摘要加花圃、花瓶、缸友與水桶；關鍵字加花、種子、魚缸等。
- 修正（Codex 審查）：生活快照過期時漁獲不再漏記；排行程等待期間才開的花留到下次決定；參觀照與網站一律看 `room.use` 決定姿勢。

## 0.1.0（2026-12-14）

- 新增小屋帳本、每日零用、行程消費、三種工作、漁獲處置與帳本稽核。
- 新增行程採買、存錢目標、家具格位、家具活動及接話閘門宣布。
- 新增小屋聊天摘要、`/參觀`、公開房間資料與 28 天經濟模擬。
- Codex 審查 7 項全修：點心不重複扣、班照原始長度結薪、公開進度 25% 一級、公告先問閘門並看 Discord 回執、t 只在內容變動時更新。
- 回滾：設定 `enabled`=false（帳本保留）；或在 WebUI 停用插件。
