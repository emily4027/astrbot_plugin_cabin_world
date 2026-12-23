"""小屋共用的當地日曆。未指定時保留電腦原本的無時區 datetime。"""

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

_zone = None


def configure(name=None):
    global _zone
    try:
        _zone = ZoneInfo(name) if name else None
    except (ZoneInfoNotFoundError, ValueError, OSError):
        _zone = None
        from astrbot.api import logger  # 用到才載入：帳本等純邏輯檔沒有 AstrBot 也要能用

        logger.warning("[cabin_world] 找不到所在地時區資料，改用電腦時區，請確認已安裝 tzdata")


def local_time(t):
    return datetime.fromtimestamp(t, _zone)


def local_stamp(day, minutes=0):
    """從當地日曆反推時間。重複時刻取第一次，跳過的時刻取跳時後第一分鐘。"""
    wall = datetime.combine(day, datetime.min.time()) + timedelta(minutes=minutes)
    if _zone is None:
        return wall.timestamp()
    stamp = wall.replace(tzinfo=_zone).timestamp()
    if local_time(stamp).replace(tzinfo=None) > wall:
        while local_time(stamp - 60).replace(tzinfo=None) >= wall:
            stamp -= 60
    return stamp
