"""節日：使用者自己填的日期表，決定內建作息（llm 模式也是）那天多排哪些活動、小屋擺哪個擺飾。
接了生活來源插件時不用這份，照它的 festival_today()。

一行一個節日：「日期｜名稱｜擺飾｜時間 活動、時間 活動」，例如
「12/25｜聖誕節｜聖誕樹｜10:00 布置家裡、15:00 買蛋糕、19:30 跟鄰居一起慶祝、21:10 拆禮物」。
日期寫 月/日（每年）或 年/月/日（只有那一天，農曆節日用）；擺飾、活動可以留空。
最後可以再加一格「前 5 天、後 2 天」：提早慢慢布置，過了幾天她自己收；沒寫就只有當天。
看不懂的那一行跳過，其他行照用；整份空白就等於關掉。
（日期表的讀法跟作者自用的生活插件一樣，開發用的測試會比對兩份。）"""

from datetime import date, timedelta
import re
import unicodedata

from .economy import FESTIVAL_CHOICES, GATHERINGS, JOBS, STALL
from .life_source import BASE_USES, clock_text, make_item, minutes
from .public import ACTIVITIES

# 擺飾名稱 → 代碼（小屋世界與近況頁只收這些代碼）；原作國慶那張有地區性，不放
DECORATIONS = {"聖誕樹": "christmas", "星星吊飾": "new_year", "煙火": "fireworks", "日出": "sunrise", "生日蛋糕": "birthday", "紅燈籠": "spring_festival",
               "兔子燈籠": "lantern", "柳枝": "qingming", "端午粽": "dragon_boat", "喜鵲": "qixi", "月亮": "mid_autumn",
               "菊花": "double_ninth"}
LENGTH, SHORT, PARTY_LENGTH = 40, 15, 90
SHORT_USES = {"feed_fish", "water_plant", "garden_water"}
MOST = 4  # 一天最多幾件
SOON = 2  # 剩幾天開始布置得更多
LONGEST = 14  # 前後最多幾天
LATEST = 180  # 原定時間撞到三餐、上班時最多挪幾分鐘
KEEP = {"sleep", "meal", *JOBS} - {STALL}  # 節日活動不蓋掉這些；擺攤可有可無，節日讓位
WITH_NEIGHBORS = {label for key, label in FESTIVAL_CHOICES.items() if key[2] in GATHERINGS}
NIGHT = 1080  # 18:00 以後開始的睡覺＝晚上就寢，跨年倒數可以晚睡


def _parse(row, warn=None):
    parts = [part.strip() for part in unicodedata.normalize("NFKC", row).split("|")]  # 全形的｜：／數字、空格都收
    if not 2 <= len(parts) <= 5:
        raise ValueError("要用｜分成 2～5 格")
    when, name, decoration, plans, around = (parts + ["", "", ""])[:5]
    found = re.fullmatch(r"(?:(\d{4})\s*/\s*)?(\d{1,2})\s*/\s*(\d{1,2})", when, re.ASCII)
    if not found:
        raise ValueError("日期要寫 月/日 或 年/月/日")
    year, month, date_ = (int(n) for n in found.groups(default="0"))
    date(year or 2024, month, date_)  # 2024 是閏年，2/29 也收
    if not name or len(name) > 8 or re.search(r"[\d()@<>]", name):
        raise ValueError("名稱要 1～8 個字，不含數字和括號")
    if decoration and decoration not in DECORATIONS:
        raise ValueError(f"沒有「{decoration}」這個擺飾")
    activities = []
    for text in filter(None, (piece.strip() for piece in re.split("[、,]", plans))):
        clock = re.fullmatch(r"([01]?\d|2[0-3]):([0-5]\d)\s*(\S.*)", text, re.ASCII)
        if clock:
            activities.append((int(clock[1]) * 60 + int(clock[2]), clock[3]))
        elif warn:
            warn(f"{name}的「{text[:20]}」看不懂，先跳過（要寫成 15:00 泡湯）")
    days = {"前": 0, "後": 0}
    for text in filter(None, (piece.strip() for piece in re.split("[、,]", around))):
        span = re.fullmatch(r"([前後])\s*(\d{1,2})\s*天", text, re.ASCII)
        if span and int(span[2]) <= LONGEST:
            days[span[1]] = int(span[2])
        elif warn:
            warn(f"{name}的「{text[:20]}」看不懂，先跳過（要寫成 前 5 天、後 2 天，最多 {LONGEST} 天）")
    return dict(year=year, month=month, day=date_, name=name, before=days["前"], after=days["後"],
                decoration=DECORATIONS.get(decoration, ""), activities=activities)


def find(rows, today, warn=None):
    """today（YYYY-MM-DD）那天要照哪個節日過；沒有就 None。當天優先，再來是快到的，最後是剛過的；一樣近用前面那行。
    布置被別的節日換掉過就當作收掉了，不會等別的節日結束又冒出來。"""
    current, items = date.fromisoformat(today), []
    for row in rows if isinstance(rows, (list, tuple)) else ():
        if not isinstance(row, str) or not row.strip():
            continue
        try:
            items.append(_parse(row, warn))
        except ValueError as exc:
            if warn:
                warn(f"節日表有一行看不懂，先跳過：「{row.strip()[:40]}」（{exc}）")
    while best := _nearest(items, current):
        item, gap = best
        if all(_nearest(items, current - timedelta(days=back))[0] is item for back in range(1, 1 - gap)):  # 從當天到昨天都是它
            return _phase(item, gap)
        items = [other for other in items if other is not item]
    return None


def _nearest(items, current):
    """那天最優先的 (節日, 還有幾天)；沒有就 None。"""
    found = [(item, gap) for item in items if (gap := _gap(item, current)) is not None]
    return min(found, key=lambda pair: (pair[1] != 0, pair[1] < 0, abs(pair[1])), default=None)


def _gap(item, current):
    """離節日還有幾天（過了是負的）；不在布置期間回 None。"""
    for year in [item["year"]] if item["year"] else (current.year - 1, current.year, current.year + 1):  # 布置會跨年
        try:
            gap = (date(year, item["month"], item["day"]) - current).days
        except ValueError:  # 平年沒有 2/29
            continue
        if -item["after"] <= gap <= item["before"]:
            return gap
    return None


def _phase(item, gap):
    """那天的布置與活動。stage：0 整套、1 剛開始、2 快到了、3 過完還沒收；was：今天動手前的 stage（-1 還沒布置），None 今天不變。"""
    middle = item["before"] > SOON  # 前面夠多天才分兩次布置
    if gap > 0:
        stage = 2 if middle and gap <= SOON else 1
        was = -1 if gap == item["before"] else 1 if middle and gap == SOON else None
        return dict(item, title=item["name"], name=f"準備{item['name']}", gap=gap, stage=stage, was=was,
                    activities=[] if was is None else [(600, "布置家裡")])
    if gap < 0:
        last = -gap == item["after"]
        return dict(item, title=item["name"], name=f"{item['name']}過後", gap=gap, stage=3, was=3 if last else None,
                    activities=[(840, "收拾家裡")] if last else [])
    return dict(item, title=item["name"], gap=0, stage=0, was=(2 if middle else 1) if item["before"] else None)


def look(festival, items, minute):
    """現在該擺成什麼樣子 {"name", "decoration"[, "stage"][, "near"]}。她做完布置、收拾那件事才會變；行程裡沒排到就直接換，收拾則等到下午。
    name 只有當天才有；near 是快到或剛過的節日名。"""
    stage, was, last = festival["stage"], festival["was"], festival["was"] == 3
    if was is not None:
        tail, use = mark(festival["name"]), "tidy_up" if last else "decorate"
        ends = [int(row["end"][:2]) * 60 + int(row["end"][3:]) or 1440 for row in items or ()
                if row["use"] == use and row["label"].endswith(tail)]
        done = minute >= max(ends) if ends else not last or minute >= 880
        stage = (-1 if last else stage) if done else was
    shown = dict(name="" if festival["gap"] else festival["title"], decoration=festival["decoration"] if stage >= 0 else "")
    if stage > 0:
        shown["stage"] = stage
    if festival["gap"]:
        shown["near"] = festival["title"]
    return shown


def mark(name):
    return f"（{name}）"


def options(visits=(), town=True):
    """節日表可以寫的活動：說法 → (地點, 物件, use)。visits 是 town.visit_choices() 的內容。"""
    found = {}
    for use in sorted(BASE_USES - {"meal"}):
        row = make_item(0, 1, use)
        found[ACTIVITIES[use]] = (row["place"], row["object"], use)
    found.update({label: key for key, label in FESTIVAL_CHOICES.items() if town or key[2] not in GATHERINGS})
    found.update({label: key for key, label in dict(visits).items()})
    return {"".join(label.split()): key for label, key in found.items()}


def _span(row):
    return minutes(row["start"]), minutes(row["end"]) or 1440


def _clear(items, start, end):
    """把 start～end 空出來：碰到的時段切掉重疊的部分。"""
    kept = []
    for row in items:
        a, b = _span(row)
        if b <= start or a >= end:
            kept.append(row)
            continue
        if a < start:
            kept.append(dict(row, end=clock_text(start)))
        if b > end:
            kept.append(dict(row, start=clock_text(end)))
    return kept


def _tidy(items):
    """切剩不到 15 分鐘的零碎時段併給前後（不併進睡覺、上班）。"""
    index = 0
    while index < len(items):
        row, (a, b) = items[index], _span(items[index])
        before = items[index - 1] if index else None
        after = items[index + 1] if index + 1 < len(items) else None
        if b - a < 15 and row["use"] not in KEEP and not row.get("chore"):
            if before and before["use"] not in KEEP - {"meal"} and before["end"] == row["start"]:
                before["end"] = row["end"]
                del items[index]
                continue
            if after and after["use"] not in KEEP - {"meal"} and after["start"] == row["end"]:
                after["start"] = row["start"]
                del items[index]
                continue
        index += 1
    return items


def _one_stall(items, before):
    """擺攤被節日活動切到時，只留最長的一段；剩不到一小時就改成看海，免得帳本記一堆領不到錢的班。"""
    cut = [row for row in items if row["use"] == STALL and row not in before]
    best = max(cut, key=lambda row: _span(row)[1] - _span(row)[0], default=None)
    for row in cut:
        if row is not best or _span(row)[1] - _span(row)[0] < 60:
            row.update(make_item(*_span(row), "watch_sea"))
    return items


def place(plan, festival, choices, warn=None):
    """把節日活動排進行程，回傳新行程。不動睡覺、三餐、上班；排不下就少一件，不影響其他。
    同一種活動一天一次，最多 MOST 件。choices 是 options() 的結果。"""
    items, used = [dict(row) for row in plan["items"]], set()

    def skip(label, why):
        if warn:
            warn(f"{festival['name']}的活動「{label[:20]}」沒排：{why}")

    for start, label in festival["activities"]:
        action = choices.get("".join(label.split()))
        if action is None:
            skip(label, "小鎮沒開，沒有鄰居" if "".join(label.split()) in WITH_NEIGHBORS else "沒有這個活動")
            continue
        use = action[2]
        if len(used) >= MOST or use in used:
            skip(label, f"同一種只排一次，一天最多 {MOST} 件")
            continue
        late = use == "countdown"
        busy = sorted(_span(row) for row in items if (row["use"] in KEEP or row.get("festival"))
                      and not (late and row["use"] == "sleep" and _span(row)[0] >= NIGHT))
        length = SHORT if use in SHORT_USES else PARTY_LENGTH if use in GATHERINGS else LENGTH
        need = 30 if use in GATHERINGS else length  # 聚會排到睡前或下一件事前可以縮短
        slot = start
        if late:  # 倒數到半夜；平常更早睡的人，從就寢時間開始就不睡了
            slot = min([start, *(_span(row)[0] for row in items if row["use"] == "sleep" and _span(row)[0] >= NIGHT)])
            length = 1440 - slot
        for lo, hi in busy:
            if slot < hi and slot + need > lo:
                slot = hi
        if (slot - start > LATEST or slot + need > 1440) and use not in GATHERINGS:  # 後面排滿了：往前找最近的空檔
            earlier = [lo - need for lo, _ in busy if lo >= need and 0 <= start - (lo - need) <= LATEST
                       and all(b <= lo - need or a >= lo for a, b in busy)]
            slot = max(earlier, default=slot)
        if slot - start > LATEST or slot + need > 1440:
            skip(label, "那段時間在睡覺，或前後排滿了")
            continue
        end = min([slot + length, 1440, *(lo for lo, _ in busy if lo >= slot + need)])
        used.add(use)
        items = _clear(items, slot, end)
        items.append(dict(make_item(slot, end, use), place=action[0], object=action[1],
                          label=label + mark(festival["name"]), chore=True, festival=True))
        items.sort(key=lambda row: row["start"])
    return dict(plan, items=_tidy(_one_stall(items, plan["items"])))
