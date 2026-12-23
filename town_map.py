"""把小鎮畫成一張圖：地圖上疊頭像，下面列出每個人在哪、在做什麼（/鎮上 用）。

只吃 TownRuntime.public() 的固定代碼，跟公開近況頁同一份資料；不含見聞句子，也不呼叫模型。
"""

from io import BytesIO

from PIL import Image, ImageDraw

from .render import ASSETS, _font

MAP = (1200, 800)
PIN = 74
TAG_DROP = PIN / 2 + 8  # 角色名牌中心在頭像中心下方多少
FOOTER = 112
# 地點：頭像中心與名牌中心，占地圖的百分比；名牌之間不能互相蓋住（測試會查）
SPOTS = {
    "onsen": (20.8, 25.6, 6), "home_gpt": (48.5, 25.6, 6), "home_gemini": (78.5, 25.6, 6),
    "shop": (16.3, 57.8, 35.5), "park": (40, 53, 35), "xjhome": (81.7, 57.8, 35.5),
    "arcade": (17.9, 88.5, 67.5), "restaurant": (46.9, 88.5, 67.5), "home_claude": (76.5, 88.5, 67.5),
    "beach": (95, 77, 67.5),
}
FACE_SHIFT = {"avatar_fish_happy.png": 13 / 220}  # 臉不在原圖正中的頭像：往右移圖寬的幾分之幾
ACTS = {"buy_drink": "買飲料", "chores": "做家事", "dinner": "聚餐", "eat": "吃東西", "leave_note": "留了便條",
        "play": "玩", "read": "看書", "rest": "休息", "sleep": "睡覺", "soak": "泡湯", "visit": "串門子",
        "walk": "散步", "work": "打工",
        "stall": "擺攤"}
CREDIT = "角色造型：ZipZipPipe、上善無形（CC BY-NC-SA 4.0）"


def people(cast, town, her_doing):
    """[(id, 名字, 地點代碼或 None, 在做什麼)]；她排第一位。"""
    names = {npc["id"]: npc["name"] for npc in cast["npcs"]}
    rows = [("fish", cast["fish_name"].strip() or "小屋主人", town["her"], her_doing)]
    return rows + [(n["id"], names[n["id"]], n["place"], ACTS.get(n["act"], "")) for n in town["npcs"]]


def _fit(draw, text, font, width):
    """太長就截短加刪節號（角色名與地點名可由使用者設定）。"""
    text = " ".join(text.split())[:40]
    if draw.textlength(text, font=font) <= width:
        return text
    while text and draw.textlength(text + "…", font=font) > width:
        text = text[:-1]
    return text + "…"


def _tag(draw, x, y, text, font, fill, ink, tall=15):
    half = draw.textlength(text, font=font) / 2 + 9
    x = min(max(x, half + 4), MAP[0] - half - 4)
    draw.rounded_rectangle((x - half, y - tall, x + half, y + tall), 9, fill=fill)
    draw.text((x, y), text, font=font, fill=ink, anchor="mm")


def _avatar(who):
    """圓形頭像加白邊；找不到圖就畫素色圓。"""
    big = PIN * 3
    mask = Image.new("L", (big, big), 0)
    ImageDraw.Draw(mask).ellipse((9, 9, big - 10, big - 10), fill=255)
    face = Image.new("RGBA", (big, big), "#f3e6c8")
    for mood in ("happy", "calm"):
        path = ASSETS / "npc" / f"avatar_{who}_{mood}.png"
        if path.is_file():
            with Image.open(path) as raw:
                face.alpha_composite(raw.convert("RGBA").resize((big, big), Image.Resampling.LANCZOS),
                                     (round(FACE_SHIFT.get(path.name, 0) * big), 0))
            break
    out = Image.new("RGBA", (big, big), (0, 0, 0, 0))
    ImageDraw.Draw(out).ellipse((0, 0, big - 1, big - 1), fill="#fffaf0")
    out.paste(face, (0, 0), mask)
    return out.resize((PIN, PIN), Image.Resampling.LANCZOS)


def compose(cast, town, her_doing):
    """回傳 PNG 內容（bytes）。"""
    canvas = Image.new("RGBA", (MAP[0], MAP[1] + FOOTER), "#2b2622")
    with Image.open(ASSETS / "town_map.webp") as raw:
        canvas.paste(raw.convert("RGBA").resize(MAP), (0, 0))
    if not 6 <= int(town["time"][:2]) < 20:
        shade = Image.new("RGBA", MAP, (14, 20, 52, 120))
        canvas.alpha_composite(shade)
    draw = ImageDraw.Draw(canvas)
    label, small = _font(20), _font(17)
    for code, (x, _, tag_y) in SPOTS.items():
        _tag(draw, x * MAP[0] / 100, tag_y * MAP[1] / 100, _fit(draw, cast["places"][code], label, 260), label,
             "#fdf3dc", "#493942")
    rows, groups = people(cast, town, her_doing), {}
    for row in rows:
        if row[2] in SPOTS:
            groups.setdefault(row[2], []).append(row)
    for code, group in groups.items():  # 同一個地點多人：左右排開，間隔看最長的名牌
        names = [_fit(draw, name, small, 110) for _, name, _, _ in group]
        step = max([PIN] + [draw.textlength(name, font=small) + 18 for name in names]) + 6
        half = step * len(group) / 2
        middle = min(max(SPOTS[code][0] * MAP[0] / 100, half + 4), MAP[0] - half - 4)  # 靠邊就整組一起往內移
        for i, (row, name) in enumerate(zip(group, names)):
            cx = middle + (i - (len(group) - 1) / 2) * step
            cy = SPOTS[code][1] * MAP[1] / 100
            canvas.alpha_composite(_avatar(row[0]), (int(cx - PIN / 2), int(cy - PIN / 2)))
            _tag(draw, cx, cy + TAG_DROP, name, small, "#33302e", "#ffffff", 13)
    width = MAP[0] / len(rows)
    for i, (_, name, place, act) in enumerate(rows):
        x = i * width + 24
        where = cast["places"][place] if place in SPOTS else "外出"
        draw.text((x, MAP[1] + 18), _fit(draw, name, label, width - 32), font=label, fill="#ffe2a8")
        draw.text((x, MAP[1] + 48), _fit(draw, where + (f"・{act}" if act else ""), small, width - 32), font=small, fill="#f4ede2")
    foot = _font(14)
    draw.text((24, MAP[1] + 84), f"鎮上時間 {town['time']}（每 15 分鐘更新）", font=foot, fill="#b8aea2")
    draw.text((MAP[0] - 24, MAP[1] + 84), CREDIT, font=foot, fill="#b8aea2", anchor="ra")
    out = BytesIO()
    canvas.convert("RGB").save(out, format="PNG")
    return out.getvalue()
