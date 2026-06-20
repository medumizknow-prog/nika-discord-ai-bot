from __future__ import annotations

import asyncio
import json
import re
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

    def _meta(self, channel_id: str) -> Dict[str, Any]:
        meta = self.store.get_channel_meta(channel_id) or {}
        if isinstance(meta, dict):
            return meta
        return {}

    def _is_bad_summary(self, text: str) -> bool:
        low = (text or "").lower()
        bad_fragments = [
            "не могу посмотреть", "не может посмотреть", "не могу прочитать", "не может прочитать",
            "не могу видеть", "не может видеть", "не вижу канал", "не видит канал",
            "cannot read", "cannot view", "can't read", "can't view",
            "не знаю что там было", "не могу читать конкретные сообщения",
        ]
        return any(frag in low for frag in bad_fragments)

    def _fallback_summary_from_recent(self, recent) -> str:
        lines = []
        for row in recent[-5:]:
            content = (row.get("content") or "").strip()
            if content:
                lines.append(content)
        if not lines:
            return ""
        return " / ".join(lines[-3:])[:240]

    def _trim_recent_for_current_user(self, recent, user_text: str):
        if not recent:
            return recent
        norm = normalize_compare_text(user_text)
        if not norm:
            return recent
        last = recent[-1]
        if (last.get("role") or "").lower() != "user":
            return recent
        content = (last.get("content") or "").strip()
        if normalize_compare_text(content) == norm:
            return recent[:-1]
        return recent

    def _prompt_user_text(self, message: discord.Message, user_text: str) -> str:
        return f"{message.author.display_name}: {user_text}"

    def _looks_like_echo(self, candidate: str, user_text: str, recent) -> bool:
        if not candidate:
            return True
        low = normalize_compare_text(candidate)
        filler = {
            "мм", "мммммммммм", "ммммммммм", "м", "мда", "а", "э", "эх", "ок", "ok",
            "ясно", "яснопонятно", "поняла", "понял", "пон", "понятно", "ага", "угу", "и че",
            "мм?", "м?", "а?", "э?", "эх?"
        }
        if not low or low in filler:
            return True
        if is_too_similar(candidate, user_text, threshold=0.80):
            return True
        for row in (recent or []):
            if is_too_similar(candidate, row.get("content") or "", threshold=0.85):
                return True
        return False

    def _read_followup(self, low: str) -> bool:
        return any(
            p in low
            for p in [
                "а еще", "а ещё", "еще", "ещё", "дальше", "продолжай", "что еще", "что ещё",
                "подробнее", "сводку", "что обсуждали", "что там было", "что происходило",
                "коротко", "сводка", "что там было", "а еще", "что еще", "подробнее", "коротко",
                "continue", "more", "what else", "before that", "earlier", "до этого", "раньше",
            ]
        )

    def _read_limit_from_text(self, low: str) -> int:
        deep = ["подроб", "полностью", "весь", "вся", "все сообщения", "сводка", "что обсуждали", "что происходило", "а еще", "что еще", "подробнее"]
        summary = ["дай сводку", "что там было", "о чем говорили", "расскажи", "коротко", "сводка"]
        if any(p in low for p in deep):
            return 80
        if any(p in low for p in summary):
            return 50
        return 30

    async def refresh_user_card(self, message: discord.Message, user_text: str) -> None:
        if not message.guild or message.author.bot:
            return
        uid = str(message.author.id)
        card = self.store.bump_user_card(uid, username=message.author.name, display_name=message.author.display_name)
        seen = int(card.get("messages_seen") or 0)
        if seen % 10 != 1:
            return
        recent = self.store.get_recent_user_history(uid, limit=10)
        user_lines = [r.get("content") for r in recent if r.get("content")]
        payload = f"User messages:\n" + "\n".join(f"- {x}" for x in user_lines)
        try:
            raw = await self.llm.chat_json([{"role": "system", "content": USER_CARD_SYSTEM_PROMPT}, {"role": "user", "content": payload}])
            if raw:
                self.store.update_user_card(uid, **raw)
        except Exception:
            pass

    def detect_emotion(self, text: str) -> str:
        low = (text or "").lower()
        if any(w in low for w in NEGATIVE_WORDS): return "angry"
        if any(w in low for w in POSITIVE_WORDS): return "happy"
        return "neutral"

    def update_mood(self, channel_id: str, user_text: str):
        meta = self._meta(channel_id)
        mood = meta.get("mood") or "calm"
        energy = float(meta.get("energy") or 0.5)
        sass = float(meta.get("sass") or 0.5)
        emo = self.detect_emotion(user_text)
        if emo == "angry":
            mood, sass, energy = "annoyed", min(1.0, sass + 0.1), min(1.0, energy + 0.05)
        elif emo == "happy":
            mood, energy = "friendly", min(1.0, energy + 0.05)
        self.store.update_channel_meta(channel_id, mood=mood, energy=energy, sass=sass)

    def build_snapshot(self, message: discord.Message, user_text: str) -> str:
        cid = str(message.channel.id)
        meta = self._meta(cid)
        author_id = str(message.author.id)
        user_card = self.store.build_profile_card(subject_id=author_id, subject_name=message.author.display_name)
        lines = [
            f"Mood: {meta.get('mood', 'calm')}, Energy: {meta.get('energy', 0.5)}, Sass: {meta.get('sass', 0.5)}",
            f"Author: {user_card}",
            f"Last Read Summary: {meta.get('last_read_summary', 'none')}",
            f"Channel Summary: {self.store.get_summary(cid)}",
        ]
        return "\n".join(lines)

    async def decide(self, message: discord.Message, user_text: str) -> Dict[str, Any]:
        cid = str(message.channel.id)
        self.update_mood(cid, user_text)
        asyncio.create_task(self.refresh_user_card(message, user_text))

        direct = self.direct_parser.parse(message, user_text)
        if direct: return direct

        low = user_text.lower().strip()
        meta = self._meta(cid)
        if self._read_followup(low) and meta.get("last_action_type") == "read_channel":
            if any(k in low for k in ["сводк", "обсуждали"]) and meta.get("last_read_summary"):
                if not any(k in low for k in ["еще", "more", "раньше"]):
                    return {"action": "reply", "text": meta["last_read_summary"]}
            return {
                "action": "read_channel",
                "channel": meta.get("last_target_channel_id"),
                "limit": self._read_limit_from_text(low),
                "before": meta.get("last_read_anchor_message_id"),
            }

        for attempt in range(2):
            msgs = [
                {"role": "system", "content": build_system_prompt(meta.get("mood", "calm"), float(meta.get("energy", 0.5)), float(meta.get("sass", 0.5)))},
                {"role": "system", "content": ACTION_SYSTEM_PROMPT},
                {"role": "system", "content": self.build_snapshot(message, user_text)},
            ]
            msgs.extend(self.store.get_recent_history(cid, 5))
            msgs.append({"role": "user", "content": self._prompt_user_text(message, user_text)})

            raw = await self.llm.chat(msgs, temperature=0.3 + attempt * 0.1)
            if not raw: continue

            parsed = None
            if raw.strip().startswith("{"):
                try: parsed = json.loads(raw)
                except Exception: pass

            if not parsed:
                cleaned = clean_response(raw)
                if cleaned and not self._looks_like_echo(cleaned, user_text, []):
                    return {"action": "reply", "text": cleaned}
                continue

            action = parsed.get("action", "ignore").lower()
            if action == "read_channel":
                parsed["limit"] = self._read_limit_from_text(low)

            if action == "reply":
                txt = parsed.get("text")
                if not txt or self._looks_like_echo(txt, user_text, []): continue

            return parsed

        return {"action": "ignore"}

    async def compose_read_response(self, message: discord.Message, user_text: str, action: Dict[str, Any], observation: Dict[str, Any]) -> str:
        text = observation.get("text", "")
        if not text: return "там пусто"
        raw = await self.llm.chat([
            {"role": "system", "content": COMPOSE_READ_PROMPT},
            {"role": "user", "content": f"User: {user_text}\nData: {text}"}
        ])
        return clean_response(raw) or "прочитала"

    async def summarize_channel(self, channel_id: str, force: bool = False):
        meta = self._meta(channel_id)
        now = __import__("time").time()
        last_ts = self._parse_db_timestamp(meta.get("summary_timestamp"))
        if not force and now - last_ts < 1200 and (int(meta.get("message_count", 0)) - int(meta.get("last_summary_count", 0))) < 10:
            return
        recent = self.store.get_recent_history(channel_id, 30)
        recent_text = "\n".join(f"{m['role']}: {m['content']}" for m in recent)
        raw = await self.llm.chat([
            {"role": "system", "content": SUMMARY_SYSTEM_PROMPT},
            {"role": "user", "content": recent_text}
        ])
        summary = sanitize_summary_text(raw)
        if summary:
            self.store.update_channel_meta(channel_id, summary=summary, summary_timestamp=__import__("datetime").datetime.now().isoformat(), last_summary_count=meta.get("message_count", 0))

    def should_summarize(self, channel_id: str) -> bool:
        meta = self._meta(channel_id)
        return (int(meta.get("message_count", 0)) - int(meta.get("last_summary_count", 0))) >= 15

    def _parse_db_timestamp(self, ts_str: str) -> float:
        if not ts_str: return 0.0
        try: return __import__("datetime").datetime.fromisoformat(ts_str.replace("Z", "+00:00")).timestamp()
        except Exception: return 0.0

    async def run_autonomy(self, message: discord.Message) -> Dict[str, Any]:
        if message.author.bot: return {"action": "ignore"}
        cid = str(message.channel.id)
        meta = self._meta(cid)
        now = __import__("time").time()

        if now - self._parse_db_timestamp(meta.get("last_autonomy_at")) < 120: return {"action": "ignore"}
        if __import__("random").random() > 0.3: return {"action": "ignore"}

        recent = self.store.get_recent_history_rows(cid, 10)
        active = [r for r in recent if now - self._parse_db_timestamp(r.get("created_at")) < 600]
        if len(active) < 5 or len({r.get("speaker_id") for r in active if r.get("role") == "user"}) < 2:
            return {"action": "ignore"}

        raw = await self.llm.chat_json([
            {"role": "system", "content": AUTONOMY_SYSTEM_PROMPT},
            {"role": "user", "content": "\n".join(f"{r['speaker_name']}: {r['content']}" for r in active)}
        ])
        if not raw: return {"action": "ignore"}

        action = raw.get("action", "ignore").lower()
        if action in ["reply", "short_interject", "contextual_reply"]:
            if now - self._parse_db_timestamp(meta.get("last_interjection_at")) < 1200: return {"action": "ignore"}
            return {"action": "reply", "text": raw.get("text")}
        if action == "react":
            if now - self._parse_db_timestamp(meta.get("last_emoji_at")) < 300: return {"action": "ignore"}
            return {"action": "react", "reaction": raw.get("reaction")}

        self.store.record_autonomy_state(cid, count=0)
        return {"action": "ignore"}
