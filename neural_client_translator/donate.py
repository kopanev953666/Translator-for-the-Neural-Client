"""Donation link and the one-time reminder about it. No UI here: windows live in app.py."""

from __future__ import annotations

from .i18n import _T

import logging
import webbrowser
from dataclasses import replace

from .config import Settings

log = logging.getLogger(__name__)

# one place for the link: tray menu, Settings and the reminder all use it
URL = "https://boosty.to/kopanev_a/donate"

LINK_TEXT = _T("Поддержать автора")
FREE_TEXT = _T("Программа бесплатна для личного некоммерческого использования.")
TITLE = _T("Translator for the Neural Client бесплатен для личного использования")
BODY = (_T("Вы пользуетесь программой уже неделю. Если она помогает, можно поддержать автора на Boosty. "
        "Это добровольно: все функции остаются бесплатными. Для перевода денег Boosty попросит войти."))
HINT = _T("Это окно появляется один раз и закрывается само")
NEVER_TEXT = _T("Больше не показывать")

REMINDER_AFTER = 7 * 24 * 3600      # seconds between the first start and the reminder
CHECK_DELAY_MS = 60_000             # not on top of the start message
CHECK_TICK_MS = 3_600_000           # the program may run for days


def open_page() -> bool:
    try:
        return bool(webbrowser.open(URL))
    except Exception:
        log.exception("donation page not opened")
        return False


def check_reminder(s: Settings, now: float) -> tuple[Settings | None, bool]:
    """(settings to save, or None; show the reminder now?). The week is counted from the first call."""
    if s.donate_reminder_done:
        return None, False
    if s.first_run_at <= 0 or s.first_run_at > now:      # first start, or the clock was moved back
        return replace(s, first_run_at=int(now)), False
    return None, now - s.first_run_at >= REMINDER_AFTER
