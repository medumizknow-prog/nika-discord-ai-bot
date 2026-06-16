from __future__ import annotations

import asyncio
from typing import Any, Dict, Optional

import aiohttp
import discord


class ActionExecutor:
    def __init__(self, settings, store):
        self.settings = settings
        self.store = store

    async def safe_reply(self, message: discord.Message, text: str, retries: int = 3):
        for attempt in range(retries):
            try:
                return await message.reply(text)
            except (discord.errors.DiscordServerError, aiohttp.ClientError, asyncio.TimeoutError):
                if attempt < retries - 1:
                    await asyncio.sleep(2 * (attempt + 1))
                    continue
                raise
            except discord.errors.HTTPException as e:
                if getattr(e, "status", None) in (500, 502, 503, 504) and attempt < retries - 1:
                    await asyncio.sleep(2 * (attempt + 1))
                    continue
                raise

    async def safe_send(self, channel, text: str, retries: int = 3):
        for attempt in range(retries):
            try:
                return await channel.send(text)
            except (discord.errors.DiscordServerError, aiohttp.ClientError, asyncio.TimeoutError):
                if attempt < retries - 1:
                    await asyncio.sleep(2 * (attempt + 1))
                    continue
                raise
            except discord.errors.HTTPException as e:
                if getattr(e, "status", None) in (500, 502, 503, 504) and attempt < retries - 1:
                    await asyncio.sleep(2 * (attempt + 1))
                    continue
                raise

    def _resolve_channel(self, guild: discord.Guild, token: str) -> Optional[discord.TextChannel]:
        token = (token or "").strip()
        if not token:
            return None
        if token.startswith("<#") and token.endswith(">") and token[2:-1].isdigit():
            ch = guild.get_channel(int(token[2:-1]))
            return ch if isinstance(ch, discord.TextChannel) else None
        if token.isdigit():
            ch = guild.get_channel(int(token))
            return ch if isinstance(ch, discord.TextChannel) else None

        low = token.lower().strip().replace("#", "")
        for ch in guild.text_channels:
            if ch.name.lower() == low or low in ch.name.lower():
                return ch
        return None

    async def _resolve_member(self, guild: discord.Guild, token: str) -> Optional[discord.Member]:
        token = (token or "").strip()
        if not token:
            return None
        if token.startswith("<@") and token.endswith(">"):
            inner = token[2:-1].replace("!", "")
            if inner.isdigit():
                mid = int(inner)
                member = guild.get_member(mid)
                if member: return member
                try: return await guild.fetch_member(mid)
                except Exception: pass

        low = token.replace("@", "").lower()
        for member in guild.members:
            if member.display_name.lower() == low or member.name.lower() == low or str(member.id) == low:
                return member

        rows = self.store.cur.execute(
            "SELECT user_id FROM user_cards WHERE LOWER(display_name) = ? OR LOWER(username) = ?",
            (low, low)
        ).fetchall()
        for row in rows:
            try:
                return await guild.fetch_member(int(row["user_id"]))
            except Exception:
                continue
        return None

    async def execute(self, message: discord.Message, action: Dict[str, Any]) -> Dict[str, Any]:
        act = (action.get("action") or "").strip().lower()
        if act == "ignore":
            return {"kind": "ignore"}

        if act == "reply":
            return {"kind": "reply", "text": (action.get("text") or "").strip()}

        if act == "read_channel":
            if not message.guild:
                return {"kind": "error", "text": "Только на сервере."}

            channel_token = (action.get("channel") or "").strip()
            channel = self._resolve_channel(message.guild, channel_token) if channel_token else message.channel

            if not channel or not isinstance(channel, discord.TextChannel):
                return {"kind": "error", "text": "Канал не найден."}

            perms = channel.permissions_for(message.guild.me)
            if not perms.view_channel or not perms.read_message_history:
                return {"kind": "error", "text": "Нет прав читать этот канал."}

            limit = max(1, min(int(action.get("limit") or 30), 80))
            before = (action.get("before") or "").strip()
            before_obj = discord.Object(id=int(before)) if before.isdigit() else None

            items = []
            async for msg in channel.history(limit=limit, before=before_obj, oldest_first=False):
                if msg.id == message.id: continue
                author = msg.author.display_name
                body = (msg.content or "").strip() or "[файл]"
                items.append({"id": str(msg.id), "author": author, "text": body})

            if not items:
                return {"kind": "observation", "channel_id": str(channel.id), "channel_name": channel.name, "text": ""}

            items.reverse()
            first_id = items[0]["id"]
            last_id = items[-1]["id"]

            self.store.record_read_state(
                str(message.channel.id),
                target_channel_id=str(channel.id),
                limit=limit,
                anchor_message_id=first_id,
                first_message_id=first_id,
                last_message_id=last_id
            )

            return {
                "kind": "observation",
                "channel_id": str(channel.id),
                "channel_name": channel.name,
                "text": "\n".join(f"{it['author']}: {it['text']}" for it in items),
                "first_message_id": first_id,
                "last_message_id": last_id
            }

        if act == "send_message":
            if not message.guild: return {"kind": "error", "text": "Только на сервере."}
            channel = self._resolve_channel(message.guild, (action.get("channel") or "").strip())
            text = (action.get("text") or "").strip()
            if not channel or not text: return {"kind": "error", "text": "Чего-то не хватает."}
            if not channel.permissions_for(message.guild.me).send_messages:
                return {"kind": "error", "text": "Нет прав писать туда."}
            await self.safe_send(channel, text)
            return {"kind": "status", "text": f"отправила в {channel.name}"}

        if act == "react":
            reaction = (action.get("reaction") or "").strip()
            if not reaction: return {"kind": "ignore"}
            try:
                target = message
                async for msg in message.channel.history(limit=2):
                    if msg.id != message.id:
                        target = msg
                        break
                await target.add_reaction(reaction)
                return {"kind": "status", "text": f"поставила {reaction}"}
            except Exception:
                return {"kind": "error", "text": "не смогла"}

        return {"kind": "ignore"}
