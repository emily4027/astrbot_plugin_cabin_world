> 以下是原作《小屋世界 Cabin World》的授權說明，照原文保留，只適用本插件裡來自原作的場景、家具與節日擺飾；文中的檔案路徑與連結指原作的 repo。`scenes/` 的公園、小賣部、電玩城、湯屋、餐廳（`park*`、`shop*`、`arcade*`、`onsen*`、`restaurant*`）來自原作，已縮放、裁切、重新組合；其中公園的鯨魚搖搖樂（`park_rider*`）是本專案用 AI 改畫。**海灘底圖 `beach.webp`、攤子 `beach_stall_*.png`、湯屋櫃台 `scenes/onsen_counter*`、三位鄰居的家 `scenes/home_*` 不在此列**，不是 VADS 的作品，是本專案用 AI 生成後調色、去背的圖；釣魚的線、浮標、水桶 `scenes/fishing_*` 也不是，是本專案用程式畫的，跟程式一樣是 MIT。原作的 Naiwa 店員圖沒有使用。**本插件的角色圖也不在此列**，見 `npc/LICENSE-NOTES_npc.md`（CC BY-NC-SA 4.0，不能商用）。

# 许可说明 / Licence notes

作者：**VADS**。本项目开源：代码用 **MIT**，美术、数据和文档用 **CC BY 4.0**。两种许可都允许任何人免费使用、修改、分享，**包括商业用途**，只要注明作者 VADS。正式条款见根目录的 [`LICENSE`](LICENSE)。

*Author: **VADS**. Open source: code under **MIT**, art, data and docs under **CC BY 4.0**. Both allow anyone to use, modify and share, including commercially, with credit to VADS. Binding terms in [`LICENSE`](LICENSE).*

| 部分 | 位置 | 许可 |
|---|---|---|
| 游戏代码（GDScript、场景） | `game/**/*.gd`、`*.tscn`、`project.godot` | [MIT](LICENSE) |
| 桥、示例、工具代码 | `bridge/`、`examples/`、`tools/`、`*.cmd` | MIT |
| 美术素材（像素画、角色、家具、图标、截图） | `game/assets/**/*.png`、`*.ico`、`docs/images/` | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)（Naiwa 店员的图除外，见下） |
| 游戏数据（房间、商品、文案） | `game/assets/**/*.json`、`bridge/catalog.json`、`bridge/openai-tools.json` | CC BY 4.0 |
| 文档 | `README.md`、`docs/`、本文件 | CC BY 4.0 |
| Godot 引擎（游戏 EXE 内含） | `third-party/godot/` | MIT，© Juan Linietsky、Ariel Manzur 与 Godot 贡献者；第三方组件见 `third-party/godot/COPYRIGHT.txt` |

## 要求只有一条：署名 / The one condition: credit

- 用代码：保留 `LICENSE` 里的版权声明（“Copyright (c) 2026 VADS”）。
- 用美术、数据、文档：注明“Cabin World by VADS”，附上许可链接，说明是否改动过。

## 例外：Naiwa 店员的图 / Exception: the Naiwa sprites

小卖部收银员、电玩城和餐厅的店员叫 Naiwa（`game/assets/npcs.json` 里的 `"skin": "naiwa"`）。它的像素图（`game/assets/npcs/naiwa-*.png`、`shop-cashier-*.png`）**不在上面的许可范围内**：图是 VADS 自己（借助 GPT）画的，但造型参考了他人拥有的角色，VADS 不能替别人授权这个造型。这些图只能当作非商业同人使用，版权方要求时需要撤下，**任何商业用途之前都要先换掉**。名字 Naiwa 和店员的代码、数据照常适用 MIT / CC BY 4.0。

要让整个项目都能放心商用，把这些图换成原创造型即可（`npcs.json` 已有另一套 `mochi` 造型，游戏设置里也能切换）。

## 其他

- 字体：游戏使用系统字体（微软雅黑 / 黑体），没有打包字体文件。
- 不在本仓库里：原作者私人版本里的另一位住户及其家、数据和全部专属美术，开发用的身体实验室、用量统计面板、记忆层、聊天与模型接入代码。（1.1 起地图编辑器随游戏提供。）
