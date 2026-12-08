# InPY

Local Python bot: logs into Instagram as **@BOT** over HTTP (`instagrapi`), saves your DM inbox, and auto-replies to incoming DMs with **Groq**.

## Warning

This uses Instagram’s **unofficial private API**. Use at your own risk. Prefer testing carefully and keeping the poll interval slow.

Never commit `.env` — it holds your Instagram session cookie and API keys.

## Star goals

| Stars | Unlock |
|------:|--------|
| **50 ⭐** | Reels React |
| **100 ⭐** | Photo and video support |

Hit the goal → it ships.

## Setup

```powershell
pip install -r requirements.txt
copy .env.example .env
```

Edit `.env`:

- `IG_USERNAME` — bot account (`BOT`)
- `IG_SESSIONID` — optional; leave empty to log in through a browser window (see below)
- `TRIGGER_USERNAME` — optional; only reply to this user (empty = everyone)
- `WAKE_WORD` — optional; only reply to messages containing this word (empty = all)
- `GROQ_API_KEY` — from [console.groq.com](https://console.groq.com/)
- `GROQ_MODEL` — default `openai/gpt-oss-120b`
- `SYSTEM_PROMPT` — optional; reply style/persona

### Automatic `IG_SESSIONID`

If `IG_SESSIONID` is empty, invalid, or expired, the bot opens a Chrome window (Playwright). Log into Instagram there; the bot reads the `sessionid` cookie and saves it to `.env`. The browser profile is kept in `.ig_browser/`, so you usually only log in once.

## Run

```powershell
python main.py
```

## Behavior

1. On start, the DM inbox (threads + recent messages) is saved to `dm_export.json`
2. Every new incoming DM gets a Groq reply, using the thread history as context
3. Incoming messages and replies are appended to `dm_log.jsonl`
4. Handled messages are stored in `state.json` so restarts don’t double-send
5. If `TRIGGER_USERNAME` is set, photo tags/mentions by that user also open a DM

Stop with `Ctrl+C`.


YouTubr :- https://www.youtube.com/watch?v=fFDGgvPuVxc
