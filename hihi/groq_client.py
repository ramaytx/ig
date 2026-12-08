from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone

from openai import OpenAI

log = logging.getLogger("hihi.groq")

WIB_TZ = timezone(timedelta(hours=7))

DEFAULT_SYSTEM_PROMPT = (
    "Kamu membalas DM Instagram atas nama pemilik akun. "
    "Balas dengan ramah, sopan, dan singkat seperti chat biasa. "
    "Gunakan bahasa yang sama dengan pengirim."
)


class GroqClient:
    """Groq chat via OpenAI-compatible API."""

    def __init__(self, api_key: str, model: str, system_prompt: str) -> None:
        self.model = model
        self.system_prompt = system_prompt or DEFAULT_SYSTEM_PROMPT
        self.client = OpenAI(api_key=api_key, base_url="https://api.groq.com/openai/v1")

    def reply(
        self,
        sender_username: str,
        latest_message: str,
        history: list[dict[str, str]] | None = None,
    ) -> str:
        now_wib = datetime.now(WIB_TZ).strftime("%Y-%m-%d %H:%M WIB")

        history_lines: list[str] = []
        for item in history or []:
            who = f"@{sender_username}" if item.get("role", "user") == "user" else "Kamu"
            text = (item.get("text") or "").strip()
            if text:
                history_lines.append(f"{who}: {text}")

        history_block = "\n".join(history_lines[-16:]) or "(belum ada pesan sebelumnya)"

        user = (
            f"Kamu sedang chat dengan @{sender_username} di DM Instagram.\n"
            f"Waktu sekarang: {now_wib}.\n\n"
            f"Percakapan sebelumnya (lama → baru):\n{history_block}\n\n"
            f"Pesan terbaru dari @{sender_username}: {latest_message or '(tanpa teks)'}\n\n"
            "Aturan balasan:\n"
            "1) Pakai riwayat percakapan sebagai konteks.\n"
            "2) Kalau ada pertanyaan, jawab dengan jelas.\n"
            "3) Maksimal 1–3 kalimat pendek gaya chat DM.\n"
            "4) Tulis hanya isi balasannya saja."
        )
        return self._complete(user)

    # Back-compat alias used by older call sites
    def opener(self, sender_username: str, preview: str) -> str:
        return self.reply(sender_username, preview, history=None)

    def _complete(self, user_content: str) -> str:
        log.debug("Groq request model=%s", self.model)
        response = self.client.chat.completions.create(
            model=self.model,
            messages=[
                {"role": "system", "content": self.system_prompt},
                {"role": "user", "content": user_content},
            ],
            temperature=0.7,
            max_tokens=220,
        )
        text = (response.choices[0].message.content or "").strip()
        if not text:
            raise RuntimeError("Groq returned an empty reply")
        if len(text) > 900:
            text = text[:897] + "..."
        return text
