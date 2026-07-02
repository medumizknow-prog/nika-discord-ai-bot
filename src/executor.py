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
            token = token[2:-1]
        if token.isdigit():
            ch = guild.get_channel(int(token))
            return ch if isinstance(ch, discord.TextChannel) else None
        low = token.lower().strip("# ")
        for ch in guild.text_channels:
            if ch.name.lower() == low:
                return ch
        return None

    async def _resolve_member(self, guild: discord.Guild, token: str) -> Optional[discord.Member]:
        token = (token or "").strip()
        if not token: return None
        if token.startswith("<@") and token.endswith(">"):
            inner = token[2:-1].strip("!&")
            if inner.isdigit():
                mid = int(inner)
                return guild.get_member(mid) or await guild.fetch_member(mid)

        token = token.lower().strip("@ ")
        for member in guild.members:
            if member.display_name.lower() == token or member.name.lower() == token:
                return member

        rows = self.store.cur.execute(
            "SELECT user_id FROM user_cards WHERE LOWER(display_name) = ? OR LOWER(username) = ?",
            (token, token)
        ).fetchall()
        for row in rows:
            try: return guild.get_member(int(row["user_id"])) or await guild.fetch_member(int(row["user_id"]))
            except: continue
        return None

    async def execute(self, message: discord.Message, action: Dict[str, Any]) -> Dict[str, Any]:
        act = (action.get("action") or "").strip().lower()
        if act in {"ignore", ""}: return {"kind": "ignore"}
        if act == "reply": return {"kind": "reply", "text": action.get("text")}

        if act == "remember":
            key = (action.get("key") or "note").strip()
            value = (action.get("value") or action.get("text") or "").strip()
            if not value: return {"kind": "error", "text": "нечего запоминать"}
            self.store.upsert_fact(str(message.author.id), message.author.display_name, key, value, source="explicit")
            self.store.adjust_affinity(str(message.author.id), 1)
            return {"kind": "status", "text": f"запомнила: {key} — {value}"}

        if act == "read_channel":
            if not message.guild: return {"kind": "error", "text": "Я не в гильдии"}
            ch_token = action.get("channel")
            channel = self._resolve_channel(message.guild, ch_token) if ch_token else message.channel
            if not channel: return {"kind": "error", "text": "Канал не найден"}

            perms = channel.permissions_for(message.guild.me)
            if not perms.view_channel or not perms.read_message_history:
                return {"kind": "error", "text": "У меня нет прав читать этот канал"}

            limit = max(1, min(int(action.get("limit") or 30), 100))
            before_id = action.get("before")
            before_obj = discord.Object(id=int(before_id)) if before_id and str(before_id).isdigit() else None

            items = []
            async for msg in channel.history(limit=limit, before=before_obj, oldest_first=False):
                if msg.id == message.id: continue
                items.append({
                    "id": str(msg.id),
                    "author": msg.author.display_name,
                    "text": (msg.content or "").strip() or "[вложение/пусто]"
                })

            if not items:
                self.store.record_read_state(str(message.channel.id), target_channel_id=str(channel.id), limit=limit)
                return {"kind": "observation", "channel_name": channel.name, "text": ""}

            items.reverse()
            anchor_id = items[0]["id"]
            self.store.record_read_state(
                str(message.channel.id),
                target_channel_id=str(channel.id),
                limit=limit,
                anchor_message_id=anchor_id,
                first_message_id=items[0]["id"],
                last_message_id=items[-1]["id"]
            )
            return {
                "kind": "observation",
                "channel_id": str(channel.id),
                "channel_name": channel.name,
                "text": "\n".join([f"{i['author']}: {i['text']}" for i in items])
            }

        if act == "send_message":
            if not message.guild: return {"kind": "error", "text": "Я не в гильдии"}
            channel = self._resolve_channel(message.guild, action.get("channel"))
            text = action.get("text")
            if not channel or not text: return {"kind": "error", "text": "не хватает данных"}
            perms = channel.permissions_for(message.guild.me)
            if not perms.send_messages: return {"kind": "error", "text": "не могу туда писать"}
            await self.safe_send(channel, text)
            return {"kind": "status", "text": f"отправила в {channel.name}"}

        if act == "react":
            target = message
            reaction = action.get("reaction")
            if not reaction: return {"kind": "ignore"}
            if not message.content and isinstance(message.channel, discord.TextChannel):
                async for m in message.channel.history(limit=5):
                    if m.id != message.id:
                        target = m
                        break
            try:
                await target.add_reaction(reaction)
                self.store.record_autonomy_state(str(message.channel.id), interjection_type="react")
                return {"kind": "status", "text": f"реакция {reaction}"}
            except: return {"kind": "error", "text": "не смогла поставить реакцию"}

        if act == "ping_user":
            if not message.guild: return {"kind": "error", "text": "Я не в гильдии"}
            member = await self._resolve_member(message.guild, action.get("user"))
            if not member: return {"kind": "error", "text": "Юзер не найден"}
            text = action.get("text") or "тут тебя зовут"
            await self.safe_send(message.channel, f"{member.mention} {text}")
            return {"kind": "status", "text": f"позвала {member.display_name}"}

        if act == "post_thought":
            if not message.guild: return {"kind": "error", "text": "Я не в гильдии"}
            text = action.get("text")
            if not text: return {"kind": "error", "text": "мысль пустая"}
            # Thought channel name from settings
            channel = discord.utils.get(message.guild.text_channels, name=self.settings.thought_channel_name)
            if not channel: return {"kind": "error", "text": "канал мыслей не найден"}
            await self.safe_send(channel, text)
            return {"kind": "status", "text": "мысль записана"}

        return {"kind": "ignore"}
