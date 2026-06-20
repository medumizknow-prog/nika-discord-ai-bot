from __future__ import annotations

import asyncio
import discord

from .text_utils import clean_response, strip_output_labels

class NikaDiscordClient(discord.Client):
    def __init__(self, settings, store, planner, executor):
        intents = discord.Intents.default()
        intents.message_content = True
        intents.members = True
        intents.guilds = True
        intents.messages = True
        super().__init__(intents=intents)
        self.settings = settings
        self.store = store
        self.planner = planner
        self.executor = executor

    def clean_input(self, message: discord.Message) -> str:
        text = message.content or ""
        if self.user:
            text = text.replace(f"<@{self.user.id}>", "").replace(f"<@!{self.user.id}>", "")
        return text.strip()

    def is_called(self, message: discord.Message) -> bool:
        if self.user and self.user in message.mentions: return True
        text = message.content.lower()
        return any(word in text for word in ["ника", "nika", "ник"])

    async def on_ready(self):
        print(f"Online as {self.user}")

    async def on_message(self, message: discord.Message):
        if message.author.bot: return

        cid = str(message.channel.id)
        gid = str(message.guild.id) if message.guild else ""
        text = self.clean_input(message)

        self.store.add_message(cid, gid, "user", str(message.author.id), message.author.display_name, text)

        if self.is_called(message):
            async with message.channel.typing():
                action = await self.planner.decide(message, text)
                result = await self.executor.execute(message, action)

                kind = result.get("kind")
                if kind == "reply":
                    reply = clean_response(result.get("text"))
                    if reply:
                        await self.executor.safe_reply(message, reply)
                        self.store.add_message(cid, gid, "assistant", str(self.user.id), "Nika", reply)
                elif kind == "observation":
                    reply = await self.planner.compose_read_response(message, text, action, result)
                    await self.executor.safe_reply(message, reply)
                    self.store.add_message(cid, gid, "assistant", str(self.user.id), "Nika", reply)
                    # Persist summary for context
                    self.store.update_channel_meta(cid, last_read_summary=reply)
        else:
            # Autonomous Watcher
            auto = await self.planner.run_autonomy(message)
            if auto.get("action") == "reply":
                reply = clean_response(auto.get("text"))
                if reply:
                    await self.executor.safe_reply(message, reply)
                    self.store.add_message(cid, gid, "assistant", str(self.user.id), "Nika", reply)
                    self.store.record_autonomy_state(cid, interjection_type="reply")
            elif auto.get("action") == "react":
                await self.executor.execute(message, auto)

        if self.planner.should_summarize(cid):
            asyncio.create_task(self.planner.summarize_channel(cid))
