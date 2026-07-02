from __future__ import annotations

import asyncio
import json
import re
import time
import datetime
import random
from typing import Any, Dict, List

import discord

from .prompts import (
    ACTION_SYSTEM_PROMPT,
    AUTONOMY_SYSTEM_PROMPT,
    CHAT_SYSTEM_PROMPT,
    COMPOSE_READ_PROMPT,
    SUMMARY_SYSTEM_PROMPT,
    USER_CARD_SYSTEM_PROMPT,
    build_system_prompt,
)
from .text_utils import (
    attachment_summary,
    clean_response,
    is_short_text,
    is_too_similar,
    is_degenerate,
    normalize_compare_text,
    sanitize_summary_text,
    strip_output_labels,
)

NEGATIVE_WORDS = ["туп", "идиот", "долба", "блять", "еб", "нах", "сука", "пизд", "хуй", "дурак"]
POSITIVE_WORDS = ["спасибо", "класс", "круто", "норм", "люблю", "уважаю", "молодец", "приятно", "умница"]
PLAYFUL_WORDS = ["ахах", "хаха", "лол", "ржу", "угар", "мем"]


class AgentPlanner:
    def __init__(self, settings, store, llm_client, direct_parser):
        self.settings = settings
        self.store = store
        self.llm = llm_client
        self.direct_parser = direct_parser
        self._runtime: Dict[str, Dict[str, object]] = {}

    def _state(self, channel_id: str):
        return self._runtime.setdefault(channel_id, {"recent": [], "anchors": []})

    def _trim_recent_for_current_user(self, recent, user_text: str):
        if not recent: return recent
        norm = normalize_compare_text(user_text)
        if not norm: return recent
        last = recent[-1]
        if (last.get("role") or "").lower() != "user": return recent
        content = (last.get("content") or "").strip()
        if normalize_compare_text(content) == norm:
            return recent[:-1]
        return recent

    def _looks_like_echo(self, candidate: str, user_text: str, recent) -> bool:
        if not candidate: return True
        if is_degenerate(candidate): return True
        if is_too_similar(candidate, user_text, threshold=0.80): return True
        for row in (recent or []):
            if is_too_similar(candidate, row.get("content") or "", threshold=0.85):
                return True
        return False

    def _read_limit_from_text(self, text: str) -> int:
        low = text.lower()
        if any(k in low for k in ["что обсуждали", "сводка", "что там было", "что происходило", "подробнее"]):
            return 50
        if any(k in low for k in ["а еще", "что еще", "дальше", "раньше", "до этого"]):
            return 80
        if "коротко" in low:
            return 20
        return 30

    def _is_continuation(self, text: str) -> bool:
        low = text.lower()
        phrases = ["continue", "more", "what else", "before that", "earlier", "а еще", "дальше", "что еще", "до этого", "раньше"]
        return any(p in low for p in phrases)

    async def refresh_user_card(self, message: discord.Message, user_text: str) -> None:
        if not message.guild or message.author.bot: return
        uid = str(message.author.id)
        card = self.store.get_user_card(uid) or {}
        seen = int(card.get("messages_seen") or 0)

        # Background social learning
        if seen % 5 == 0 or len(user_text) > 50:
            recent_msgs = self.store.get_recent_history(str(message.channel.id), limit=10)
            payload = f"Пользователь: {message.author.display_name}\nТекст: {user_text}\nИстория:\n{recent_msgs}"
            try:
                raw = await self.llm.chat_json([
                    {"role": "system", "content": USER_CARD_SYSTEM_PROMPT},
                    {"role": "user", "content": payload}
                ])
                if raw:
                    self.store.update_user_card(uid, **raw)
            except: pass

    async def summarize_channel(self, channel_id: str, force: bool = False):
        meta = self.store.get_channel_meta(channel_id)
        now = time.time()

        last_ts = 0.0
        if meta.get("summary_timestamp"):
            try: last_ts = datetime.datetime.fromisoformat(meta["summary_timestamp"]).timestamp()
            except: pass

        msg_diff = int(meta.get("message_count") or 0) - int(meta.get("last_summary_count") or 0)

        if not force and (now - last_ts < 1200) and msg_diff < 10:
            return meta.get("summary") or ""

        recent = self.store.get_recent_history(channel_id, 30)
        recent_text = "\n".join([f"{m['role']}: {m['content']}" for m in recent])

        try:
            raw = await self.llm.chat([
                {"role": "system", "content": SUMMARY_SYSTEM_PROMPT},
                {"role": "user", "content": recent_text}
            ])
            summary = sanitize_summary_text(raw)
            if summary:
                self.store.update_channel_meta(
                    channel_id,
                    summary=summary,
                    summary_timestamp=datetime.datetime.now(datetime.timezone.utc).isoformat(),
                    last_summary_count=int(meta.get("message_count") or 0)
                )
                return summary
        except: pass
        return meta.get("summary") or ""

    def should_summarize(self, channel_id: str) -> bool:
        meta = self.store.get_channel_meta(channel_id)
        return (int(meta.get("message_count") or 0) - int(meta.get("last_summary_count") or 0)) >= 15

    async def decide(self, message: discord.Message, user_text: str) -> Dict[str, Any]:
        cid = str(message.channel.id)
        meta = self.store.get_channel_meta(cid)

        # Check for continuation keywords
        if self._is_continuation(user_text) and meta.get("last_action_type") == "read_channel":
            return {
                "action": "read_channel",
                "channel": meta.get("last_target_channel_id"),
                "limit": self._read_limit_from_text(user_text),
                "before": meta.get("last_read_anchor_message_id")
            }

        # Bounded retries for quality
        for attempt in range(2):
            system = build_system_prompt(meta.get("mood", "calm"), float(meta.get("energy") or 0.5), float(meta.get("sass") or 0.5))
            recent = self.store.get_recent_history(cid, 10)
            summary = meta.get("summary") or ""

            msgs = [
                {"role": "system", "content": system},
                {"role": "system", "content": CHAT_SYSTEM_PROMPT},
                {"role": "system", "content": f"Сводка канала: {summary}" if summary else ""},
                {"role": "system", "content": ACTION_SYSTEM_PROMPT}
            ]
            msgs.extend(recent)
            msgs.append({"role": "user", "content": user_text})

            raw = await self.llm.chat(msgs, temperature=0.3 + (attempt * 0.1))
            parsed = self.llm.parse_json(raw) if hasattr(self.llm, "parse_json") else None
            if not parsed:
                # Fallback to manual extraction if parse_json doesn't exist
                try: parsed = json.loads(re.search(r"\{.*\}", raw, re.S).group(0))
                except:
                    if not self._looks_like_echo(raw, user_text, recent):
                        return {"action": "reply", "text": clean_response(raw)}
                    continue

            if parsed.get("action") == "reply":
                txt = parsed.get("text", "")
                if self._looks_like_echo(txt, user_text, recent):
                    continue

            # Dynamic read limit
            if parsed.get("action") == "read_channel":
                parsed["limit"] = self._read_limit_from_text(user_text)

            return parsed

        return {"action": "ignore"}

    async def run_autonomy(self, message: discord.Message) -> Dict[str, Any]:
        if message.author.bot: return {"action": "ignore"}
        cid = str(message.channel.id)
        meta = self.store.get_channel_meta(cid)
        now = time.time()

        def parse_ts(ts):
            if not ts: return 0.0
            try: return datetime.datetime.fromisoformat(ts).timestamp()
            except: return 0.0

        # Cooldowns
        last_global = parse_ts(meta.get("last_autonomy_at"))
        if now - last_global < 120: return {"action": "ignore"} # 2 min global

        # Heuristic: active conversation
        recent_rows = self.store.get_recent_history_rows(cid, 15)
        active_msgs = [r for r in recent_rows if (now - parse_ts(r.get("created_at")) < 600)]
        if len(active_msgs) < 5: return {"action": "ignore"}

        users = {r.get("speaker_id") for r in active_msgs if (r.get("role") or "").lower() == "user"}
        if len(users) < 2: return {"action": "ignore"}

        # 30% chance to even consider
        if random.random() > 0.3: return {"action": "ignore"}

        last_interject = parse_ts(meta.get("last_interjection_at"))
        last_emoji = parse_ts(meta.get("last_emoji_at"))

        recent_text = "\n".join([f"{r.get('speaker_name')}: {r.get('content')}" for r in active_msgs[-10:]])

        try:
            raw = await self.llm.chat_json([
                {"role": "system", "content": AUTONOMY_SYSTEM_PROMPT},
                {"role": "user", "content": f"История:\n{recent_text}\n\nCooldowns: interjection={int(now-last_interject)}s, emoji={int(now-last_emoji)}s"}
            ])
            action = raw.get("action", "ignore")

            if action in {"short_interject", "contextual_reply", "reply"}:
                if now - last_interject < 1200: return {"action": "ignore"} # 20 min
                text = raw.get("text", "")
                if text and not self._looks_like_echo(text, "", active_msgs):
                    return {"action": "reply", "text": text}
            elif action == "react":
                if now - last_emoji < 300: return {"action": "ignore"} # 5 min
                return {"action": "react", "reaction": raw.get("reaction")}
        except: pass

        return {"action": "ignore"}

    async def compose_read_response(self, message: discord.Message, user_text: str, action: Dict[str, Any], observation: Dict[str, Any]) -> str:
        text = observation.get("text")
        if not text: return "там пусто"

        try:
            raw = await self.llm.chat([
                {"role": "system", "content": COMPOSE_READ_PROMPT},
                {"role": "user", "content": f"Запрос: {user_text}\nКанал: {observation.get('channel_name')}\nДанные:\n{text}"}
            ])
            return clean_response(raw) or "что-то там было, но я забыла"
        except:
            return "не могу сейчас переварить столько текста"
