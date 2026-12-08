from __future__ import annotations

import logging
import re
import time
from urllib.parse import unquote

from hihi.config import BROWSER_PROFILE_PATH, ENV_PATH

log = logging.getLogger("hihi.browser_login")

IG_URL = "https://www.instagram.com"
SESSIONID_RE = re.compile(r"^\d+:")


def is_valid_sessionid(value: str) -> bool:
    return len(value) > 30 and bool(SESSIONID_RE.match(value))


def _launch(pw):
    kwargs = dict(
        user_data_dir=str(BROWSER_PROFILE_PATH),
        headless=False,
        viewport={"width": 1100, "height": 800},
    )
    for channel in ("chrome", "msedge", None):
        try:
            if channel:
                return pw.chromium.launch_persistent_context(channel=channel, **kwargs)
            return pw.chromium.launch_persistent_context(**kwargs)
        except Exception as exc:  # noqa: BLE001
            log.debug("Browser channel %s unavailable: %s", channel or "chromium", exc)
    raise SystemExit(
        "Tidak ada browser yang bisa dibuka. Install Chrome, atau jalankan: "
        "python -m playwright install chromium"
    )


def _read_sessionid(context) -> str:
    for cookie in context.cookies(IG_URL):
        if cookie["name"] == "sessionid":
            value = unquote(cookie["value"])
            if is_valid_sessionid(value):
                return value
    return ""


def fetch_sessionid(force_login: bool = False, timeout_minutes: int = 5) -> str:
    """Open a browser window, let the user log into Instagram, return the sessionid cookie."""
    try:
        from playwright.sync_api import sync_playwright
    except ImportError as exc:
        raise SystemExit("Playwright belum terpasang. Jalankan: pip install playwright") from exc

    with sync_playwright() as pw:
        context = _launch(pw)
        try:
            if force_login:
                context.clear_cookies()
            page = context.pages[0] if context.pages else context.new_page()
            page.goto(IG_URL + "/", wait_until="domcontentloaded")

            sessionid = _read_sessionid(context)
            if not sessionid:
                page.goto(IG_URL + "/accounts/login/", wait_until="domcontentloaded")
                log.info(
                    "Silakan login Instagram di jendela browser yang terbuka (menunggu maks %d menit)...",
                    timeout_minutes,
                )
                deadline = time.monotonic() + timeout_minutes * 60
                while not sessionid and time.monotonic() < deadline:
                    page.wait_for_timeout(2000)
                    sessionid = _read_sessionid(context)
            if not sessionid:
                raise SystemExit("Waktu habis: login Instagram di browser tidak terdeteksi.")
            log.info("sessionid berhasil diambil dari browser")
            return sessionid
        finally:
            context.close()


def save_sessionid_to_env(sessionid: str) -> None:
    lines = ENV_PATH.read_text(encoding="utf-8").splitlines() if ENV_PATH.exists() else []
    new_line = f"IG_SESSIONID={sessionid}"
    for i, line in enumerate(lines):
        if line.strip().startswith("IG_SESSIONID"):
            lines[i] = new_line
            break
    else:
        lines.append(new_line)
    ENV_PATH.write_text("\n".join(lines) + "\n", encoding="utf-8")
    log.info("IG_SESSIONID di .env sudah diperbarui")
