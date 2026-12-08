from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import unquote

from instagrapi import Client

from hihi.browser_login import fetch_sessionid, is_valid_sessionid, save_sessionid_to_env
from hihi.config import SESSION_PATH

log = logging.getLogger("hihi.instagram")


class SessionLoginError(Exception):
    pass


MENTION_RE = re.compile(r"@([A-Za-z0-9._]+)")


@dataclass(frozen=True)
class TagEvent:
    """A detected tag/mention of the bot by the trigger user."""

    event_id: str
    kind: str  # usertag | mention | activity
    media_pk: str | None = None
    preview: str = ""


@dataclass(frozen=True)
class IncomingDM:
    thread_id: str
    message_id: str
    user_id: str
    text: str
    username: str = ""


@dataclass(frozen=True)
class ThreadMessage:
    message_id: str
    user_id: str
    text: str
    is_from_me: bool


class InstagramSession:
    def __init__(
        self,
        username: str,
        trigger_username: str,
        sessionid: str,
    ) -> None:
        self.username = username.lstrip("@").lower()
        self.trigger_username = trigger_username.lstrip("@").lower()
        self.sessionid = unquote(sessionid.strip().strip('"'))
        self.client = Client()
        self.client.delay_range = [0.5, 1.2]
        self.my_user_id: str | None = None
        self.trigger_user_id: str | None = None

    def login(self) -> None:
        if not is_valid_sessionid(self.sessionid):
            log.info("IG_SESSIONID kosong/tidak valid, mengambil otomatis dari browser")
            self._refresh_sessionid()

        log.info("Logging in with IG_SESSIONID")
        try:
            self._sessionid_login(self.sessionid)
        except SessionLoginError as err:
            log.warning("Login sessionid gagal (%s); login ulang lewat browser", err)
            self._refresh_sessionid(force_login=True)
            try:
                self._sessionid_login(self.sessionid)
            except SessionLoginError as err2:
                raise SystemExit(f"sessionid login failed: {err2}") from err2

        self.client.dump_settings(SESSION_PATH)
        self.my_user_id = str(self.client.user_id)
        try:
            me = self.client.account_info()
            actual = str(getattr(me, "username", "") or "").lower()
            if actual and actual != self.username:
                log.warning(
                    "Session is logged in as @%s but IG_USERNAME is @%s — using session account",
                    actual,
                    self.username,
                )
                self.username = actual
        except Exception as exc:  # noqa: BLE001
            log.debug("account_info skipped: %s", exc)

        if self.trigger_username:
            try:
                info = self.client.user_info_by_username(self.trigger_username)
            except Exception as exc:  # noqa: BLE001
                raise SystemExit(
                    f"TRIGGER_USERNAME @{self.trigger_username} tidak ditemukan di Instagram: {exc}"
                ) from exc
            self.trigger_user_id = str(info.pk)
        log.info(
            "Siap - bot=@%s (%s), membalas DM dari: %s",
            self.username,
            self.my_user_id,
            f"@{self.trigger_username}" if self.trigger_user_id else "semua orang",
        )

    def _save_device(self) -> None:
        try:
            self.client.dump_settings(SESSION_PATH)
            log.info("Saved device settings to %s", SESSION_PATH.name)
        except OSError as exc:
            log.warning("Could not save session settings: %s", exc)

    def _sessionid_login(self, sessionid: str) -> None:
        try:
            if SESSION_PATH.exists():
                try:
                    self.client.load_settings(SESSION_PATH)
                except Exception as exc:  # noqa: BLE001
                    log.debug("load_settings before sessionid skipped: %s", exc)
            self.client.login_by_sessionid(sessionid)
            # Timeline often 403s right after sessionid login; verify with account_info instead
            try:
                me = self.client.account_info()
                log.info(
                    "Logged in via sessionid as @%s",
                    getattr(me, "username", self.client.username),
                )
            except Exception:
                try:
                    self.client.get_timeline_feed()
                    log.info("Logged in via sessionid as @%s", self.client.username)
                except Exception as err:  # noqa: BLE001
                    if self.client.user_id:
                        log.warning(
                            "Timeline/account check failed (%s); continuing with session user_id=%s",
                            err,
                            self.client.user_id,
                        )
                    else:
                        raise
            self._save_device()
        except SystemExit:
            raise
        except Exception as err:  # noqa: BLE001
            raise SessionLoginError(str(err)) from err

    def _refresh_sessionid(self, force_login: bool = False) -> None:
        self.sessionid = fetch_sessionid(force_login=force_login)
        save_sessionid_to_env(self.sessionid)

    def find_tag_events(self) -> list[TagEvent]:
        if self.trigger_user_id is None:
            return []
        events: list[TagEvent] = []
        events.extend(self._events_from_usertags())
        events.extend(self._events_from_activity())
        return events

    def _events_from_usertags(self) -> list[TagEvent]:
        assert self.my_user_id is not None
        assert self.trigger_user_id is not None
        out: list[TagEvent] = []
        try:
            medias = self.client.usertag_medias(self.my_user_id, amount=12)
        except Exception as exc:  # noqa: BLE001
            log.warning("usertag_medias failed: %s", exc)
            return out

        for media in medias:
            user = getattr(media, "user", None)
            if user is None:
                continue
            author_id = str(getattr(user, "pk", "") or "")
            author_name = str(getattr(user, "username", "") or "").lower()
            if author_id != self.trigger_user_id and author_name != self.trigger_username:
                continue
            pk = str(media.pk)
            caption = (getattr(media, "caption_text", None) or "")[:120]
            out.append(
                TagEvent(
                    event_id=f"usertag:{pk}",
                    kind="usertag",
                    media_pk=pk,
                    preview=caption or f"photo/video tag by @{self.trigger_username}",
                )
            )
        return out

    def _events_from_activity(self) -> list[TagEvent]:
        out: list[TagEvent] = []
        try:
            inbox: dict[str, Any] = self.client.news_inbox_v1()
        except Exception as exc:  # noqa: BLE001
            log.warning("news_inbox_v1 failed: %s", exc)
            return out

        stories = list(inbox.get("new_stories") or []) + list(inbox.get("old_stories") or [])
        for story in stories:
            args = story.get("args") or {}
            if not self._activity_is_from_trigger(args):
                continue
            if not self._activity_looks_like_tag_or_mention(story, args):
                continue
            pk = str(story.get("pk") or args.get("tuuid") or args.get("timestamp") or "")
            if not pk:
                continue
            text = str(args.get("rich_text") or args.get("text") or "mention/tag")[:160]
            out.append(
                TagEvent(
                    event_id=f"activity:{pk}",
                    kind="activity",
                    media_pk=str(args.get("media_id") or args.get("media") or "") or None,
                    preview=text,
                )
            )
        return out

    def _activity_is_from_trigger(self, args: dict[str, Any]) -> bool:
        assert self.trigger_user_id is not None
        profile_id = str(args.get("profile_id") or args.get("user_id") or "")
        if profile_id and profile_id == self.trigger_user_id:
            return True

        links = args.get("links") or []
        for link in links:
            if str(link.get("id") or "") == self.trigger_user_id:
                return True

        blob = " ".join(
            [
                str(args.get("rich_text") or ""),
                str(args.get("text") or ""),
                str(args.get("comment_text") or ""),
            ]
        ).lower()
        return self.trigger_username in blob or f"@{self.trigger_username}" in blob

    def _activity_looks_like_tag_or_mention(
        self, story: dict[str, Any], args: dict[str, Any]
    ) -> bool:
        story_type = story.get("story_type")
        # Common Instagram activity types: usertag ~12, comment mention patterns vary.
        if story_type in {12, 13, 14, 60, 101}:
            pass

        text = " ".join(
            [
                str(args.get("rich_text") or ""),
                str(args.get("text") or ""),
                str(args.get("comment_text") or ""),
            ]
        ).lower()
        mentions = {m.lower() for m in MENTION_RE.findall(text)}
        if self.username in mentions:
            return True
        tag_phrases = ("tagged you", "mentioned you", "in a comment", "in their")
        return any(p in text for p in tag_phrases)

    def start_dm(self, text: str) -> None:
        assert self.trigger_user_id is not None
        self.client.direct_send(text, user_ids=[int(self.trigger_user_id)])
        log.info("Started DM with @%s", self.trigger_username)

    def _direct_threads(self, amount: int) -> list[Any]:
        try:
            return list(self.client.direct_threads(amount=amount))
        except Exception as exc:  # noqa: BLE001
            log.warning("direct_threads failed: %s", exc)
            return []

    def fetch_dms(self, amount: int = 20) -> list[IncomingDM]:
        """Incoming text DMs (newest first) from TRIGGER_USERNAME, or from everyone if it is empty."""
        assert self.my_user_id is not None
        out: list[IncomingDM] = []
        for thread in self._direct_threads(amount):
            usernames = {
                str(getattr(u, "pk", "")): str(getattr(u, "username", "") or "")
                for u in getattr(thread, "users", None) or []
            }
            if self.trigger_user_id and self.trigger_user_id not in usernames:
                continue
            thread_id = str(thread.id)
            for msg in getattr(thread, "messages", None) or []:
                user_id = str(getattr(msg, "user_id", "") or "")
                if not user_id or user_id == self.my_user_id:
                    continue
                if self.trigger_user_id and user_id != self.trigger_user_id:
                    continue
                text = (getattr(msg, "text", None) or "").strip()
                if not text:
                    continue
                msg_id = str(getattr(msg, "id", "") or getattr(msg, "pk", "") or "")
                if not msg_id:
                    continue
                out.append(
                    IncomingDM(
                        thread_id=thread_id,
                        message_id=msg_id,
                        user_id=user_id,
                        text=text,
                        username=usernames.get(user_id) or user_id,
                    )
                )
        return out

    def export_threads(self, path: Path, amount: int = 20) -> int:
        """Save inbox threads with their recent messages (oldest → newest) as JSON."""
        assert self.my_user_id is not None
        data: list[dict[str, Any]] = []
        for thread in self._direct_threads(amount):
            users = [
                {"user_id": str(getattr(u, "pk", "")), "username": getattr(u, "username", "")}
                for u in getattr(thread, "users", None) or []
            ]
            names = {u["user_id"]: u["username"] for u in users}
            names[self.my_user_id] = self.username
            messages = []
            for msg in reversed(list(getattr(thread, "messages", None) or [])):
                user_id = str(getattr(msg, "user_id", "") or "")
                ts = getattr(msg, "timestamp", None)
                messages.append(
                    {
                        "message_id": str(getattr(msg, "id", "") or ""),
                        "from": names.get(user_id, user_id),
                        "is_from_me": user_id == self.my_user_id,
                        "type": getattr(msg, "item_type", None),
                        "text": getattr(msg, "text", None) or "",
                        "timestamp": ts.isoformat() if ts else None,
                    }
                )
            data.append(
                {
                    "thread_id": str(thread.id),
                    "title": getattr(thread, "thread_title", "") or "",
                    "users": users,
                    "messages": messages,
                }
            )
        path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        return len(data)

    def fetch_thread_history(self, thread_id: str, amount: int = 30) -> list[ThreadMessage]:
        """Return thread messages oldest → newest (text only)."""
        assert self.my_user_id is not None
        out: list[ThreadMessage] = []
        try:
            thread = self.client.direct_thread(int(thread_id), amount=amount)
        except Exception as exc:  # noqa: BLE001
            log.warning("direct_thread(%s) failed: %s", thread_id, exc)
            return out

        messages = list(getattr(thread, "messages", None) or [])
        # Instagram usually returns newest first
        messages.reverse()
        for msg in messages:
            text = (getattr(msg, "text", None) or "").strip()
            if not text:
                continue
            user_id = str(getattr(msg, "user_id", "") or "")
            msg_id = str(getattr(msg, "id", "") or getattr(msg, "pk", "") or "")
            if not msg_id:
                continue
            out.append(
                ThreadMessage(
                    message_id=msg_id,
                    user_id=user_id,
                    text=text,
                    is_from_me=user_id == self.my_user_id,
                )
            )
        return out

    def reply_dm(self, thread_id: str, text: str) -> None:
        self.client.direct_send(text, thread_ids=[int(thread_id)])
        log.debug("Replied in thread %s", thread_id)
