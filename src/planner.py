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
        return self.store.get_channel_meta(channel_id) or {}

    def _meta_get(self, meta: Dict[str, Any], key: str, default: Any = "") -> Any:
        return meta.get(key, default)

    def _is_bad_summary(self, text: str) -> bool:
        low = (text or "").lower()
        bad_fragments = ["не могу посмотреть", "не может посмотреть", "не могу прочитать", "не может прочитать", "не могу видеть", "не может видеть", "не вижу канал", "не видит канал"]
        return any(frag in low for frag in bad_fragments)

    def _fallback_summary_from_recent(self, recent) -> str:
        lines = []
        for row in recent[-5:]:
            content = (row.get("content") or "").strip()
            if content: lines.append(content)
        if not lines: return ""
        return " / ".join(lines[-3:])[:240]

    def _trim_recent_for_current_user(self, recent, user_text: str):
        if not recent: return recent
        norm = normalize_compare_text(user_text)
        if not norm: return recent
        last = recent[-1]
        if (last.get("role") or "").lower() != "user": return recent
        content = (last.get("content") or "").strip()
        variants = [content]
        if ":" in content: variants.append(content.split(":", 1)[1].strip())
        for variant in variants:
            if normalize_compare_text(variant) == norm: return recent[:-1]
        return recent

    def _prompt_user_text(self, message: discord.Message, user_text: str) -> str:
        return f"{message.author.display_name}: {user_text}"

    def _last_assistant_reply(self, recent) -> str:
        for row in reversed(recent or []):
            if (row.get("role") or "").lower() == "assistant":
                return (row.get("content") or "").strip()
        return ""

    def _looks_like_echo(self, candidate: str, user_text: str, recent) -> bool:
        if not candidate: return True
        low = normalize_compare_text(candidate)
        garbage = {"мм", "мммм", "мммммм", "м", "мда", "а", "э", "эх", "ок", "ok", "ясно", "яснопонятно", "поняла", "понял", "пон", "понятно", "ага", "угу", "и че"}
        if not low or low in garbage: return True
        if len(low) < 2: return True
        if is_too_similar(candidate, user_text, threshold=0.80): return True
        for row in (recent or []):
            if is_too_similar(candidate, row.get("content") or "", threshold=0.85): return True
        last_assistant = self._last_assistant_reply(recent)
        if last_assistant and is_too_similar(candidate, last_assistant, threshold=0.85): return True
        return False

    def _read_followup(self, low: str) -> bool:
        triggers = ["а еще", "еще", "дальше", "продолжай", "что еще", "подробнее", "сводку", "что обсуждали", "что там было", "что происходило", "continue", "more", "what else", "before that", "earlier", "до этого", "раньше"]
        return any(t in low for t in triggers)

    def _read_limit_from_text(self, low: str) -> int:
        if any(p in low for p in ["что обсуждали", "сводка", "что там было", "что происходило", "подробнее"]): return 50 if "коротко" not in low else 30
        if any(p in low for p in ["а еще", "что еще", "дальше", "more"]): return 50
        if any(p in low for p in ["earlier", "before", "до этого", "раньше"]): return 80
        return 30

    def _extract_user_hints(self, user_text: str) -> List[str]:
        low = (user_text or "").lower()
        hints: List[str] = []
        if "работаю" in low or "работает" in low: hints.append("работает")
        if "учусь" in low or "учится" in low: hints.append("учится")
        if "люблю" in low or "нравится" in low: hints.append(f"предпочтения: {user_text[:60]}")
        return hints

    async def refresh_user_card(self, message: discord.Message, user_text: str) -> None:
        if not message.guild or message.author.bot: return
        uid = str(message.author.id)
        self.store.ensure_profile(uid, username=message.author.name, display_name=message.author.display_name)
        card = self.store.bump_user_card(uid, username=message.author.name, display_name=message.author.display_name)

        hints = self._extract_user_hints(user_text)
        for hint in hints:
            self.store.append_user_card_note(uid, hint)
            self.store.append_profile_note(uid, hint)

        seen = int(card.get("messages_seen") or 0)
        if not (seen < 3 or (seen % 10 == 0)): return

        recent_user = self.store.get_recent_user_history(uid, channel_id=str(message.channel.id), limit=5)
        payload = f"User: {message.author.display_name}\nRecent messages:\n" + "\n".join([r.get("content", "") for r in recent_user])
        try:
            raw = await self.llm.chat_json([{"role": "system", "content": USER_CARD_SYSTEM_PROMPT}, {"role": "user", "content": payload}], temperature=0.2)
            if raw: self.store.update_user_card(uid, **raw)
        except Exception: pass

    def detect_emotion(self, text: str) -> str:
        low = (text or "").lower()
        if any(w in low for w in NEGATIVE_WORDS): return "angry"
        if any(w in low for w in POSITIVE_WORDS): return "happy"
        if any(w in low for w in PLAYFUL_WORDS): return "hype"
        return "neutral"

    def update_mood(self, channel_id: str, user_text: str, author_id: str = ""):
        meta = self._meta(channel_id)
        mood, energy, sass = meta.get("mood", "calm"), float(meta.get("energy", 0.5)), float(meta.get("sass", 0.5))
        emo = self.detect_emotion(user_text)
        if emo == "angry": mood, sass = "annoyed", min(1.0, sass + 0.1)
        elif emo == "happy": mood, energy = "friendly", min(1.0, energy + 0.05)
        self.store.update_channel_meta(channel_id, mood=mood, energy=energy, sass=sass)
        return mood

    def update_affinity_from_message(self, author_id: str, user_text: str):
        low, delta = user_text.lower(), 0
        if any(w in low for w in POSITIVE_WORDS): delta += 1
        if any(w in low for w in NEGATIVE_WORDS): delta -= 1
        if delta: self.store.adjust_affinity(author_id, delta)

    def learn_feedback(self, message: discord.Message, user_text: str):
        low = (user_text or "").lower().strip()
        if not low: return
        pos = any(w in low for w in ["молодец", "умница", "круто"])
        neg = any(w in low for w in ["не так", "плохо", "тупо"])
        if pos or neg:
            rating = 1 if pos else -1
            self.store.add_feedback(str(message.author.id), str(message.channel.id), "chat_feedback", rating, "tone", low, user_text)
            self.store.adjust_affinity(str(message.author.id), rating)

    def build_snapshot(self, message: discord.Message, user_text: str) -> str:
        cid = str(message.channel.id)
        meta = self._meta(cid)
        lines = [f"Mood: {meta.get('mood', 'calm')}, Energy: {meta.get('energy', 0.5):.2f}, Sass: {meta.get('sass', 0.5):.2f}", f"Emotion: {self.detect_emotion(user_text)}"]

        summary = self.store.get_summary(cid)
        if summary: lines.append(f"Channel Summary: {summary}")

        last_read = meta.get("last_read_summary")
        if last_read: lines.append(f"Last Read Summary: {last_read}")

        user_card = self.store.build_profile_card(subject_id=str(message.author.id), subject_name=message.author.display_name)
        if user_card: lines.append(f"Author Memory:\n{user_card}")

        mentions = []
        for member in message.mentions:
            if str(member.id) != str(message.author.id):
                card = self.store.build_profile_card(subject_id=str(member.id), subject_name=member.display_name)
                if card: mentions.append(card)
        if mentions: lines.append("Mentions Memory:\n" + "\n---\n".join(mentions))

        episodes = self.store.get_recent_episodes(channel_id=cid, limit=3)
        if episodes: lines.append("Recent Episodes:\n" + "\n".join([f"- {e['summary']}" for e in episodes]))

        return "\n".join(lines)[:2000]

    def build_messages(self, message: discord.Message, user_text: str, system_prompt: str):
        cid = str(message.channel.id)
        meta = self._meta(cid)
        system = build_system_prompt(meta.get("mood", "calm"), float(meta.get("energy", 0.5)), float(meta.get("sass", 0.5)))
        msgs = [{"role": "system", "content": system}, {"role": "system", "content": system_prompt}, {"role": "system", "content": self.build_snapshot(message, user_text)}]
        recent = self.store.get_recent_history(cid, self.settings.max_recent_turns)
        recent = self._trim_recent_for_current_user(recent, user_text)
        msgs.extend(recent)
        msgs.append({"role": "user", "content": self._prompt_user_text(message, user_text)})
        return msgs

    def is_duplicate_response(self, channel_id: str, text: str) -> bool:
        st = self._state(channel_id)
        norm = normalize_compare_text(text)
        if norm and norm in st["recent"]: return True
        if norm:
            st["recent"].append(norm)
            if len(st["recent"]) > 5: st["recent"].pop(0)
        return False

    def _action_from_llm(self, obj: dict) -> dict:
        action = (obj.get("action") or "ignore").strip().lower()
        if action == "reply": return {"action": "reply", "text": (obj.get("text") or "").strip()}
        if action == "remember": return {"action": "remember", "key": (obj.get("key") or "note").strip(), "value": (obj.get("value") or obj.get("text") or "").strip()}
        if action == "read_channel": return {"action": "read_channel", "channel": (obj.get("channel") or "").strip(), "limit": int(obj.get("limit") or 30), "before": (obj.get("before") or "").strip()}
        if action == "send_message": return {"action": "send_message", "channel": (obj.get("channel") or "").strip(), "text": (obj.get("text") or "").strip()}
        if action == "ping_user": return {"action": "ping_user", "channel": (obj.get("channel") or "").strip(), "user": (obj.get("user") or "").strip(), "text": (obj.get("text") or "").strip()}
        if action == "react": return {"action": "react", "channel": (obj.get("channel") or "").strip(), "reaction": (obj.get("reaction") or "").strip()}
        if action == "post_thought": return {"action": "post_thought", "text": (obj.get("text") or "").strip()}
        return {"action": "ignore"}

    async def decide(self, message: discord.Message, user_text: str) -> Dict[str, Any]:
        cid = str(message.channel.id)
        self.update_affinity_from_message(str(message.author.id), user_text)
        self.update_mood(cid, user_text, author_id=str(message.author.id))
        asyncio.create_task(self.refresh_user_card(message, user_text))

        low = (user_text or "").lower().strip()
        meta = self._meta(cid)
        if self._read_followup(low) and (meta.get("last_action_type") == "read_channel"):
            return {"action": "read_channel", "limit": self._read_limit_from_text(low), "before": meta.get("last_read_anchor_message_id", "")}

        for attempt in range(2):
            msgs = self.build_messages(message, user_text, ACTION_SYSTEM_PROMPT)
            raw = await self.llm.chat(msgs, temperature=0.3 + (attempt * 0.2))
            if not raw: continue

            parsed = None
            if raw.strip().startswith("{"):
                try: parsed = json.loads(raw)
                except Exception: pass
            if not parsed:
                m = re.search(r"\{.*\}", raw, flags=re.S)
                if m:
                    try: parsed = json.loads(m.group(0))
                    except Exception: pass

            if not parsed:
                cleaned = clean_response(raw)
                if cleaned and not self.is_duplicate_response(cid, cleaned) and not self._looks_like_echo(cleaned, user_text, msgs):
                    return {"action": "reply", "text": cleaned}
                continue

            action = self._action_from_llm(parsed)
            if action["action"] == "reply":
                txt = action.get("text", "")
                if not txt or self.is_duplicate_response(cid, txt) or self._looks_like_echo(txt, user_text, msgs): continue
            return action

        return {"action": "ignore"}

    async def compose_read_response(self, message: discord.Message, user_text: str, action: Dict[str, Any], observation: Dict[str, Any]) -> str:
        text = (observation.get("text") or "").strip()
        if not text: return "там пусто"
        raw = await self.llm.chat([{"role": "system", "content": COMPOSE_READ_PROMPT}, {"role": "user", "content": f"User asked: {user_text}\nObservation:\n{text}"}], temperature=0.3)
        return clean_response(raw) or "прочитала"

    async def summarize_channel(self, channel_id: str, force: bool = False):
        meta = self._meta(channel_id)
        import time
        now = time.time()
        def parse_ts(ts):
            if not ts: return 0.0
            try:
                from datetime import datetime
                return datetime.fromisoformat(ts.replace("Z", "+00:00")).timestamp()
            except Exception: return 0.0

        if not force and (now - parse_ts(meta.get("summary_timestamp")) < 1200) and (int(meta.get("message_count") or 0) - int(meta.get("last_summary_count") or 0) < 10): return

        recent = self.store.get_recent_history(channel_id, 30)
        recent_text = "\n".join(f"{m['role']}: {m['content']}" for m in recent)
        if not recent_text.strip(): return

        raw = await self.llm.chat([{"role": "system", "content": SUMMARY_SYSTEM_PROMPT}, {"role": "user", "content": f"Last messages:\n{recent_text}\nSummarize briefly."}], temperature=0.2)
        summary = sanitize_summary_text(raw)
        if summary and not self._is_bad_summary(summary):
            from datetime import datetime, timezone
            self.store.update_channel_meta(channel_id, summary=summary, summary_timestamp=datetime.now(timezone.utc).isoformat(), last_summary_count=int(meta.get("message_count") or 0))

    def should_summarize(self, channel_id: str) -> bool:
        meta = self._meta(channel_id)
        return (int(meta.get("message_count") or 0) - int(meta.get("last_summary_count") or 0)) >= 15

    async def run_autonomy(self, message: discord.Message) -> Dict[str, Any]:
        if not self.settings.autonomy_enabled or message.author.bot or isinstance(message.channel, discord.DMChannel): return {"action": "ignore"}
        cid = str(message.channel.id)
        meta = self._meta(cid)
        import time
        now = time.time()
        def parse_ts(ts):
            if not ts: return 0.0
            try:
                from datetime import datetime
                return datetime.fromisoformat(ts.replace("Z", "+00:00")).timestamp()
            except Exception: return 0.0

        if now - parse_ts(meta.get("last_autonomy_at")) < 120: return {"action": "ignore"}
        recent_rows = self.store.get_recent_history_rows(cid, 15)
        active = [r for r in recent_rows if (now - parse_ts(r.get("created_at")) < 600)]
        if len(active) < 5: return {"action": "ignore"}
        uids = {r.get("speaker_id") for r in active if r.get("role") == "user"}
        if len(uids) < 2: return {"action": "ignore"}

        import random
        if random.random() > 0.3: return {"action": "ignore"}

        recent_text = "\n".join(f"{r.get('speaker_name')}: {r.get('content')}" for r in active[-10:])
        try:
            raw = await self.llm.chat_json([{"role": "system", "content": AUTONOMY_SYSTEM_PROMPT}, {"role": "user", "content": f"Recent chat:\n{recent_text}"}])
            action = raw.get("action", "ignore")
            if action == "react" and now - parse_ts(meta.get("last_emoji_at")) < 300: return {"action": "ignore"}
            if action in ["short_interject", "contextual_reply"] and now - parse_ts(meta.get("last_interjection_at")) < 1200: return {"action": "ignore"}
            return raw
        except Exception: return {"action": "ignore"}
