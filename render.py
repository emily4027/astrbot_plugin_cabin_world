"""用 Pillow 畫房間，缺少正式 PNG 時以色塊補上。"""

from contextlib import contextmanager
from io import BytesIO
import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile

from PIL import Image, ImageDraw, ImageFilter, ImageFont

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
    return sprite.resize(size, Image.Resampling.LANCZOS) if size and sprite.size != tuple(size) else sprite


FONT_PATH = ""  # 設定 font_path（空＝自動找 Windows 微軟正黑體或 Linux Noto CJK）


def _font(size=17):
    fonts = ((Path(FONT_PATH),) if FONT_PATH else ()) + (
             Path(os.environ.get("WINDIR", "")) / "Fonts" / "msjh.ttc",
             Path("/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"))
    for path in fonts:
        if path.is_file():
            return ImageFont.truetype(str(path), size)
    return ImageFont.load_default()


def slot_shift(manifest, room):
    """{格位: (dx, dy)}；只含已擺家具的格位。pos 不合法就用 0 號位置。"""
    shift = {}
    for row in room["slots"]:
        options = manifest.get("slot_positions", {}).get(row["slot"]) or [[0, 0]]
        index = row.get("pos", 0)
        shift[row["slot"]] = tuple(options[index] if type(index) is int and 0 <= index < len(options) else options[0])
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
        draws.append((sleep["depth"], sleep["file"], sleep["x"], sleep["y"], None, None))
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
                          x - pose["anchor"][0], y - pose["anchor"][1], None, None))
            prop = manifest.get("garden", {}).get(spot.get("prop", "")) if spot.get("prop") else None
            if prop:
                # 手邊的道具（例：澆水壺）放在她腳邊前方
                draws.append((y + 1, prop["file"], x + 14, y - prop["h"], prop["w"], prop["h"]))
        else:
            # 整張替換圖（例：坐在電腦椅上打字），x、y 是左上角
            draws.append((spot.get("depth", y), name, x, y, spot.get("w"), spot.get("h")))
    return sorted(draws, key=lambda row: row[0])


def compose(room, life=None, assets=ASSETS):
    """回傳 PNG bytes，不落地：同時有人參觀時才不會拿到別人那張。
    底圖＋固定家具＋已擺家具＋她（依 depth 由後往前疊）；睡覺時她躺在床上、關燈只留燈光。"""
    manifest = json.loads((assets / "manifest.json").read_text(encoding="utf-8"))
    size = tuple(manifest.get("size") or SIZE)
    canvas = _sprite(assets, manifest["background"], size) or Image.new("RGBA", size, "#c9955f")
    shift = slot_shift(manifest, room)
    for _, name, x, y, w, h in scene(manifest, room, life):
        sprite = _sprite(assets, name, (w, h) if w else None)
        if sprite is not None:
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
    credit = manifest.get("credit")
    if credit:
        font = _font(13)
        box = ImageDraw.Draw(canvas).textbbox((0, 0), credit, font=font)
        ImageDraw.Draw(canvas).text((size[0] - box[2] - 10, size[1] - box[3] - 8), credit, fill=(255, 255, 255, 200),
                                    font=font, stroke_width=2, stroke_fill=(40, 30, 30, 200))
    output = BytesIO()
    canvas.convert("RGB").save(output, format="PNG", optimize=True)
    return output.getvalue()
