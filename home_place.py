"""自願填寫的所在地。網路回應只取需要的欄位，公開房間只取天氣詞。"""

import asyncio
from hashlib import sha256
from http.client import HTTPException
import json
import os
import re
from urllib.parse import urlencode

from astrbot.api import logger

from .garden import RAIN_CODES
from .local_time import configure, local_time
from .zh import same

SEARCH = "https://geocoding-api.open-meteo.com/v1/search"
FORECAST = "https://api.open-meteo.com/v1/forecast"
INTERVAL = 90 * 60
MAX_AGE = 6 * 3600

# 地名庫的中文收得不齊，「釜山」「雪梨」還會對到別國同名小村：常見城市直接用英文名＋國碼查。繁簡體都認得。
CITIES = {same(name): (english, code) for code, rows in {
    "TW": "台北 Taipei,新北 New Taipei,桃園 Taoyuan,台中 Taichung,台南 Tainan,高雄 Kaohsiung,基隆 Keelung,新竹 Hsinchu,"
          "嘉義 Chiayi,宜蘭 Yilan,花蓮 Hualien,台東 Taitung,屏東 Pingtung,彰化 Changhua,南投 Nantou,苗栗 Miaoli",
    "HK": "香港 Hong Kong", "MO": "澳門 Macau", "SG": "新加坡 Singapore",
    "JP": "東京 Tokyo,大阪 Osaka,京都 Kyoto,札幌 Sapporo,福岡 Fukuoka,名古屋 Nagoya,橫濱 Yokohama,神戶 Kobe,仙台 Sendai,廣島 Hiroshima,那霸 Naha",
    "KR": "首爾 Seoul,釜山 Busan,仁川 Incheon",
    "CN": "北京 Beijing,上海 Shanghai,廣州 Guangzhou,深圳 Shenzhen,成都 Chengdu,重慶 Chongqing,杭州 Hangzhou,南京 Nanjing,武漢 Wuhan,西安 Xi'an",
    "MY": "吉隆坡 Kuala Lumpur,檳城 George Town,乔治市 George Town,新山 Johor Bahru", "TH": "曼谷 Bangkok,清邁 Chiang Mai",
    "VN": "河內 Hanoi,胡志明市 Ho Chi Minh City", "PH": "馬尼拉 Manila", "ID": "雅加達 Jakarta", "IN": "孟買 Mumbai,新德里 New Delhi",
    "AE": "杜拜 Dubai,迪拜 Dubai", "TR": "伊斯坦堡 Istanbul,伊斯坦布尔 Istanbul", "EG": "開羅 Cairo", "RU": "莫斯科 Moscow",
    "GB": "倫敦 London", "FR": "巴黎 Paris", "DE": "柏林 Berlin,慕尼黑 Munich,法蘭克福 Frankfurt am Main", "IT": "羅馬 Rome,米蘭 Milan",
    "ES": "馬德里 Madrid,巴塞隆納 Barcelona,巴塞罗那 Barcelona", "NL": "阿姆斯特丹 Amsterdam", "AT": "維也納 Vienna", "CH": "蘇黎世 Zurich",
    "US": "紐約 New York,洛杉磯 Los Angeles,舊金山 San Francisco,西雅圖 Seattle,芝加哥 Chicago,波士頓 Boston,休士頓 Houston,休斯顿 Houston,休斯敦 Houston,拉斯維加斯 Las Vegas,檀香山 Honolulu,火奴鲁鲁 Honolulu",
    "CA": "多倫多 Toronto,溫哥華 Vancouver,蒙特婁 Montreal,蒙特利尔 Montreal", "BR": "聖保羅 Sao Paulo",
    "AU": "雪梨 Sydney,悉尼 Sydney,墨爾本 Melbourne,布里斯本 Brisbane,布里斯班 Brisbane", "NZ": "奧克蘭 Auckland"}.items()
    for name, english in (row.split(" ", 1) for row in rows.split(","))}


def write_json(path, value):
    tmp = path.with_name(path.name + f".{os.getpid()}.tmp")
    tmp.write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, path)


def _read(path):
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
        return value if isinstance(value, dict) else {}
    except (ValueError, OSError, RecursionError):
        return {}


def _request(url, **params):
    from urllib.request import Request, urlopen

    request = Request(url + "?" + urlencode(params), headers={"User-Agent": "WeatherClient/1.0"})
    with urlopen(request, timeout=10) as response:
        data = response.read(65537)
    if len(data) > 65536:
        raise ValueError
    return json.loads(data)


def _number(value, low, high):
    if type(value) not in (float, int) or not low <= value <= high:
        raise ValueError
    return value


def _zone(value):
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9_+-]+(?:/[A-Za-z0-9_+-]+)*", value):
        raise ValueError
    return value


def _name(value):
    if not isinstance(value, str) or not re.fullmatch(r"[\w .’'()/+-]{1,100}", value):
        raise ValueError
    return value


def _location(row):
    return dict(name=_name(row["name"]), country=_name(row.get("country") or row["name"]), timezone=_zone(row["timezone"]),
                latitude=round(_number(row["latitude"], -90, 90), 2),
                longitude=round(_number(row["longitude"], -180, 180), 2))


def _country(value):
    word = same(value).casefold()
    return {"义大利": "意大利", "纽西兰": "新西兰", "澳洲": "澳大利亚", "南韩": "韩国"}.get(word, word)


def resolve(setting):
    city, comma, country = setting.replace("，", ",").partition(",")
    city, country = city.strip(), country.strip()
    if comma and re.fullmatch(r"[+\-.\d\s]+", city):
        return dict(latitude=round(_number(float(city), -90, 90), 2),
                    longitude=round(_number(float(country), -180, 180), 2))
    if not city or len(setting) > 150 or (comma and not country) or not any(c.isalpha() for c in city):
        raise ValueError
    matches, short = [], same(city)
    english, code = CITIES.get(short) or CITIES.get(short.removesuffix("市")) or ("", "")
    if english and not country:
        country = code
    for query in (english,) if english else (city, city + "市"):
        payload = _request(SEARCH, name=query, count=10, language="zh", format="json")
        for row in payload.get("results", []):
            try:
                if not str(row.get("feature_code", "PPL")).startswith(("PPL", "PCL")):
                    continue  # 機場、湖、山不算城市
                place = _location(row)
                if country and _country(country) not in (_country(place["country"]), str(row.get("country_code")).casefold()):
                    continue
                matches.append((_number(row.get("population") or 0, 0, 10**10), place))
            except (KeyError, ValueError, TypeError, AttributeError):
                continue
    return max(matches, key=lambda pair: pair[0])[1]


def weather_word(code):
    if type(code) is not int:
        raise ValueError
    if code in RAIN_CODES:
        return "雷雨" if code >= 95 else "雨"
    if code in (71, 73, 75, 77, 85, 86):
        return "雪"
    if code in (45, 48):
        return "霧"
    if code in (0, 1, 2, 3):
        return "多雲" if code else "晴"
    raise ValueError


def forecast(place, now):
    data = _request(FORECAST, latitude=f"{place['latitude']:.2f}", longitude=f"{place['longitude']:.2f}",
                    current="temperature_2m,precipitation,weather_code,is_day",
                    daily="precipitation_probability_max,weather_code", forecast_days=2,
                    timezone=place.get("timezone", "auto"))
    if "timezone" not in place:
        zone = _zone(data["timezone"])
        place = dict(place, timezone=zone, name=zone.split("/")[-1].replace("_", " "), country="座標定位")
    cur, daily = data["current"], data["daily"]
    days = {}
    for day, prob, code in zip(daily["time"], daily["precipitation_probability_max"], daily["weather_code"], strict=True):
        if not re.fullmatch(r"\d{4}-\d\d-\d\d", day) or type(code) is not int:
            raise ValueError
        days[day] = dict(word=weather_word(code), probability=_number(prob, 0, 100))
    code = cur["weather_code"]
    if type(code) is not int or type(cur["is_day"]) is not int or cur["is_day"] not in (0, 1) or not days:
        raise ValueError
    return place, dict(t=now, code=code, word=weather_word(code), temp=_number(cur["temperature_2m"], -120, 80),
                       precip=_number(cur["precipitation"], 0, 2000), is_day=bool(cur["is_day"]), days=days)


def raining(weather):
    return bool(weather and (weather["code"] in RAIN_CODES or (weather["precip"] > 0 and weather["word"] != "雪")))


class HomePlace:
    def __init__(self, cfg, directory):
        mode = cfg("life_source_mode", "builtin")
        setting = cfg("home_place", "") if mode in ("builtin", "llm") else ""
        self.setting = setting.strip() if isinstance(setting, str) else ""
        self.cache_key = sha256(self.setting.encode()).hexdigest()
        self.path = directory / "home_place.json"
        self.place = self.current = self.task = None
        self.retry = float("-inf")
        self.errors = set()
        self.choices = {}

    @property
    def label(self):
        """跟模型說的地名：照使用者自己填的字（地名庫回的是簡體）；填座標就用查到的名稱。"""
        typed = self.setting.replace("，", ",").partition(",")[0].strip()
        return typed if any(c.isalpha() for c in typed) else self.place["name"]

    def _warn(self, message):
        if message not in self.errors:
            logger.warning("[cabin_world] " + message)
            self.errors.add(message)

    def _use(self, place):
        self.place = place
        configure(place["timezone"])
        logger.info(f"[cabin_world] 所在地：{place['name']}，{place['country']}，{place['timezone']}")

    def _save(self):
        try:
            write_json(self.path, dict(setting=self.cache_key, place=self.place, weather=self.current, choices=self.choices))
        except OSError:
            self._warn("所在地快取寫入失敗，重啟後可能需要重新查詢")

    async def start(self, now):
        configure()
        if not self.setting:
            return
        saved = _read(self.path)
        if saved.get("setting") == self.cache_key:
            try:
                self._use(_location(saved["place"]))
                choices = saved.get("choices")
                if isinstance(choices, dict):
                    self.choices = {k: v for k, v in choices.items() if type(v) is bool}
                weather = saved["weather"]
                if weather and 0 <= now - weather["t"] <= MAX_AGE:
                    weather["word"] = weather_word(weather["code"])
                    _number(weather["temp"], -120, 80)
                    _number(weather["precip"], 0, 2000)
                    if isinstance(weather["days"], dict) and type(weather["is_day"]) is bool:
                        for daily in weather["days"].values():
                            if daily["word"] not in ("晴", "多雲", "霧", "雨", "雷雨", "雪"):
                                raise ValueError
                            _number(daily["probability"], 0, 100)
                        self.current = weather
                        self.retry = weather["t"] + INTERVAL
            except (KeyError, TypeError, ValueError, OverflowError):
                pass
        if not self.current or now >= self.retry:
            await self.refresh(now)

    async def refresh(self, now):
        if not self.setting:
            return
        self.retry = now + INTERVAL
        try:
            place = self.place or await asyncio.wait_for(asyncio.to_thread(resolve, self.setting), 10)
            if not self.place and "timezone" in place:
                self._use(place)
                self._save()
            place, self.current = await asyncio.wait_for(asyncio.to_thread(forecast, place, now), 10)
            if not self.place:
                self._use(place)
            self._save()
        except (OSError, HTTPException, asyncio.TimeoutError, KeyError, TypeError, ValueError,
                AttributeError, RecursionError, OverflowError):
            self._warn("天氣更新失敗，最多沿用六小時" if self.place else "所在地查詢失敗，暫用電腦時間，稍後重試；一直失敗請改填英文城市名或「緯度,經度」")

    def poll(self, now):
        if self.setting and now >= self.retry and (not self.task or self.task.done()):
            self.task = asyncio.create_task(self.refresh(now))

    async def stop(self):
        if self.task:
            self.task.cancel()
            await asyncio.gather(self.task, return_exceptions=True)
        configure()

    def weather(self, now):
        if self.current and 0 <= now - self.current["t"] <= MAX_AGE:
            day = local_time(now).date().isoformat()
            result = self.current.copy()
            today = result.pop("days").get(day)
            if today:
                result.update(today_word=today["word"], rain_prob_max=today["probability"])
            return result

    def indoors(self, day, row, weather):
        key = f"{day}|{row['start']}|{row['end']}|{row['use']}"
        if key not in self.choices:
            self.choices[key] = raining(weather)
            recent = sorted({k[:10] for k in self.choices}, reverse=True)[:4]
            self.choices = {k: v for k, v in self.choices.items() if k[:10] in recent}
            self._save()
        return self.choices.get(key, False)
