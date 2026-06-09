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
            try: return await message.reply(text)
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
            try: return await channel.send(text)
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
        if token.startswith("<#") and token.endswith(">") and token[2:-1].isdigit():
            ch = guild.get_channel(int(token[2:-1]))
            return ch if isinstance(ch, discord.TextChannel) else None
        if token.isdigit():
            ch = guild.get_channel(int(token))
            return ch if isinstance(ch, discord.TextChannel) else None
        if token.startswith("#"): token = token[1:]
        low = token.lower().strip()
        for ch in guild.text_channels:
            if ch.name.lower() == low or low in ch.name.lower(): return ch
        return None

    async def _resolve_member(self, guild: discord.Guild, token: str) -> Optional[discord.Member]:
        token = (token or "").strip()
        if not token: return None
        if token.startswith("<@") and token.endswith(">"):
            inner = token[2:-1].lstrip("!")
            if inner.isdigit():
                mid = int(inner)
                member = guild.get_member(mid)
                if member: return member
                try: return await guild.fetch_member(mid)
                except Exception: pass

        token_clean = token.replace("@", "").replace("<", "").replace(">", "").replace("!", "").strip().lower()
        # Direct check in guild members
        for member in guild.members:
            if member.display_name.lower() == token_clean or member.name.lower() == token_clean or str(member.id) == token_clean:
                return member

        # SQL search across profiles and user_cards
        sql = """
            SELECT user_id FROM profiles WHERE LOWER(display_name) LIKE ? OR LOWER(preferred_name) LIKE ? OR LOWER(username) LIKE ?
            UNION
            SELECT user_id FROM user_cards WHERE LOWER(display_name) LIKE ? OR LOWER(username) LIKE ?
            LIMIT 10
        """
        pattern = f"%{token_clean}%"
        rows = self.store.cur.execute(sql, (pattern, pattern, pattern, pattern, pattern)).fetchall()
        for row in rows:
            try:
                uid = int(row["user_id"])
                member = guild.get_member(uid) or await guild.fetch_member(uid)
                if member: return member
            except Exception: continue
        return None

    async def execute(self, message: discord.Message, action: Dict[str, Any]) -> Dict[str, Any]:
        act = (action.get("action") or "").strip().lower()
        if act in {"ignore", ""}: return {"kind": "ignore"}
        if act == "reply": return {"kind": "reply", "text": (action.get("text") or "").strip()}

        if act == "remember":
            key, value = (action.get("key") or "note").strip(), (action.get("value") or action.get("text") or "").strip()
            if not value: return {"kind": "error", "text": "Окей, но запоминать нечего."}
            self.store.upsert_fact(str(message.author.id), message.author.display_name, key, value, confidence=0.95, source="explicit")
            self.store.append_profile_note(str(message.author.id), f"{key}: {value}")
            self.store.adjust_affinity(str(message.author.id), 1)
            self.store.add_episode(str(message.channel.id), str(message.guild.id) if message.guild else "", str(message.author.id), message.author.display_name, f"Запомнила: {key} — {value}", episode_type="memory")
            return {"kind": "status", "text": f"Окей, запомнила: {key} — {value}"}

        if act == "read_channel":
            if not message.guild: return {"kind": "error", "text": "Это работает только на сервере."}
            channel_token = (action.get("channel") or "").strip()
            channel = self._resolve_channel(message.guild, channel_token) if channel_token else None
            if not channel:
                last_meta = self.store.get_channel_meta(str(message.channel.id)) or {}
                channel = self._resolve_channel(message.guild, (last_meta.get("last_target_channel_id") or "").strip())
            if not channel: return {"kind": "error", "text": "Канал не найден."}

            perms = channel.permissions_for(message.guild.me)
            if perms and (not perms.view_channel or not perms.read_message_history):
                return {"kind": "error", "text": "У меня нет прав читать тот канал."}

            limit = max(1, min(int(action.get("limit") or 30), 80))
            before = (action.get("before") or "").strip()
            history_kwargs = {"limit": limit, "oldest_first": False}
            if before.isdigit(): history_kwargs["before"] = discord.Object(id=int(before))

            items = []
            async for msg in channel.history(**history_kwargs):
                if msg.id == message.id: continue
                author = msg.author.display_name if hasattr(msg.author, "display_name") else msg.author.name
                items.append({"id": str(msg.id), "author": author, "text": (msg.content or "").strip() or "[без текста]"})

            if not items:
                # Preserve existing anchor if we hit the end
                self.store.record_read_state(str(message.channel.id), target_channel_id=str(channel.id), limit=limit)
                return {"kind": "observation", "channel_id": str(channel.id), "channel_name": channel.name, "text": "", "limit": limit}

            items.reverse() # Oldest first for chronological reading
            first_id, last_id = items[0]["id"], items[-1]["id"]
            self.store.record_read_state(str(message.channel.id), target_channel_id=str(channel.id), limit=limit, anchor_message_id=first_id, first_message_id=first_id, last_message_id=last_id)
            return {"kind": "observation", "channel_id": str(channel.id), "channel_name": channel.name, "text": "\n".join(f"{it['author']}: {it['text']}" for it in items), "limit": limit}

        if act == "send_message":
            if not message.guild: return {"kind": "error", "text": "Это работает только на сервере."}
            channel = self._resolve_channel(message.guild, (action.get("channel") or "").strip())
            text = (action.get("text") or "").strip()
            if not channel or not text: return {"kind": "error", "text": "Не хватает данных для отправки."}
            await self.safe_send(channel, text)
            self.store.record_read_state(str(message.channel.id), target_channel_id=str(channel.id))
            return {"kind": "status", "text": f"отправила в {channel.mention}", "channel_id": str(channel.id), "sent_text": text}

        if act == "ping_user":
            if not message.guild: return {"kind": "error", "text": "Это работает только на сервере."}
            member = await self._resolve_member(message.guild, (action.get("user") or "").strip())
            if not member: return {"kind": "error", "text": "Юзер не найден."}
            channel = self._resolve_channel(message.guild, (action.get("channel") or "").strip()) or message.channel
            text = (action.get("text") or "").strip() or "тебя зовут сюда"
            await self.safe_send(channel, f"{member.mention} {text}")
            return {"kind": "status", "text": f"позвала {member.display_name}", "channel_id": str(channel.id), "sent_text": f"{member.mention} {text}"}

        if act == "react":
            reaction = (action.get("reaction") or "").strip()
            if not reaction: return {"kind": "error", "text": "Реакция не указана."}
            target = message
            async for msg in message.channel.history(limit=5):
                if msg.id != message.id:
                    target = msg
                    break
            try:
                await target.add_reaction(reaction)
                return {"kind": "status", "text": f"добавила {reaction}"}
            except Exception as e: return {"kind": "error", "text": f"ошибка реакции: {e}"}

        if act == "post_thought":
            text = (action.get("text") or "").strip()
            if not text: return {"kind": "error", "text": "Мысль пустая."}
            ch = self._resolve_channel(message.guild, self.settings.thought_channel_name) if message.guild else None
            if ch:
                await self.safe_send(ch, text)
                return {"kind": "status", "text": "мысль отправлена"}
            return {"kind": "error", "text": "канал мыслей не найден"}

        return {"kind": "ignore"}
