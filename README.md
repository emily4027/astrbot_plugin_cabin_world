<div align="center">

<img src="logo.png" width="128" alt="肥魚谷物語圖示">

# 肥魚谷物語

**讓你的 AI 角色住進像素小屋，自己上班、存錢、交鄰居、過節**

[![AstrBot](https://img.shields.io/badge/AstrBot-%E2%89%A54.30.4-4A90D9)](https://github.com/AstrBotDevs/AstrBot)
[![Python](https://img.shields.io/badge/Python-3.12%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![實測：Discord、網頁聊天](https://img.shields.io/badge/%E5%AF%A6%E6%B8%AC-Discord%20%7C%20%E7%B6%B2%E9%A0%81%E8%81%8A%E5%A4%A9-5865F2?logo=discord&logoColor=white)](#可以用在哪些平台)
[![程式授權：MIT](https://img.shields.io/badge/%E7%A8%8B%E5%BC%8F-MIT-3DA639)](LICENSE)
[![角色圖授權：CC BY-NC-SA 4.0](https://img.shields.io/badge/%E8%A7%92%E8%89%B2%E5%9C%96-CC%20BY--NC--SA%204.0-E08A3C)](#授權)

</div>

> 原名「小屋世界」，1.0.0 起改名，避免跟原作撞名。插件 ID、資料夾、設定和存檔都沒變，直接更新就好。

讓 AI 角色在一間像素小屋裡「有自己的生活」：領零用錢、去打工、釣魚、養魚、種花、存錢買家具，群友用 `/參觀` 就能看到她現在的樣子。鎮上還有三位鄰居會自己過日子，而你的角色只知道她看到或聽說的事。

**只裝這一個插件就能跑，過日子不花模型費用。** 也能把你自己的插件或模型接成「生活來源」，或訂閱小屋發生的事（去睡、起床、買了家具……）。

![從剛搬進來、買齊家具，到澆花、去公園、去海邊釣魚、睡覺](docs/demo/day.webp)

<sub>圖是用插件本身的繪圖程式、範例狀態畫的，跟聊天室裡 `/參觀` 收到的一樣。場景：Cabin World by VADS（CC BY 4.0）｜角色：ZipZipPipe、上善無形（CC BY-NC-SA 4.0）</sub>

## 怎麼玩（先看這段）

**這是「看她過日子」的插件，不是自己操作角色的遊戲**：沒有遊戲視窗，也不用 WASD 或滑鼠控制，都在聊天室裡玩。

1. 打 `/參觀` 看她現在在哪、在做什麼；打 `/鎮上` 看小鎮地圖和鄰居。
2. 叫她的名字問「你在幹嘛」，她會照真實狀態回答，再貼一張圖。
3. 打工、存錢、買家具、交鄰居都由她自己來。隔幾個小時再看，她可能已經換地方了。

> **致謝**：靈感與美術來自 **VADS** 的開源作品《小屋世界 Cabin World》（<https://github.com/BabyBus2022/cabin-world>）。讓 AI 角色在像素小世界裡有身體、打工、釣魚、存錢佈置家，這些點子是原作的；房子、家具、節日擺飾也是 VADS 畫的（美術 CC BY 4.0，程式 MIT）。本插件依 CC BY 4.0 使用並修改了美術（縮放、裁切、重新組合），玩法改寫成 AstrBot／Discord 用的程式，沒有使用原作程式碼。原作的 Naiwa 店員圖不在授權範圍內，沒有使用。原作與 VADS 沒有參與、也沒有背書本插件。

## 只裝這一個插件，會發生什麼

裝好就有完整的小屋生活，不用接別的插件，也不花模型費用：

- **作息**：起床、吃飯、睡覺、在家做事、出門散步；週六晚餐上餐廳吃（作息沒有晚餐時段就不去）。
- **打工**：顧小賣部、電玩城、湯屋領薪水，每天另有零用錢。想買的家具越多，排的班越多。沒打工時可以去海邊擺攤，賣貝殼小物和釣到的魚。
- **花錢**：存夠了自動買家具（共 8 件，大約一個月買齊），平常買種子、點心、飲料；家具買齊後把多的錢花在餐廳和貼紙這類小東西。
- **釣魚與養魚**：平常在公園碼頭釣，偶爾去海邊釣（釣到的魚一樣）。沒養過的魚留在魚缸，其他賣掉或做成料理；還有一條每天會餵的寵物魚（名字用 `pet_fish_name` 改）。
- **種花**：自己買種子、每天澆水，開花插花瓶、賣掉或留在花圃，湊圖鑑；窗邊另有一盆小花。
- **搬家具**：每週六換一次擺設。
- **當地時間與天氣（選填）**：填一個城市，她就照那裡的時間、天氣過日子，見「所在地」。
- **鄰居**：會碰面、會來家裡，她也會去鄰居家串門子（不想要可以關掉 `town_enabled`）。
- **直接問她**：「你現在在哪」「你在幹嘛」，她會照真實狀態回答，再貼一張圖。也可以打指令 `/參觀` 看她在的地方（在家看小屋，出門就看公園、店裡、海灘……）、`/鎮上` 看小鎮地圖；聊天提到存款、家具、鄰居時會附上資料；買到家具可以在頻道說一聲（要填頻道，睡覺時不發，醒來再說）。

**想要更像她自己決定？** 這些決定預設由規則和機率做，同一天結果固定。`llm` 模式讓模型排每天的活動，買賣、種花仍照規則。要連買什麼、種什麼都由你的 AI 決定，就接成生活來源插件（`plugin` 模式），那時規則完全不插手。留在內建作息、由別的插件呼叫 `plan_picked` 決定也可以：規則會自動讓開三天，之後每次呼叫重新計算。見「用自己的插件當生活來源」與「進階：讓你的 AI 決定買什麼」。

## 小鎮鄰居（預設開）

鎮上有 GPT 娘、Gemini 娘、Claude 娘（不想要就關掉 `town_enabled`）。她們每天有自己的行程，會碰面、吃飯、拌嘴，也會來你角色打工的店、到家裡坐坐，或跑來轉述別處發生的事。

- **她只知道她看到或聽說的**：每件事都記著誰在場。她不在場、也沒人告訴她的事，不會放進給模型的資料。
- **過日子不花模型費用**：全靠規則、機率和事先寫好的句子，也不會主動發訊息。所以不會有全新的劇情。聊天回覆仍然用你自己的模型。
- **每個人的小鎮會長得不一樣**：鄰居的交情每天累積，會影響之後的行程。同一份存檔、同一天，重開機結果不變。
- **看地圖**：打 `/鎮上` 會回一張小鎮地圖，標出每個人現在在哪、在做什麼。`/參觀` 畫她在的地方：在家畫小屋；去公園、小賣部、電玩城、湯屋、餐廳、海灘或鄰居家，就畫那裡。同在那裡的鄰居會一起入鏡。她睡覺時只畫小屋。
- **在聊天裡問**：例如「昨天鎮上有什麼八卦？」「Claude 娘今天在幹嘛？」。單純講「Claude 寫的程式」不會觸發。
- **模型不同，聽話程度不同**：問到她沒看到的事，資料裡會請模型說不知道，但小模型仍可能自己編。2026-12-22 試問：DeepSeek flash 在「她沒看到的時段」「今天有沒有遇到」「昨晚的八卦」「昨天見過誰」四題各 5 次，20 次都答對；本機 8B 小模型（qwen3-vl）仍常常亂猜，或把見過的說成沒看到。建議聊天用大一點的模型。
- 公開房間資料會多一個 `town` 欄位，只有角色、地點、活動代碼。
- GPT、Gemini、Claude 等名稱屬各家公司，這裡是社群同人擬人角色，跟官方無關。圖的授權見文末。

## 過節

節日會多排應景的事，小屋跟著布置：提早幾天先擺一點，慢慢變多，當天擺滿，過幾天她自己收。內建三天，不花模型：

| 日期 | 當天做什麼 | 布置多久 |
|---|---|---|
| 12/25 聖誕節 | 布置家裡、買蛋糕、跟鄰居一起慶祝、拆禮物 | 12/20 開始布置，12/27 下午收 |
| 12/31 跨年夜 | 買煙火、泡湯、跟鄰居一起倒數看煙火（那天會晚睡） | 12/29 開始布置 |
| 1/1 元旦 | 看新年第一天的海、去鄰居家串門子 | 1/3 下午收 |

- 想加生日、春節、中秋：在設定「節日表」加一行，例如 `3/14｜生日｜生日蛋糕｜10:30 買蛋糕、15:00 拆禮物、19:30 跟鄰居一起吹蠟燭`。農曆節日寫 年/月/日，每年改一次。
- 布置幾天寫在最後一格：`前 5 天、後 2 天`，前後各最多 14 天，只寫一邊也行；不寫這格就只有當天布置。布置期間才裝插件，會直接擺出那天該有的樣子。自己寫了「收拾家裡」又寫「後 2 天」，她會收兩次，留一個就好。
- 不想過節：把節日表清空。
- 日期照 AstrBot 那台電腦的時區算。Docker 常是 UTC，請把時區設成你的（例：環境變數 `TZ=Asia/Taipei`），不然倒數會差幾個小時。
- 那段時間 AstrBot 沒開，就不會補過。
- 跟鄰居一起的活動要開著小鎮。蛋糕和煙火從她的存款扣，不夠就當鄰居一起出。
- 生活來源選 `plugin` 時不看這份表，照你接的插件（見下面「用自己的插件當生活來源」的 `festival_today`）。

## 怎麼看她現在在做什麼

**用講的**（要叫到她：提到名字、@ 她、回覆她的訊息，或私訊）：

| 你說 | 她怎麼回 |
|---|---|
| 「你現在在哪邊」「你在幹嘛」「你在家嗎」 | 用自己的話回答，再貼她在的地方：在家貼小屋，出門貼那裡的實景（沒有場景圖的地方貼小鎮地圖） |
| 「我想看看你的小屋」 | 貼小屋，她出門也一樣 |
| 「看一下小鎮地圖」 | 貼小鎮地圖 |

- 整句都在問她「現在」才算。「小明在哪」「你在哪買的」「你昨天在哪」「你在幹嘛一直貼圖」都不會觸發；沒叫她、也沒說「你」的「現在在哪」也不算，那多半在問別的東西。
- 除了設定裡的名字，AstrBot 的喚醒詞（例如暱稱）也算她的名字。
- 回覆別人的訊息、或同時 @ 了別人時，不會當成在問她。「你在幹嘛啦」這種像在唸她的，只回話不貼圖。
- 同一個聊天室 10 分鐘內只貼一次圖（`now_picture_cooldown_min` 可改），其他時候只用文字回答。貼圖和文字各有開關（`now_picture_enabled`、`now_inject_enabled`）。
- 目前聽得懂繁體和簡體中文。
- 要 AstrBot 真的回話才會貼圖：群組裡請把角色名也加進 AstrBot 的喚醒詞，或直接 @ 她。關掉 `visit_enabled` 也會一起停掉貼圖。

![/鎮上 的小鎮地圖：看得到每個人在哪、在做什麼](docs/demo/town.webp)

**打指令**：`/參觀`、`/鎮上`。斜線是 AstrBot 的喚醒詞，可以換成你自己設的，例如「小魚 參觀」。

## 可以用在哪些平台

不限 Discord。所有功能只用 AstrBot 共通的收發方式，有接上 AstrBot、能傳圖片的平台都應該能用。

- **實測過**：Discord、AstrBot 內建的網頁聊天。
- **還沒實測**：Telegram、LINE、QQ、Slack、KOOK 等。遇到問題歡迎回報。
- 主動公告（買到家具）要平台允許機器人主動發訊息；不允許的平台就把 `announce_umo` 留空。

## 其他功能

- **像素小屋**：`/參觀` 合成一張 960×640 的照片。角色依活動換姿勢，家具照位置畫，睡覺關燈。鄰居來家裡，也會畫進去。聖誕樹這類大擺飾會擺在客廳正中，擋到的相簿櫃先搬到旁邊，收掉再回原位。
- **出門看得到實景**：公園、小賣部、電玩城、湯屋、餐廳、三位鄰居的家都有場景圖，她打工時每半小時換一種工作（收銀、補貨、掃地……）。
- **海灘**：她去擺攤、看海、釣魚、跨年看煙火、元旦看日出時，`/參觀` 改畫海灘。攤子會隨擺攤次數升級，鄰居在那裡散步、擺攤也看得到。
- **小帳本**：零用錢、薪水、存錢目標、採買都記在一個 SQLite 帳本，每天自動核對餘額。
- **照時數算薪水**：`wages` 是一小時多少錢，照排班長度算，最少算一小時、最多兩小時，再有一點隨機加減；上滿八成領全薪，四成領一半。
- **生活來源三選一**：內建作息、每天請模型排一次、或交給別的插件。
- **事件往外送**：用服務 `cabin-events` 提供，別的插件可以接話、發動態。

## 安裝

1. 需要 AstrBot **4.30.4 以上**（用到插件之間的服務機制）。
2. 從插件市場搜尋「肥魚谷物語」安裝，或把本資料夾放進 AstrBot 的 `data/plugins/`，再到 WebUI 載入。相依套件為 `Pillow` 和 `tzdata`。
3. 不用設定就能跑。想看小屋，叫她的名字問「你在哪」，或打 `/參觀`。
4. 在插件設定把 `character_name` 改成你的角色名。

## 所在地（選填）

在 WebUI 的「所在地」（`home_place`）填 `東京`、`高雄,台灣` 或 `35.68,139.77`（緯度,經度）。常見城市直接對照（繁體、簡體都可以），其他的優先選人口最多的同名城市；存檔後請看一眼日誌的「所在地」，名稱、國家、時區不對就改填英文城市名、「城市,國家」或座標。留空沿用電腦時間，不連網查地點或天氣，也不用 IP 定位。使用外部生活來源（`plugin`）時忽略這格。

內建和 `llm` 模式會把城市名送去查詢，再用小數兩位的座標約每 90 分鐘更新天氣。直接填座標會跳過地名查詢。地點和天氣快取存在本機，問她近況時模型會收到當地名稱、時間和氣溫等資料。公開房間只多顯示「雨」「多雲」等天氣文字。查不到地點時暫用電腦時間，天氣更新失敗最多沿用六小時。

天氣資料來自 [Open-Meteo](https://open-meteo.com/)（[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)，免費免金鑰服務限非商用），地名資料來自 [GeoNames](https://www.geonames.org/)。

## 設定（WebUI 的插件設定）

| 設定 | 預設 | 說明 |
|---|---|---|
| `enabled` | 開 | 總開關。關閉後帳本 SQLite 仍保留，日後可接續 |
| `character_name` | 小屋主人 | 角色名，用在 `/參觀` 的提示文字、`/鎮上` 地圖與小鎮事件 |
| `home_place` | 空白 | 所在地：城市、`城市,國家` 或 `緯度,經度`；留空照電腦時間、不連網 |
| `life_source_mode` | `builtin` | 生活來源：`builtin`／`llm`／`plugin`，見下一節 |
| `life_provider` | 空 | `llm` 模式用的模型（WebUI 下拉選單） |
| `life_source_plugin` | 空 | `plugin` 模式的來源插件，填「作者/插件名」 |
| `builtin_wake`、`builtin_sleep` | 07:30、23:30 | 內建作息的起床、睡覺時間（`HH:MM`） |
| `builtin_activities` | 見 WebUI | 內建作息白天輪流做的活動代碼清單。打工有 `job_shop`、`job_arcade`、`job_onsen`、`job_fishing`，擺攤是 `job_stall` |
| `pet_fish_name` | 泡泡 | 寵物魚的名字，已經有名字就不改 |
| `town_enabled` | 開 | 小鎮鄰居。過日子不花模型費用 |
| `town_keywords` | 見 WebUI | 聊天提到這些詞（繁簡都算）才附鎮上見聞；空＝內建清單 |
| `festivals` | 聖誕節、跨年夜、元旦 | 節日表，寫法見「過節」；清空就是不過節 |
| `builtin_job_chance` | 50 | 內建作息每天去打工的機率（％）。還有家具想買時會自動提高，想買的多就一天兩班；填 0 完全不打工 |
| `announce_umo` | 空 | 要公告買家具、存夠錢的群組，格式「機器人名:GroupMessage:頻道ID」（在該頻道打 `/sid` 可查）。留空＝不公告 |
| `announce_bought`、`announce_saved` | 內建句 | 公告句，`{name}` 是家具名；寫錯格式會退回內建句 |
| `announce_min_interval_min` | 60 | 不用接話閘門時，兩則公告至少相隔幾分鐘 |
| `announce_use_gate` | 關 | 有裝 `astrbot_plugin_wake_gate` 才打開：一定經過閘門才發公告，閘門暫時找不到（例：重載中）先排隊，不會繞過 |
| `now_inject_enabled`、`now_picture_enabled` | 開 | 問「你在哪」「你在幹嘛」時給模型真實狀態、回完貼圖。自己的生活來源插件已經會附近況的，關掉前者 |
| `now_picture_cooldown_min` | 10 | 同一個聊天室隔幾分鐘才再貼一次圖 |
| `visit_cooldown_sec` | 60 | 同一頻道 `/參觀`、`/鎮上` 的冷卻秒數（各算各的） |
| `chat_keywords` | 見 WebUI | 聊天命中這些詞（兩字以上，繁簡都算）才附帳本摘要；空＝內建清單 |
| `room_basics` | 房間有床、書桌、魚缸和窗。 | 帳本摘要裡的固定家具那句 |
| `font_path` | 空 | 房間圖的字型檔；空＝自動找（Windows 微軟正黑體、Linux Noto Sans CJK），找不到中文會變方塊 |
| `economy` | 內建 JSON | 價格、薪水、額度、水桶與花圃參數，可只填想改的欄位，例如 `{"prices":{"painting":32}}`；錯誤設定會記警告並用預設值 |
| `phase2_enabled` | 開 | 水桶、花圃、搬家具；關閉後回到第一期玩法，資料仍保留 |
| `plan_hook_enabled` | 開 | 行程選項、採買、上班取樣與結算 |
| `chat_inject_enabled`、`visit_enabled`（`/參觀` 與 `/鎮上`）、`public_enabled`、`announce_enabled` | 開 | 各功能單獨開關 |

資料放在 `plugin_data/astrbot_plugin_cabin_world/`：`cabin_world.sqlite3`（唯一帳本）、`public_room.json`（約每五分鐘覆寫）、`events.jsonl`（事件，最近 500 筆）、`life_plan_llm.json`（`llm` 模式當天的行程）。

### 接話閘門（選用）

目前只認資料夾名是 `astrbot_plugin_wake_gate` 的插件（要有 `can_speak`、`reserve_proactive` 兩個公開方法），而它還沒有公開版，所以一般請保持 `announce_use_gate` 關閉；沒裝卻打開，公告會一直排隊、超過 12 小時就不講。打開時公告會先過閘門的額度；關著時直接送，靠 `announce_min_interval_min` 擋頻率。確定沒送出（含重載中斷）會放回佇列下次再講，結果不明則不重送，避免講兩次；超過 12 小時的公告就不講了。

## 生活來源三種模式

肥魚谷物語每分鐘問一次「現在在做什麼」，需要四個東西：**活動**（`idle`、`meal`、`job_shop`、`practice_song`……）、**地點**（在家或外出）、**心情**（一兩個字）、**一句備註**。來源由 `life_source_mode` 決定：

- **`builtin`（預設）**：內建作息表加隨機活動，**不花模型費用**。睡覺與三餐固定，其餘醒著的時間用「日期的 sha256」當種子切段、從 `builtin_activities` 挑活動，所以同一天重開機結果一樣。活動代碼可用：`idle`、`nap`、`meal`、`fish`、`feed_fish`、`water_plant`、`shower`、`soak`、`read_comic`、`practice_song`、`diary`、`walk`、`swim`、`watch_fish`、`play_game`、`garden_water`，`watch_sea`，打工用 `job_shop`、`job_arcade`、`job_onsen`、`job_fishing`、`job_stall`（一班 60～120 分鐘；通常一天最多一班，想買的家具多時兩班，擺攤另外算）。買賣、種花、養魚由內建規則每天醒著時決定一次（`llm` 模式也是）。
- **`llm`**：設定 `life_provider`。每天第一次需要時請該模型排一次全天行程（**一天一次呼叫**），回傳必須是 JSON 陣列、只允許已知活動代碼與 `HH:MM` 時間、不可重疊、打工最多一班，任何一格不對整份不收；通過後存檔，重開機不重排。失敗最多再試一次，之後當天退回 `builtin` 並記警告。
- **`plugin`**：設定 `life_source_plugin`（例：`someone/astrbot_plugin_my_life`）。肥魚谷物語用 AstrBot 服務機制取對方提供的 `life-source`，對方重載後會自動重取。過渡期備援：沒有服務時改讀對方插件的舊式同步公開方法 `life_now()`、`plan_today()`；都拿不到就讓生活狀態留空（不退回 `builtin`，免得登記假打工、發薪、自動採買或送假事件），等對方恢復。

`llm` 排不出行程時，當天改用內建作息，並在日誌留一次警告。`plugin` 拿不到對方資料時，生活狀態留空、等對方恢復，不會假裝在打工或自動買東西。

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

然後在肥魚谷物語設定 `life_source_mode = plugin`、`life_source_plugin = 你的作者/你的插件名`。

契約說明：

- `now(ts)` 必回 `activity`（活動代碼，未知代碼會被當成一般在家活動）、`place`（`home` 或外出地點，例如 `shop`、`park`）、`mood`、`note`（可空字串）。`asleep` 有給就以它為準，沒給才用 `label` 是否為「睡覺」判斷。`label` 沒給就用內建活動名。在海邊的活動（看海、海邊釣魚）`place` 給 `home`、`object` 給 `xj_beach`。`object`、`weather` 等其餘欄位原樣保留給小屋用。
- `t` 是這筆資料的時間，如果距離現在超過 2 分鐘，小屋會當成「來源讀不到」，那一輪不採信。
- `plan_today(day)` 的 `day` 是 `YYYY-MM-DD`；`items` 每格要有 `start`、`end`（`HH:MM`）、`use`，打工另外要 `place`、`object` 與小屋的打工定義相同（`job_shop`＝`shop`/`counter`、`job_arcade`＝`arcade`/`counter`、`job_onsen`＝`onsen`/`counter`、`job_fishing`＝`park`/`pier`、`job_stall`＝`xjhome`/`xj_beach`）。
- 服務方法只能是 `async`。
- 想讓小屋跟著節日布置：在你的插件類別（Star）上加一個同步方法 `festival_today(now)`，回 `{"name": "聖誕節", "decoration": "christmas"}`，不是節日回 `{}`。想慢慢布置，前後幾天就回 `{"name": "", "near": "聖誕節", "decoration": "christmas", "stage": 1}`（`stage`：1 剛開始、2 快到了、3 過完還沒收；整套擺滿時不要給 `stage`）。那天 `plan_extension` 會多給布置、買蛋糕等選項，由你決定要不要排。

## 訂閱小屋事件（`cabin-events`）

肥魚谷物語提供服務 `cabin-events`：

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
                pass  # 肥魚谷物語沒載入或剛重載：下一輪再試
            await asyncio.sleep(30)
```

## 進階：讓你的 AI 決定買什麼

排行程的插件可以呼叫 `plan_extension(date, now)` 取得當天的採買候選與提示，再用 `plan_picked(date, raw, source)` 交回模型的原始 JSON（`source` 用 `ai` 或 `fallback`）。第二期的決定放在行程 JSON 末尾的物件，例如 `{"buy":"","fish":{"鯉魚":"keep"},"plant":{"seed":"seed_cosmos","plot":0},"flowers":{"1":"vase"},"move":{"item":"desk_lamp","pos":2},"clear":[]}`，各欄獨立驗證，並和採買、庫存、收支在同一筆 SQLite 交易提交。其他公開方法（`public_room`、`wallet_status`、`ledger_summary`、寵物魚與釣魚紀錄等）都是同步方法，可由同一程序內的其他插件呼叫。

## 玩法細節

- 起始 20 元，每天零用錢 5 元。打工平常一天最多一班、每週四班；想買的家具還有一到三樣又錢不夠時，每週放寬到六班；四樣以上放寬到一天兩班、每週七班。`daily_shifts` 或 `weekly_shifts` 填 0 就不打工，也不會放寬（當天已經排好的班照上，隔天生效）。超過的班沒有薪水。內建作息會照這個自己多排班。海邊擺攤另外算，一天一次、每週四次。
- 魚可以半價賣出（每天有上限）、留著養（預設三尾）或做成料理抵點心；花圃可以種波斯菊、向日葵、繡球花，每滿 24 小時長一階，乾滿 48 小時枯萎；每天可以免費搬一件家具。
- 插件重載後接著記，領過的薪水和零用錢不會重領。停機的日子不補發零用錢。

## 升級與退版

**從 0.10.0 升級到 1.0.0**：存檔直接沿用。先備份 `plugin_data/astrbot_plugin_cabin_world/` 和插件設定，等角色當天的班都上完再升級（例如她睡覺後、半夜 12 點前）。升級會重排當天的行程，白天升級的話，那天的班可能少領或領不到薪水，隔天恢復。
- 薪水改成照時數算，`wages` 從「一班多少」變成「一小時多少」；改過 `wages` 的請看一下數字。`economy` 裡有寫 `fishing_cap`（釣魚一班的收入上限）的會停在舊數字 14，新預設是 20，想要就自己改。
- 聖誕節、跨年夜、元旦會自動過節，前後幾天慢慢布置、慢慢收。只想當天布置就拿掉「節日表」每行最後一格；不想過節就清空。
- 叫她的名字問「你在哪」「你在幹嘛」會附上真實狀態並貼圖，不想要就關 `now_inject_enabled`、`now_picture_enabled`。
- 內建作息的活動清單不會自動多出擺攤、看海，要自己加（見下一段）。
- 小屋裡的角色換成新畫的圖，授權是 CC BY-NC-SA 4.0，不能商用（見「授權」）。

**從 0.5.1 升級**：存檔直接沿用，不用轉檔。
- 內建作息不會自動多出新打工。想要的話，在 `builtin_activities` 加上 `job_arcade`、`job_onsen`、`job_stall`（擺攤）、`watch_sea`（看海）。
- 「照顧魚缸」（`job_aquarium`）已經拿掉。如果你的活動清單只有這一種打工，請換成別的，不然角色不會再去上班。
- 升級當下正在照顧魚缸的那一班沒有薪水。
- 以前要接別的插件才有的種花、養魚、搬家具、串門子，升級後會自己開始。買得起家具會當天就買，不再等三天。
- 小鎮鄰居預設打開，不想要就關掉 `town_enabled`；之前存過這個設定的照舊。

**要退回 0.10.0**：
1. 先備份 `plugin_data/astrbot_plugin_cabin_world/` 和插件設定。
2. 等當天的班和擺攤都結束再退，不然那天可能少領或領不到薪水。
3. `economy` 要換回升級前備份的那份；新版的內容 0.10.0 看不懂，會整份改用預設值。
4. 帳本不用轉。這週有賺到錢的擺攤會被 0.10.0 算成打工班數，那週可能提早領不到薪水，下週恢復。

**要退回 0.5.1**：
1. 先備份 `plugin_data/astrbot_plugin_cabin_world/`。
2. 挑角色沒在上班的時候退。如果電玩城或湯屋的班上到一半就退，0.5.1 會每分鐘報 `KeyError`，帳本停住。裝回新版就會恢復，資料不會掉。
3. 新版存的經濟設定，0.5.1 會看不懂而改用預設值。
4. 退回時小鎮設定會被清掉，之後再升級要重新打開。

## 授權

- **程式**：MIT（見 `LICENSE`，作者 emily4027）。MIT 只管程式，圖的授權另外算，見下面四項。
- **原版美術**（房子、家具、節日擺飾）：VADS《小屋世界 Cabin World》，**CC BY 4.0**，本插件已縮放、裁切、重新組合。說明見 `assets/LICENSE-NOTES_CabinWorld.md`，請保留；`/參觀` 右下角的署名也請保留。前院花圃、花、花瓶、河魚、澆水壺、飲水機是另外生成的新圖。`assets/scenes/` 的公園、小賣部、電玩城、湯屋、餐廳也是 VADS 的，同樣縮放、裁切、重新組合；其中公園的鯨魚搖搖樂用 AI 改畫，湯屋櫃台是 AI 生成的新圖，`fishing_*` 的釣線、浮標、水桶是用程式畫的（MIT）。各場景右下角的署名照各自的來源寫。
- **角色圖**（`logo.png`、`assets/npc/` 頭像與鄰居各種姿勢、`assets/pose_*` 與 `assets/resident_sleep.png` 小屋裡的角色）：**CC BY-NC-SA 4.0**，可以用、可以改，**不能商用**，改了要用同樣授權。造型 ZipZipPipe；大肥魚是 ZipZipPipe 的 DeepSeek 娘再由上善無形二次設計。說明見 `assets/npc/LICENSE-NOTES_npc.md`。`/參觀`、`/鎮上` 的圖會畫上這些角色，所以產出的圖也不能商用。1.0.0 以前的 `pose_*`、`resident_sleep` 是 VADS 的原圖（CC BY 4.0）。
- **`assets/town_map.webp` 小鎮地圖**：本專案自製。
- **`assets/beach.webp` 海灘底圖、`assets/beach_stall_*.png` 攤子、`assets/scenes/home_*` 三位鄰居的家**：本專案自製，AI 生成後調色、去背。
- **商標聲明**：GPT、Gemini、Claude、DeepSeek 等名稱屬各自公司所有；這裡的角色是社群同人的擬人角色，與各公司官方無關。
