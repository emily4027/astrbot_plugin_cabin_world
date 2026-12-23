"""用 Pillow 畫房間，缺少正式 PNG 時以色塊補上。"""

from contextlib import contextmanager
from io import BytesIO
import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont

from .economy import ITEMS


ASSETS = Path(__file__).with_name("assets")
SIZE = (960, 640)
NEAREST = Image.Resampling.NEAREST


@contextmanager
def atomic_output(path):
    with NamedTemporaryFile(dir=path.parent, prefix=f".{path.stem}-", suffix=".tmp", delete=False) as file:
        temporary = Path(file.name)
    try:
        yield temporary
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def _sprite(assets, name, size=None):
    path = assets / name
    if not path.is_file():
        return None
    with Image.open(path) as raw:
        sprite = raw.convert("RGBA")
    size = size and tuple(max(1, round(side)) for side in size)  # 圖是 2 倍大，擺放尺寸可能帶小數
    return sprite.resize(size, Image.Resampling.LANCZOS) if size and sprite.size != size else sprite


FONT_PATH = ""  # 設定 font_path（空＝自動找 Windows 微軟正黑體或 Linux Noto CJK）


def _font(size=17):
    fonts = ((Path(FONT_PATH),) if FONT_PATH else ()) + (
             Path(os.environ.get("WINDIR", "")) / "Fonts" / "msjh.ttc",
             Path("/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"))
    for path in fonts:
        if path.is_file():
            return ImageFont.truetype(str(path), size)
    return ImageFont.load_default()


def _festival_look(manifest, room):
    """今天的節日布置（還沒布置完、還沒收完的階段少擺幾樣）；沒過節回 None。"""
    festival, code = manifest.get("festival"), room.get("festival")
    if not festival or code not in festival["files"]:
        return None
    look = festival["sets"][code]
    return {**look, **look.get("stages", {}).get(str(room.get("festival_stage")), {})}


def slot_shift(manifest, room):
    """{格位: (dx, dy)}；只含已擺家具的格位。pos 不合法就用 0 號位置。
    有大擺飾的節日，擋到它的家具照 festival.big.yield 先搬到別的位置（只改畫面，節日收掉就回原位）。"""
    shift, look = {}, _festival_look(manifest, room)
    moves = manifest["festival"]["big"]["yield"] if look and look["main"] else {}
    for row in room["slots"]:
        options = manifest.get("slot_positions", {}).get(row["slot"]) or [[0, 0]]
        index = row.get("pos", 0)
        index = index if type(index) is int and 0 <= index < len(options) else 0
        shift[row["slot"]] = tuple(options[moves.get(row["slot"], {}).get(str(index), index)])
    return shift


def _yard(manifest, room):
    """第二期：前院花圃、魚缸缸友、桌上花瓶。room 沒有這些欄位（第二期關閉）就不畫。"""
    draws = []
    garden = manifest.get("garden")
    if garden and isinstance(room.get("garden"), list):
        bed = garden["bed"]
        for row in room["garden"]:
            plot = row.get("plot")
            if type(plot) is not int or not 0 <= plot < len(garden["plots"]):
                continue
            at = garden["plots"][plot]
            draws.append((garden["depth"], bed["file"], at["x"], at["y"], bed["w"], bed["h"]))
            stages = garden["flowers"].get(row.get("flower") or "")
            if row.get("withered") and row.get("flower"):
                sprite = garden["withered"]
            elif stages and type(row.get("stage")) is int and 0 <= row["stage"] < len(stages):
                sprite = stages[row["stage"]]
            else:
                continue
            cx, base = at["x"] + bed["w"] // 2, at["y"] + bed["h"] * 3 // 5
            draws.append((garden["depth"] + 1, sprite["file"], cx - sprite["w"] // 2, base - sprite["h"], sprite["w"], sprite["h"]))
    tank = manifest.get("tank")
    if tank and isinstance(room.get("tank_mates"), list):
        for name, (x, y) in zip(room["tank_mates"], tank["spots"]):
            fish = tank["fish"].get(name)
            if fish:
                draws.append((tank["depth"], fish["file"], x, y, fish["w"], fish["h"]))
    pet = (tank or {}).get("pet")
    if pet and room.get("pet_fish") is True:  # 生活插件養的寵物魚
        draws.append((tank["depth"], pet["file"], pet["x"], pet["y"], pet["w"], pet["h"]))
    look = _festival_look(manifest, room)
    if look:  # 節日布置：大擺飾、牆上一排吊飾、慶祝時桌上的蛋糕
        festival, code = manifest["festival"], room["festival"]
        big, cake = festival["big"], festival["cake"]
        if look["main"]:
            spot = big["spots"][0]  # 固定放這裡，擋到的家具由 slot_shift 搬開
            draws.append((spot["depth"], festival["files"][code], spot["x"], spot["y"], big["w"], big["h"]))
        for x, y, w, h, depth in festival.get(look["at"], ()):
            draws.append((depth, festival["files"].get(look["hang"], look["hang"]), x, y, w, h))
        for name, x, y, w, h, depth in [*look.get("extra", ()), *look.get("when", {}).get(room.get("use"), ())]:
            draws.append((depth, name, x, y, w, h))
        if look.get("cake") or room.get("use") == cake["use"]:
            draws.append((cake["depth"], cake["file"], *(cake[key] for key in "xywh")))
    vase = manifest.get("vase")
    if vase and room.get("vase") in vase["files"]:
        sprite = vase["files"][room["vase"]]
        draws.append((vase["depth"], sprite["file"], vase["x"] - sprite["w"] // 2, vase["bottom"] - sprite["h"], sprite["w"], sprite["h"]))
    return draws


def scene(manifest, room, life=None):
    """回傳要畫的圖層清單 [(depth, file, x, y, w, h)]，網站 room.js 照同一套規則畫。
    家具依 room.slots 的 pos 平移；她的姿勢、朝向、位置照 manifest.spots[use]，
    跟家具走的站位會跟著家具一起平移；需要的家具沒買就退回 default。"""
    shift = slot_shift(manifest, room)
    pos = shift
    # 一律看公開房間的 use（public_room 已過白名單），/參觀 與網站才會畫得一樣；life 參數只為相容保留
    use = room.get("use") or ""
    sleeping = room["asleep"] or use == "nap"
    spot = None
    if not sleeping and room["where"] == "home":
        spots = manifest.get("spots", {})
        spot = spots.get(use) or spots["default"]
        if spot.get("slot") and spot["slot"] not in pos:
            spot = spots["default"]
        look = manifest.get("festival", {}).get("sets", {}).get(room.get("festival") or "", {})
        if use in look.get("her", {}):  # 節日另外指定她站哪（例：生日圍著蛋糕）
            x, y = look["her"][use]
            spot = dict(pose="stand_front", x=x, y=y)
    hidden = set(spot.get("hide", ())) if spot else set()
    draws = []
    for spec in manifest["layers"]:
        if (spec.get("slot") and spec["slot"] not in pos) or spec["id"] in hidden:
            continue
        dx, dy = shift.get(spec.get("slot"), (0, 0))
        y = spec["y"]
        if sleeping and spec["id"] == "quilt" and manifest.get("resident_sleep"):
            # 睡覺時被子拉高蓋住身體，只露出頭
            y = manifest["resident_sleep"]["quilt_y"]
        draws.append((spec["depth"] + dy, spec["file"], spec["x"] + dx, y + dy, spec["w"], spec["h"]))
    draws += _yard(manifest, room)
    if sleeping and manifest.get("resident_sleep"):
        sleep = manifest["resident_sleep"]
        draws.append((sleep["depth"], sleep["file"], sleep["x"], sleep["y"], sleep.get("w"), sleep.get("h")))
    elif spot:
        dx, dy = shift.get(spot.get("slot"), (0, 0))
        x, y, name = spot["x"] + dx, spot["y"] + dy, spot["pose"]
        index = next((row.get("pos", 0) for row in room["slots"] if row["slot"] == spot.get("slot")), 0)
        if spot.get("alts"):
            # 沒綁家具的站位：依序挑第一個腳底沒被已擺家具（地毯除外）佔住的點
            blocks = [(l["x"] + shift[l["slot"]][0], l["y"] + shift[l["slot"]][1],
                       l["x"] + l["w"] + shift[l["slot"]][0], l["y"] + l["h"] + shift[l["slot"]][1])
                      for l in manifest["layers"] if l.get("slot") in shift and l["slot"] != "floor"]
            for ax, ay in spot["alts"]:
                if not any(ax - 15 < b[2] - 2 and b[0] < ax + 15 - 2 and ay - 15 < b[3] - 2 and b[1] < ay - 2 for b in blocks):
                    x, y = ax, ay
                    break
        elif spot.get("xy") and type(index) is int and 0 <= index < len(spot["xy"]):
            # 這個家具位置另外指定她的站位（與姿勢），不用平移
            x, y, *rest = spot["xy"][index]
            name, dy = (rest[0] if rest else name), 0
        if name in manifest["poses"]:
            pose = manifest["poses"][name]
            draws.append((spot.get("depth", y) + (dy if "depth" in spot else 0), pose["file"],
                          x - pose["anchor"][0], y - pose["anchor"][1], pose.get("w"), pose.get("h")))
            prop = manifest.get("garden", {}).get(spot.get("prop", "")) if spot.get("prop") else None
            if prop:
                # 手邊的道具（例：澆水壺）放在她腳邊前方
                draws.append((y + 1, prop["file"], x + 14, y - prop["h"], prop["w"], prop["h"]))
        else:
            # 整張替換圖（例：坐在電腦椅上打字），x、y 是左上角
            draws.append((spot.get("depth", y), name, x, y, spot.get("w"), spot.get("h")))
    return sorted(draws, key=lambda row: row[0])


def _finish(canvas, credit):
    """右下角署名，存成 PNG bytes。"""
    size = canvas.size
    if credit:
        font = _font(13)
        box = ImageDraw.Draw(canvas).textbbox((0, 0), credit, font=font)
        ImageDraw.Draw(canvas).text((size[0] - box[2] - 10, size[1] - box[3] - 8), credit, fill=(255, 255, 255, 200),
                                    font=font, stroke_width=2, stroke_fill=(40, 30, 30, 200))
    output = BytesIO()
    canvas.convert("RGB").save(output, format="PNG", optimize=True)
    return output.getvalue()


def _ink(canvas, color, alpha, paint):
    """畫平滑的形狀：在 3 倍大的遮罩上 paint(draw, 3) 再縮回來。"""
    mask = Image.new("L", (canvas.width * 3, canvas.height * 3), 0)
    paint(ImageDraw.Draw(mask), 3)
    layer = Image.new("RGBA", canvas.size, color)
    layer.putalpha(mask.resize(canvas.size, Image.Resampling.BOX).point(lambda v: round(v * alpha)))
    canvas.alpha_composite(layer)


def _shadow(canvas, x, w, foot, zoom=1):
    """站著的人腳下的影子；foot 是腳底 y。"""
    cx, rx = x + w / 2, min(w * 0.3, 16 * zoom)
    _ink(canvas, "#000000", 0.18, lambda draw, k: draw.ellipse(
        [k * v for v in (cx - rx, foot - 4.2 * zoom, cx + rx, foot + 2.2 * zoom)], fill=255))


def _person(size, file, pose, spot, standing, scale=1):
    """人的圖層 (depth, file, x, y, w, h, 影子的腳底 y 或 None, 裁切線 y 或 None)；以腳底或坐點為中心放大。"""
    w, h, ax, ay = (side * scale for side in size)
    x, y, depth, clip = [*spot, None, None][:4]
    return (y if depth is None else depth, file, x - ax, y - ay, w, h, y if pose in standing and clip is None else None, clip)


def _npc_row(data, npc, pose, spot, scale=1):
    """鄰居的圖層；沒有這位的圖就回 None。"""
    size = data["npc"].get(npc, {}).get(pose)
    return _person(size, f"npc/{npc}_{pose}_0.png", pose, spot, data["standing"], scale) if size else None


def _clear_view(spot, layers):
    """站在這裡會不會好好被看見：腳沒踩在家具裡，身體沒被前面的家具蓋掉三成以上。"""
    x, y = spot
    for depth, name, left, top, w, h, *_ in layers:
        if not w or depth < 2 or name.startswith(("pose_", "npc/")):  # depth 1 是地毯
            continue
        if left < x + 15 and x - 15 < left + w and top + h * 0.4 < y and y - 8 < top + h:
            return False
        across, down = min(left + w, x + 27) - max(left, x - 27), min(top + h, y) - max(top, y - 78)
        if depth > y and across > 0 and down > 0 and across * down > 0.3 * 54 * 78:
            return False
    return True


def _home_guests(assets, manifest, room, npcs, layers):
    """來家裡的鄰居。節日圍桌的站位寫在 manifest；平常依序挑沒被家具擋住的，全被擋才用網站原本的順序。
    會跟她或別人疊到的位置跳過，位置用完就不畫。"""
    npcs = [npc for npc, act in npcs if act != "sleep"]
    if not npcs or room["asleep"] or room["where"] != "home" or not (assets / "scenes.json").is_file():
        return []
    data = json.loads((assets / "scenes.json").read_text(encoding="utf-8"))
    party, use = manifest.get("festival", {}), room.get("use") or ""
    spots = (party.get("sets", {}).get(room.get("festival") or "", {}).get("guests", {}).get(use)
             or party.get("guests", {}).get(use))
    if not spots:
        spots = sorted(data["home_guests"], key=lambda spot: not _clear_view(spot, layers))
    taken = [(row[2], row[3], row[2] + row[4], row[3] + row[5]) for row in layers if row[1].startswith("pose_")]
    free = []
    for x, y in spots:
        if not any(x - 27 < right and left < x + 27 and y - 78 < bottom and top < y for left, top, right, bottom in taken):
            free.append((x, y))
            if [x, y] in data["home_guests"]:
                taken.append((x - 13, y - 58, x + 13, y))  # 鄰居之間可以站近一點，不能疊在一起
    return [row for spot, npc in zip(free, npcs) if (row := _npc_row(data, npc, "stand", spot))]


def compose(room, life=None, assets=ASSETS, npcs=()):
    """回傳 PNG bytes，不落地：同時有人參觀時才不會拿到別人那張。
    底圖＋固定家具＋已擺家具＋她（依 depth 由後往前疊）；睡覺時她躺在床上、關燈只留燈光。
    npcs 是也在她家的鄰居 [(id, 活動)]；她睡覺或出門時不畫。"""
    manifest = json.loads((assets / "manifest.json").read_text(encoding="utf-8"))
    size = tuple(manifest.get("size") or SIZE)
    canvas = _sprite(assets, manifest["background"], size) or Image.new("RGBA", size, "#c9955f")
    shift = slot_shift(manifest, room)
    layers = scene(manifest, room, life)
    layers += _home_guests(assets, manifest, room, npcs, layers)
    for _, name, x, y, w, h, *extra in sorted(layers, key=lambda row: row[0]):
        sprite = _sprite(assets, name, (w, h) if w else None)
        if sprite is not None:
            if extra:  # 鄰居
                _shadow(canvas, x, w, extra[0])
            canvas.alpha_composite(sprite, (int(x), int(y)))
    draw = ImageDraw.Draw(canvas)
    if room["where"] != "home" and not room["asleep"]:
        font = _font(22)
        text = f"出門中：{room['doing']}"
        box = draw.textbbox((0, 0), text, font=font)
        draw.rounded_rectangle((20, 20, 48 + box[2], 56 + box[3] - box[1]), 10, fill="#f8eac3", outline="#725b56", width=3)
        draw.text((34, 30), text, fill="#493942", font=font)
    if room["asleep"]:
        # 關燈：整片調暗；有買燈的地方留一圈柔和暖光
        glow = Image.new("L", size, 0)
        gdraw = ImageDraw.Draw(glow)
        for spec in manifest["layers"]:
            if spec.get("glow") and spec.get("slot") in shift:
                dx, dy = shift[spec["slot"]]
                cx, cy = spec["x"] + dx + spec["w"] // 2, spec["y"] + dy + spec["h"] // 2
                gdraw.ellipse((cx - 55, cy - 55, cx + 55, cy + 55), fill=255)
        glow = glow.filter(ImageFilter.GaussianBlur(30))
        dark = glow.point(lambda v: 205 - v * 150 // 255)
        canvas = Image.alpha_composite(canvas, Image.merge("RGBA", (
            Image.new("L", size, 14), Image.new("L", size, 20), Image.new("L", size, 52), dark)))
        canvas = Image.alpha_composite(canvas, Image.merge("RGBA", (
            Image.new("L", size, 255), Image.new("L", size, 200), Image.new("L", size, 120), glow.point(lambda v: v // 5))))
    return _finish(canvas, manifest.get("credit"))


# ---------- 她去的地方：資料在 assets/scenes.json；顏色與畫法對照網站 scenes.js、room-anim.js ----------

def _need(assets, name, size=None):
    sprite = _sprite(assets, name, size)
    if sprite is None:
        raise FileNotFoundError(name)
    return sprite


def _stamp(canvas, sprite, x, y):
    """貼圖；煙火有一點超出畫面上緣，alpha_composite 不收負座標，先裁掉。"""
    x, y = round(x), round(y)
    canvas.alpha_composite(sprite, (max(x, 0), max(y, 0)), (max(-x, 0), max(-y, 0)))


def _fade(canvas, box, first, last, ramp=None):
    """在 box（x, y, 寬, 高）疊漸層：first 漸變到 last（#rrggbbaa）；沒給 ramp 就由上到下。"""
    x, y, *size = box
    ramp = ramp or Image.linear_gradient("L").resize(size)
    canvas.alpha_composite(Image.composite(Image.new("RGBA", size, last), Image.new("RGBA", size, first), ramp), (x, y))


def _night_sky(canvas, y):
    _fade(canvas, (0, 0, canvas.width, y), "#080c30d1", "#18225c9e")
    _fade(canvas, (0, y, canvas.width, 150), "#0a144680", "#0a144600")


def _sunrise(canvas, x, y):
    """元旦日出：天空暖光、海平線上半顆太陽、海面倒影。"""
    width, height = canvas.size
    _fade(canvas, (0, 0, width, y), "#ffaa9659", "#ffcd78cc")
    ring = Image.radial_gradient("L").resize((420, 420)).crop((0, 210 - y, 420, 210))  # 半徑 210 的光暈，20 以內全亮
    _fade(canvas, (x - 210, 0, 420, y), "#fff5bef2", "#ffdc8c00",
          ring.point(lambda v: min(255, max(0, round((v * 210 / 181 - 20) * 255 / 190)))))  # radial_gradient 到邊中點是 181
    _ink(canvas, "#fff3b8", 1, lambda draw, k: draw.pieslice([k * v for v in (x - 40, y - 40, x + 40, y + 40)], 180, 360, fill=255))
    _fade(canvas, (0, y, width, height - y), "#ffbe6e29", "#ffbe6e29")
    for i, wide in enumerate((66, 72, 55, 45, 55, 54, 35, 32, 42)):  # 網站會晃動，這裡取其中一格
        canvas.alpha_composite(Image.new("RGBA", (wide, 3), (255, 236, 170, round(255 * (0.75 - i * 0.07)))),
                               (x - wide // 2, y + 5 + i * 12))


# 沙上的小鯨魚：每段是貝茲曲線的控制點（兩點就是直線）
WHALE = (((0, 0), (4, -24), (52, -26), (66, -2)), ((66, -2), (76, -4), (80, -16)), ((66, -2), (80, -2), (90, -10)),
         ((66, -2), (54, 14), (10, 14), (0, 0)), ((28, -26), (28, -34)), ((28, -34), (21, -40)), ((28, -34), (35, -40)))


def _bezier(points, t):
    while len(points) > 1:
        points = [(a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t) for a, b in zip(points, points[1:])]
    return points[0]


def _sand_whale(canvas, x, y):
    def paint(draw, k):
        def dot(px, py, r):
            draw.ellipse([k * v for v in (x + px - r, y + py - r, x + px + r, y + py + r)], fill=255)
        for points in WHALE:
            for i in range(121):
                dot(*_bezier(points, i / 120), 1.1)
        dot(15, -6, 2)
    _ink(canvas, "#966234", 0.75, paint)


def scene_data(place, assets=ASSETS):
    """那個地點的場景資料；沒有場景圖的地點回 None。"""
    path = assets / "scenes.json"
    data = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {"scenes": {}}
    return dict(data, scene=data["scenes"][place]) if place in data["scenes"] else None


def place_layers(data, act, stall=1, npcs=(), slot=0):
    """場景裡的人、攤子與前景，由後往前；每層的格式同 _person。她先挑位置，鄰居照順序挑；
    一個位置只給一人，組用完就改站 stand（擺攤的那時就沒有攤子），再用完就不畫，跟網站一樣。
    slot 是今天第幾個半小時：打工每半小時換一種工作，一起打工的人做不同的。"""
    here, used, rows = data["scene"], set(), []
    scale, tasks = here.get("people_scale", 1), here.get("tasks")
    mine = tasks[slot % len(tasks)] if tasks and act == "work" else None

    def crowded(spot):  # 跟已經有人的位置靠太近，兩個人會疊在一起
        return any(abs(spot[0] - x) < 40 * scale and abs(spot[1] - y) < 68 * scale for x, y in used)

    def take(group):
        free = [(spot, name == group) for name in dict.fromkeys((group, "stand")) for spot in here["spots"].get(name, ())
                if tuple(spot[:2]) not in used]
        spot, own = next((pick for pick in free if not crowded(pick[0])), free[0] if free else (None, False))
        if spot:
            used.add(tuple(spot[:2]))
        return spot, own

    def add_stall(spot, level):
        name, dx, dy, w, h = here["stalls"][min(max(level, 1), len(here["stalls"])) - 1]
        rows.append((spot[1] + here["stall_depth"], name, spot[0] + dx, spot[1] + dy, w, h, None, None))

    group, pose = mine[:2] if mine else here["her"].get(act) or here["default"]
    spot, own = take(group)
    pose = pose if own else "stand"
    file, *size = data["her_poses"][pose]
    rows.append(_person(size, file, pose, spot, data["standing"], scale))
    if group == "work" and own and "stalls" in here:
        add_stall(spot, stall)
    extra = here.get("group_front", {}).get(group, ()) if own else ()
    workers = 0
    for npc, doing in sorted(npcs, key=lambda row: row[0] != here.get("host")):  # 屋主先入座，陪她坐
        poses = data["npc"].get(npc, {})
        if doing == "sleep":  # 屋主躺在自己床上，被子以下不畫；睡在別處的不畫
            if npc == here.get("host") and "sleep" in poses:
                x, y, quilt = here["bed"]
                w, h, ax, _ = poses["sleep"]
                rows.append((quilt, f"npc/{npc}_sleep_0.png", x - ax, y - 20, w, h, None, quilt + 2))
            continue
        fallback = here["npc_default"][1]
        if doing == "work" and tasks:
            rest = [task for task in tasks if task is not mine]
            group, _, pose = rest[((slot if mine is tasks[0] else 0) + workers) % len(rest)]
            workers += 1
        else:
            group, pose = here["npcs"].get(doing) or here["npc_default"]
        if pose not in poses and fallback not in poses:
            continue  # 沒有這位的圖
        spot, own = take(group)
        row = spot and _npc_row(data, npc, pose if own and pose in poses else fallback, spot, scale)
        if row:
            rows.append(row)
            if group == "work" and own and "stalls" in here:
                add_stall(spot, here["npc_stalls"].get(npc, 1))
    rows += [(depth, name, x, y, w, h, None, None) for name, x, y, w, h, depth in [*here["front"], *extra]]
    return sorted(rows, key=lambda row: row[0])


def compose_place(place, act, stall=1, npcs=(), slot=0, assets=ASSETS):
    """她出門時的實景圖，回傳 PNG bytes；那個地點沒有場景圖就回 None。
    place、act 是 town_runtime.locate() 的結果，stall 是她的攤子 1～3 級，npcs 是也在那裡的鄰居 [(id, 活動)]，
    slot 見 place_layers。鄰居缺圖就改站著或略過；其他素材缺檔、壞檔或 Pillow 讀不了 webp 就丟例外，由呼叫端改畫小屋。"""
    data = scene_data(place, assets)
    if data is None:
        return None
    here = data["scene"]
    credit = here.get("credit") or json.loads((assets / "manifest.json").read_text(encoding="utf-8")).get("credit")
    data["npc"] = {npc: {pose: size for pose, size in poses.items() if (assets / f"npc/{npc}_{pose}_0.png").is_file()}
                   for npc, poses in data["npc"].items()}
    zoom, effect = here.get("zoom", 1), here.get("effects", {}).get(act, {})
    size = tuple(round(side * zoom) for side in here["size"])
    canvas = _need(assets, here["background"], size)
    layers = []
    for _, name, x, y, w, h, foot, clip in place_layers(data, act, stall, npcs, slot):
        sprite = _need(assets, name, (w * zoom, h * zoom))
        if clip is not None:  # 下半身被底圖裡的東西擋住：只留裁切線以上
            sprite = sprite.crop((0, 0, sprite.width, min(sprite.height, max(1, round((clip - y) * zoom)))))
        layers.append((sprite, x * zoom, y * zoom, w * zoom, foot and foot * zoom, name))
    bursts = [(_need(assets, name, (w, h)), x, y) for name, x, y, w, h in effect.get("fireworks", ())]
    if "night_sky" in effect:
        _night_sky(canvas, effect["night_sky"])
    if "sunrise" in effect:
        _sunrise(canvas, *effect["sunrise"])
    if "sand_whale" in effect:
        _sand_whale(canvas, *effect["sand_whale"])
    for burst in bursts:
        _stamp(canvas, *burst)
    for sprite, x, y, w, foot, _ in layers:
        if foot is not None:
            _shadow(canvas, x, w, foot, zoom)
        _stamp(canvas, sprite, x, y)
    if bursts:  # 夜晚：整片調暗，煙火自己發光、也照亮看的人
        _fade(canvas, (0, 0, *size), "#101a4866", "#101a4866")
        light = Image.new("RGBA", size, "#000000")
        for burst in bursts:
            _stamp(light, *burst)
        canvas = ImageChops.add(canvas.convert("RGB"), light.convert("RGB").point(lambda v: round(v * 0.45))).convert("RGBA")
        for sprite, x, y, _, _, name in layers:
            if name.startswith(("pose_", "npc/")):
                sprite.putalpha(sprite.getchannel("A").point(lambda v: round(v * 0.6)))
                _stamp(canvas, sprite, x, y)
    if (here.get("host"), "sleep") in npcs:  # 屋主在睡覺：關燈
        _fade(canvas, (0, 0, *size), "#0e1434cc", "#0e1434cc")
    return _finish(canvas, credit)
