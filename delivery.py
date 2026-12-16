# 內嵌自 repo shared/delivery.py（2026-12-17 複製；原正本在私人 repo，這份是本插件自己的版本，可獨立修改）。
"""背景主動發訊與送達判定（本插件自帶的版本）。

    from . import delivery
    state, message_id = await delivery.send_text(self.context, umo, text, images=(), before_send=reserve)

回傳狀態：sent（確定送達）、deferred（before_send 說先不要）、failed（確定沒送）、unknown（超時或沒回執）。
Discord 直接用頻道 API 拿訊息 ID 當回執；其他平台走 context.send_message。
"""

from __future__ import annotations

import asyncio
import logging
from contextlib import ExitStack

try:
    from astrbot.api import logger  # 依呼叫的插件模組分流到插件自己的 logger
except Exception:  # 離線測試
    logger = logging.getLogger("astrbot")
# 記錄前綴用插件名（正式載入名像 data.plugins.astrbot_plugin_xxx.delivery）
_TAG = next((part.removeprefix("astrbot_plugin_") for part in __name__.split(".")
             if part.startswith("astrbot_plugin_")), "shared")


def group_umo(umo: str) -> bool:
    parts = umo.split(":")
    return len(parts) == 3 and bool(parts[0] and parts[2]) and parts[1] == "GroupMessage"


async def show_typing(context, umo: str, text: str) -> None:
    """Discord 正在輸入（discord_typing 插件）；插件不在、停用或出錯就略過。"""
    try:
        meta = context.get_registered_star("astrbot_plugin_discord_typing")
        star = getattr(meta, "star_cls", None) if getattr(meta, "activated", True) else None
        if callable(getattr(star, "show_typing", None)):
            await star.show_typing(umo, text)
    except Exception:
        pass


async def send_text(context, umo: str, text: str, *, images=(), before_send=lambda: True,
                    typing: bool = True) -> tuple[str, str]:
    """回傳狀態與 Discord 訊息 ID。超時或未取得回執視為不明。"""
    async def send():
        platform_id, kind, session_id = umo.split(":", 2)
        platforms = getattr(getattr(context, "platform_manager", None), "platform_insts", ())
        platform = next((p for p in platforms if p.meta().id == platform_id), None)
        if platform is not None and platform.meta().name == "discord":
            import discord

            client = platform.client
            if client.user is None or kind not in ("GroupMessage", "FriendMessage"):
                return "failed", ""
            channel_id = int(session_id.rsplit("_", 1)[-1])
            channel = client.get_channel(channel_id) or await client.fetch_channel(channel_id)
            if (channel.id != channel_id or (getattr(channel, "guild", None) is not None) != group_umo(umo)
                    or not isinstance(channel, discord.abc.Messageable)):
                return "failed", ""
            with ExitStack() as stack:
                files = []
                for path in images:
                    attachment = discord.File(str(path))
                    stack.callback(attachment.close)
                    files.append(attachment)
                if not before_send():
                    return "deferred", ""
                extra = {"files": files} if files else {}  # py-cord 看到 files=[] 也會改走上傳附件的格式
                receipt = await channel.send(content=text, allowed_mentions=discord.AllowedMentions.none(), **extra)
            message_id = getattr(receipt, "id", None)
            if (type(message_id) is int and message_id > 0
                    and getattr(getattr(receipt, "channel", None), "id", None) == channel_id):
                return "sent", str(message_id)
            return "unknown", ""

        from astrbot.api.event import MessageChain

        chain = MessageChain().message(text)
        for path in images:
            chain.file_image(str(path))
        if not before_send():
            return "deferred", ""
        result = await context.send_message(umo, chain)
        if result is True:
            return "sent", ""
        return ("failed" if result is False else "unknown"), ""

    if typing:  # Discord 正在輸入：在最後檢查與送達逾時之前先顯示
        await show_typing(context, umo, text)
    try:
        state, message_id = await asyncio.wait_for(send(), timeout=20)
    except Exception as exc:
        logger.warning(f"[{_TAG}] 背景發訊結果不明：{type(exc).__name__}")
        return "unknown", ""
    if state in ("failed", "unknown"):
        logger.warning(f"[{_TAG}] 背景發訊狀態：{state}")
    return state, message_id
