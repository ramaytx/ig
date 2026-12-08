from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import unquote

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
ENV_PATH = ROOT / ".env"
BROWSER_PROFILE_PATH = ROOT / ".ig_browser"
SESSION_PATH = ROOT / "session.json"
STATE_PATH = ROOT / "state.json"
DM_EXPORT_PATH = ROOT / "dm_export.json"
DM_LOG_PATH = ROOT / "dm_log.jsonl"

@dataclass(frozen=True)
class Config:
    ig_username: str
    ig_sessionid: str
    trigger_username: str
    wake_word: str
    convo_idle_minutes: int
    groq_api_key: str
    groq_model: str
    poll_interval_seconds: int
    system_prompt: str


def load_config() -> Config:
    load_dotenv(ENV_PATH)

    ig_username = os.getenv("IG_USERNAME", "").strip().lstrip("@")
    ig_sessionid = unquote(os.getenv("IG_SESSIONID", "").strip().strip('"'))
    trigger_username = os.getenv("TRIGGER_USERNAME", "").strip().lstrip("@")
    wake_word = os.getenv("WAKE_WORD", "").strip()
    groq_api_key = os.getenv("GROQ_API_KEY", "").strip()
    groq_model = os.getenv("GROQ_MODEL", "openai/gpt-oss-120b").strip()
    poll_raw = os.getenv("POLL_INTERVAL_SECONDS", "12").strip()
    idle_raw = os.getenv("CONVO_IDLE_MINUTES", "45").strip()
    system_prompt = os.getenv("SYSTEM_PROMPT", "").strip() 

    missing = [
        name
        for name, value in [
            ("IG_USERNAME", ig_username),
            ("GROQ_API_KEY", groq_api_key),
        ]
        if not value
    ]
    if missing:
        raise SystemExit(
            f"Missing required env vars: {', '.join(missing)}. "
            f"Copy .env.example to .env and fill them in."
        )

    try:
        poll_interval = max(10, int(poll_raw))
        convo_idle_minutes = max(5, int(idle_raw))
    except ValueError as exc:
        raise SystemExit("POLL_INTERVAL_SECONDS and CONVO_IDLE_MINUTES must be integers") from exc

    return Config(
        ig_username=ig_username,
        ig_sessionid=ig_sessionid,
        trigger_username=trigger_username,
        wake_word=wake_word,
        convo_idle_minutes=convo_idle_minutes,
        groq_api_key=groq_api_key,
        groq_model=groq_model,
        poll_interval_seconds=poll_interval,
        system_prompt=system_prompt,
    )
