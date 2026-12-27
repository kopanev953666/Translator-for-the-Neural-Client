"""Diagnostics --check-replies WINDOW OUT SECONDS: reads replies in the given window instead of Claude's, with the
same reader, watcher and clipboard work as usual, and writes every translation it would show to OUT (one JSON a line).
Nothing is translated for real: letters become capital. A line «ru» in OUT.cmd presses the RU button."""

from __future__ import annotations

import json
import logging
import os
import time
from dataclasses import replace
from types import SimpleNamespace

from . import reply_reader
from .config import Settings
from .reply_service import ReplyService

log = logging.getLogger(__name__)


class _Capitals:
    name = last_used = "check"

    def translate(self, text: str, source: str, target: str) -> str:
        return text.upper()


def run(hwnd: int, out: str, seconds: float) -> int:
    def write(kind: str, text: str, footer: str = "") -> None:
        with open(out, "a", encoding="utf-8") as f:
            f.write(json.dumps({"kind": kind, "text": text, "footer": footer}, ensure_ascii=False) + "\n")

    window = SimpleNamespace(show_translation=lambda text, footer="", engines=None: write("translation", text, footer),
                             show_message=lambda text, kind="muted": write("message", text) if kind == "error" else None)
    logging.basicConfig(filename=out + ".log", level=logging.INFO, encoding="utf-8", force=True,
                        format="%(asctime)s %(message)s")
    reply_reader._claude_hwnd = lambda: hwnd
    settings = replace(Settings(), reply_auto=True, reply_consent="yes", reply_speak_auto=False, source_lang="ru", target_lang="en")
    service = ReplyService(get_settings=lambda: settings, post=lambda fn: fn(), window_getter=lambda: window,
                           make_translator=lambda s: _Capitals(), get_clipboard=lambda: "")
    service.sync_auto()
    write("ready", "")
    done, end = 0, time.monotonic() + seconds
    while time.monotonic() < end:
        time.sleep(0.1)
        if os.path.exists(out + ".stop"):
            break
        if os.path.exists(out + ".cmd"):
            with open(out + ".cmd", encoding="utf-8") as f:
                lines = f.read().split()
            for _ in lines[done:]:
                service.translate_last_reply()
            done = len(lines)
    service.stop()
    return 0
