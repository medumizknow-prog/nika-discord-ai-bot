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
        return meta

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
            role = (row.get("role") or "").strip().lower()
            content = (row.get("content") or "").strip()
            if not content: continue
            if role == "assistant": content = strip_output_labels(content)
            if content: lines.append(content)
        if not lines: return ""
        if len(lines) == 1: return lines[0][:180]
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
        user_text = (user_text or "").strip()
        if not user_text: return user_text
        return f"{message.author.display_name}: {user_text}"

    def _last_assistant_reply(self, recent) -> str:
        for row in reversed(recent or []):
            if (row.get("role") or "").lower() == "assistant":
                return (row.get("content") or "").strip()
        return ""

    def _looks_like_echo(self, candidate: str, user_text: str, recent) -> bool:
        if not candidate: return True
        low = normalize_compare_text(candidate)
        if not low or low in {"мм", "мммммммм", "м", "мда", "а", "э", "эх", "ок", "ok", "ясно", "яснопонятно", "поняла", "понял", "пон", "понятно", "ага", "угу", "и че"}:
            return True
        if len(low) < 2: return True
        if is_too_similar(candidate, user_text, threshold=0.80): return True
        for row in (recent or []):
            if is_too_similar(candidate, row.get("content") or "", threshold=0.85): return True
        last_assistant = self._last_assistant_reply(recent)
        if last_assistant and is_too_similar(candidate, last_assistant, threshold=0.85): return True
        return False

    def _read_followup(self, low: str) -> bool:
        return any(p in low for p in ["а еще", "а ещё", "еще", "ещё", "дальше", "продолжай", "что еще", "что ещё", "и еще", "и ещё", "подробнее", "сводку", "что обсуждали", "обсуждали", "что там писали", "что писали", "что происходило", "что было", "continue", "more", "what else", "before that", "earlier", "до этого", "раньше"])

    def _read_limit_from_text(self, low: str) -> int:
        deep = ["подроб", "полностью", "полный", "весь", "вся", "все сообщения", "всё сообщение", "вся переписка", "всю переписку", "полную сводку", "развернуто", "детально"]
        summ = ["что обсуждали", "сводка", "что там было", "а еще", "что еще", "подробнее", "коротко", "что происходило", "что писали", "о чем говорили"]
        latest = ["последнее", "last", "latest"]
        if any(p in low for p in deep): return 80
        if any(p in low for p in summ): return 50
        if any(p in low for p in latest): return 1
        return 30

    async def refresh_user_card(self, message: discord.Message, user_text: str) -> None:
        if not message.guild or message.author.bot: return
        uid = str(message.author.id)
        cid = str(message.channel.id)
        card = self.store.get_user_card(uid) or {}
        seen = int(card.get("messages_seen") or 0)
        if seen < 3 or seen % 10 == 0 or "я " in (user_text or "").lower():
            recent_user = self.store.get_recent_user_history(uid, channel_id=cid, limit=10)
            if not recent_user: return
            current_card = self.store.build_profile_card(subject_id=uid, subject_name=message.author.display_name)
            payload = f"Текущая карточка:\n{current_card}\n\nПоследние сообщения:\n" + "\n".join(f"- {r['content']}" for r in recent_user) + "\n\nОбнови карточку."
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

    def update_mood(self, channel_id: str, user_text: str):
        meta = self._meta(channel_id)
        mood = meta.get("mood") or "calm"
        energy = float(meta.get("energy") or 0.5)
        sass = float(meta.get("sass") or 0.5)
        emo = self.detect_emotion(user_text)
        if emo == "angry": mood, sass, energy = "annoyed", min(1.0, sass + 0.1), min(1.0, energy + 0.05)
        elif emo == "happy": mood, energy = "friendly", min(1.0, energy + 0.05)
        elif emo == "hype": mood, energy = "playful", min(1.0, energy + 0.1)
        self.store.update_channel_meta(channel_id, mood=mood, energy=energy, sass=sass)
        return mood

    def build_snapshot(self, message: discord.Message, user_text: str) -> str:
        cid = str(message.channel.id)
        meta = self._meta(cid)
        card = self.store.build_profile_card(subject_id=str(message.author.id), subject_name=message.author.display_name)
        lines = ["КОНТЕКСТ ДЛЯ Nika:", f"Настроение: {meta.get('mood') or 'calm'}", f"Sass: {float(meta.get('sass') or 0.5):.2f}"]
        if meta.get("last_read_summary"): lines += ["ПОСЛЕДНЕЕ ПРОЧИТАННОЕ:", meta["last_read_summary"]]
        if card: lines += ["ПАМЯТЬ ОБ АВТОРЕ:", card]
        summary = self.store.get_summary(cid)
        if summary: lines += ["СВОДКА КАНАЛА:", summary]
        return "\n".join(lines)[: self.settings.max_context_chars]

    def build_chat_messages(self, message: discord.Message, user_text: str):
        cid = str(message.channel.id)
        meta = self._meta(cid)
        system = build_system_prompt(meta.get("mood") or "calm", float(meta.get("energy") or 0.5), float(meta.get("sass") or 0.5))
        msgs = [{"role": "system", "content": system}, {"role": "system", "content": CHAT_SYSTEM_PROMPT}, {"role": "system", "content": self.build_snapshot(message, user_text)}]
        recent = self.store.get_recent_history(cid, self.settings.max_recent_turns)
        msgs.extend(self._trim_recent_for_current_user(recent, user_text))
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

    async def decide(self, message: discord.Message, user_text: str) -> Dict[str, Any]:
        cid = str(message.channel.id)
        self.update_mood(cid, user_text)
        asyncio.create_task(self.refresh_user_card(message, user_text))
        low = (user_text or "").lower().strip()
        meta = self._meta(cid)
        if self._read_followup(low) and meta.get("last_action_type") == "read_channel":
            return {"action": "read_channel", "channel": meta.get("last_target_channel_id"), "limit": self._read_limit_from_text(low), "before": meta.get("last_read_anchor_message_id")}
        for attempt in range(2):
            msgs = self.build_chat_messages(message, user_text)
            raw = await self.llm.chat(msgs, temperature=0.3 + attempt * 0.2)
            if not raw: continue
            parsed = None
            if raw.strip().startswith("{"):
                try: parsed = json.loads(raw)
                except Exception: pass
            if not parsed:
                cleaned = clean_response(raw)
                if cleaned and not self.is_duplicate_response(cid, cleaned) and not self._looks_like_echo(cleaned, user_text, self.store.get_recent_history(cid, 5)):
                    return {"action": "reply", "text": cleaned}
                continue
            if parsed.get("action") == "reply":
                txt = (parsed.get("text") or "").strip()
                if not txt or self.is_duplicate_response(cid, txt) or self._looks_like_echo(txt, user_text, self.store.get_recent_history(cid, 5)): continue
            return parsed
        return {"action": "ignore"}

    async def compose_read_response(self, message: discord.Message, user_text: str, action: Dict[str, Any], observation: Dict[str, Any]) -> str:
        text = (observation.get("text") or "").strip()
        if not text: return "Там пока пусто."
        raw = await self.llm.chat([{"role": "system", "content": COMPOSE_READ_PROMPT}, {"role": "user", "content": f"Пользователь спросил: {user_text}\n\nТекст:\n{text}"}], temperature=0.3)
        return clean_response(raw) or "Слишком много букв."

    def _parse_db_timestamp(self, ts: str) -> float:
        if not ts: return 0.0
        import datetime
        try: return datetime.datetime.fromisoformat(ts.replace("Z", "+00:00")).timestamp()
        except Exception:
            try: return datetime.datetime.strptime(ts, "%Y-%m-%d %H:%M:%S").replace(tzinfo=datetime.timezone.utc).timestamp()
            except Exception: return 0.0

    async def summarize_channel(self, channel_id: str, force: bool = False):
        meta = self._meta(channel_id)
        import time
        now = time.time()
        if not force and self._parse_db_timestamp(meta.get("summary_timestamp")) > 0:
            if now - self._parse_db_timestamp(meta.get("summary_timestamp")) < 1200 and (int(meta.get("message_count") or 0) - int(meta.get("last_summary_count") or 0)) < 10: return
        recent = self.store.get_recent_history(channel_id, 30)
        if not recent: return
        raw = await self.llm.chat([{"role": "system", "content": SUMMARY_SYSTEM_PROMPT}, {"role": "user", "content": f"Старая сводка: {meta.get('summary') or 'нет'}\n\nНовое:\n" + "\n".join(f"{m['role']}: {m['content']}" for m in recent)}], temperature=0.2)
        summary = sanitize_summary_text(raw)
        if summary and not self._is_bad_summary(summary):
            import datetime
            self.store.update_channel_meta(channel_id, summary=summary, summary_timestamp=datetime.datetime.now(datetime.timezone.utc).isoformat(), last_summary_count=int(meta.get("message_count") or 0))

    def should_summarize(self, channel_id: str) -> bool:
        meta = self._meta(channel_id)
        return (int(meta.get("message_count") or 0) - int(meta.get("last_summary_count") or 0)) >= 10

    async def run_autonomy(self, message: discord.Message) -> Dict[str, Any]:
        if not self.settings.autonomy_enabled or message.author.bot: return {"action": "ignore"}
        cid = str(message.channel.id)
        meta = self._meta(cid)
        import time
        now = time.time()
        if now - self._parse_db_timestamp(meta.get("last_autonomy_at")) < 120: return {"action": "ignore"}
        import random
        if random.random() > 0.3: return {"action": "ignore"}
        recent = self.store.get_recent_history_rows(cid, 20)
        active = [r for r in recent if now - self._parse_db_timestamp(r.get("created_at")) < 600]
        if len(active) < 5 or len({r.get("speaker_id") for r in active if r.get("role") == "user"}) < 2: return {"action": "ignore"}
        raw = await self.llm.chat_json([{"role": "system", "content": AUTONOMY_SYSTEM_PROMPT}, {"role": "user", "content": "Чат сейчас:\n" + "\n".join(f"{r['speaker_name']}: {r['content']}" for r in reversed(active[-10:]))}], temperature=0.4)
        act = (raw.get("action") or "ignore").lower()
        if act in {"short_interject", "contextual_reply", "reply"}:
            if now - self._parse_db_timestamp(meta.get("last_interjection_at")) < 1200: return {"action": "ignore"}
            txt = (raw.get("text") or raw.get("message") or "").strip()
            if txt and not self._looks_like_echo(txt, "", self.store.get_recent_history(cid, 5)): return {"action": "reply", "text": txt}
        if act == "react" and now - self._parse_db_timestamp(meta.get("last_emoji_at")) >= 300: return {"action": "react", "reaction": raw.get("reaction")}
        return {"action": "ignore"}
