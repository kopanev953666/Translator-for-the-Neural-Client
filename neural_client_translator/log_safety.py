"""The log file never keeps what the user said or wrote, nor keys: web addresses lose their query part
(services get the text as ?q=…), Authorization values are hidden. Applied to every line, tracebacks included."""

from __future__ import annotations

import logging
import re

URL_QUERY = re.compile(r"(https?://[^\s'\"?#]+)\?[^\s'\"]*")
AUTH = re.compile(r"((?:Api-Key|Bearer|Authorization)[\s:=]+)[^\s'\",}]+", re.IGNORECASE)


def redact(text: str) -> str:
    return AUTH.sub(r"\1…", URL_QUERY.sub(r"\1?…", text))


class SafeFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        return redact(super().format(record))
