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
        if not token: return None
        if token.startswith("<#") and token.endswith(">"):
            inner = token[2:-1]
            if inner.isdigit():
                ch = guild.get_channel(int(inner))
                if isinstance(ch, discord.TextChannel): return ch
        for ch in guild.text_channels:
            if ch.name.lower() == token.lower(): return ch
        return None

    async def _resolve_member(self, guild: discord.Guild, token: str) -> Optional[discord.Member]:
        token = (token or "").strip()
        if not token: return None
        if token.startswith("<@") and token.endswith(">"):
            inner = token[2:-1]
            if inner.startswith("!"): inner = inner[1:]
            if inner.isdigit():
                m = guild.get_member(int(inner))
                if m: return m
        for m in guild.members:
            if m.display_name.lower() == token.lower() or m.name.lower() == token.lower(): return m
        return None

    async def execute(self, message: discord.Message, action: Dict[str, Any]) -> Dict[str, Any]:
        act = action.get("action", "").lower()

        if act == "reply":
            return {"kind": "reply", "text": action.get("text")}

        if act == "read_channel":
            if not message.guild: return {"kind": "error", "text": "на сервере только"}
            channel = self._resolve_channel(message.guild, action.get("channel", ""))
            if not channel:
                meta = self.store.get_channel_meta(str(message.channel.id))
                channel = self._resolve_channel(message.guild, meta.get("last_target_channel_id", ""))
            if not channel: return {"kind": "error", "text": "не нашла канал"}

            limit = max(1, min(int(action.get("limit") or 30), 80))
            before = action.get("before")
            before_obj = discord.Object(id=int(before)) if before and str(before).isdigit() else None

            items = []
            last_id = ""
            async for msg in channel.history(limit=limit, before=before_obj):
                if msg.id == message.id: continue
                items.append(f"{msg.author.display_name}: {msg.content}")
                last_id = str(msg.id)

            if not items: return {"kind": "observation", "text": "пусто"}

            obs_text = "\n".join(items[::-1])
            anchor = last_id
            self.store.record_read_state(str(message.channel.id), target_channel_id=str(channel.id), limit=limit, anchor_message_id=anchor)

            return {"kind": "observation", "text": obs_text, "channel_name": channel.name}

        if act == "send_message":
            if not message.guild: return {"kind": "error"}
            channel = self._resolve_channel(message.guild, action.get("channel", ""))
            if channel and action.get("text"):
                await self.safe_send(channel, action["text"])
                return {"kind": "status", "text": f"отправила в {channel.name}"}
            return {"kind": "error"}

        if act == "ping_user":
            if not message.guild: return {"kind": "error"}
            member = await self._resolve_member(message.guild, action.get("user", ""))
            if member:
                await self.safe_send(message.channel, f"{member.mention} {action.get('text', '')}")
                return {"kind": "status", "text": f"позвала {member.display_name}"}
            return {"kind": "error"}

        if act == "remember":
            self.store.upsert_fact(str(message.author.id), message.author.display_name, action.get("key"), action.get("value") or action.get("text"))
            return {"kind": "status", "text": "запомнила"}

        if act == "react":
            reaction = action.get("reaction")
            if reaction:
                try:
                    await message.add_reaction(reaction)
                    self.store.record_autonomy_state(str(message.channel.id), interjection_type="react")
                    return {"kind": "status", "text": f"поставила {reaction}"}
                except Exception: pass
            return {"kind": "ignore"}

        return {"kind": "ignore"}
