"""Settings stored as JSON in %APPDATA%\\NeuralClientTranslator\\config.json; API key encrypted with DPAPI."""

from __future__ import annotations

from .i18n import _T

import base64
import ctypes
import json
import os
import sys
from ctypes import wintypes
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path

from .paths import app_dir

APP_DIR: Path = app_dir()
MODELS_DIR: Path = APP_DIR / "models"
CONFIG_PATH: Path = APP_DIR / "config.json"

# code -> Russian display name. Add a language with one line.
LANGUAGES: dict[str, str] = {
    "ru": _T("Русский"),
    "en": _T("Английский"),
    "uk": _T("Украинский"),
    "de": _T("Немецкий"),
    "fr": _T("Французский"),
    "es": _T("Испанский"),
    "it": _T("Итальянский"),
    "pt": _T("Португальский"),
    "pl": _T("Польский"),
    "tr": _T("Турецкий"),
    "zh": _T("Китайский"),
    "ja": _T("Японский"),
    "ko": _T("Корейский"),
    "kk": _T("Казахский"),
    "be": _T("Белорусский"),
}

_KEY_FIELD = "yandex_api_key"
_KEY_ENC_FIELD = "yandex_api_key_enc"


@dataclass
class Settings:
    source_lang: str = "ru"
    ui_lang: str = ""                 # language of the program's own texts; "" — the same as source_lang
    target_lang: str = "en"
    stt_engine: str = "google"        # "yandex" | "whisper" | "google"
    whisper_model: str = "small"      # "base" | "small" | "medium"
    translator: str = "auto"          # "auto" | "yandex" | "free" | "offline" | "precise"
    offline_backup: str = "auto"      # when the online service fails: "auto" | "precise" | "offline" | "none"
    # plain in memory; on disk only as "yandex_api_key_enc"; hidden from repr/str
    yandex_api_key: str = field(default="", repr=False)
    yandex_folder_id: str = ""
    insert_target: str = "claude"     # "claude" | "active"
    hotkey_record: str = "ctrl+alt+space"
    hotkey_text: str = "ctrl+alt+t"
    max_record_seconds: int = 120
    autostart: bool = False
    float_button: bool = True         # round always-on-top button that starts/stops recording
    float_x: int = -1                 # its saved screen position; -1 = default (right edge, centred)
    float_y: int = -1
    bar_border: bool = False          # coloured border of the input bar
    bar_border_color: str = "blue"    # see bar_art.BORDER_COLORS
    bar_border_width: str = "medium"  # see bar_art.BORDER_WIDTHS
    bar_border_shimmer: bool = False  # light runs around the coloured border
    # back-translation of Claude replies (no Claude tokens)
    hotkey_reply: str = "ctrl+alt+r"  # translate the text the user copied
    hotkey_last_reply: str = ""       # translate Claude's reply (= the bar's RU button); "" = no key
    hotkey_speak: str = ""            # read the translation aloud / stop
    hotkey_bar: str = ""              # show / hide the input bar
    reply_auto: bool = True           # translate every finished Claude turn automatically
    reply_speak_auto: bool = False    # read the translation aloud right away
    reply_consent: str = ""           # automatic translation sends replies out: "" — not asked yet, "yes", "no"
    tts_engine: str = "neural"        # "neural" (Microsoft neural voices, internet) | "windows" (SAPI, offline)
    tts_voice: str = "female"         # "female" | "male" (neural voice)
    tts_rate: int = 0                 # percent faster than normal (neural voice)
    reply_count: int = 0              # how many last Claude replies the bar button translates (1..3); 0 — auto
    installed_version: str = ""       # version of the installed .exe that last ran (see after_install)
    update_check: bool = True         # look for a newer version on GitHub once at start
    update_skip: str = ""             # a version the user chose to skip («Пропустить эту версию»)
    first_run_at: int = 0             # unix time the donation week is counted from; 0 — not yet
    donate_reminder_done: bool = False  # the one-time donation reminder was answered


def after_install(s: Settings, version: str) -> Settings | None:
    """First run of a newly installed version: the input bar is shown again (the user may have hidden it
    in an older version). Returns the changed settings, or None when nothing changed."""
    if s.installed_version == version:
        return None
    from dataclasses import replace
    changes = {"float_button": True, "installed_version": version}
    # 1.0.27: the RU button translates one reply by default (was two); a saved 2 from before is that old
    # default, so it becomes 1 once — a choice made later is kept
    if _version_tuple(s.installed_version) < (1, 0, 27) and s.reply_count == 2:
        changes["reply_count"] = 1
    # 1.0.32: automatic count is the new default; a saved 1 is the old default and becomes auto once
    if _version_tuple(s.installed_version) < (1, 0, 32) and changes.get("reply_count", s.reply_count) == 1:
        changes["reply_count"] = 0
    return replace(s, **changes)


def _version_tuple(text: str) -> tuple[int, ...]:
    import re
    m = re.match(r"(\d+(?:\.\d+)*)", text or "")
    return tuple(int(x) for x in m.group(1).split(".")) if m else ()


# Allowed values; anything else in config.json falls back to the default (a hand-edited or damaged file).
CHOICES = {
    "stt_engine": ("google", "yandex", "whisper"),
    "whisper_model": ("base", "small", "medium"),
    "translator": ("auto", "yandex", "free", "offline", "precise"),
    "offline_backup": ("auto", "precise", "offline", "none"),
    "insert_target": ("claude", "active"),
    "tts_engine": ("neural", "windows"),
    "tts_voice": ("female", "male"),
    "bar_border_color": ("blue", "green", "yellow", "orange", "pink"),
    "bar_border_width": ("thin", "medium", "thick"),
}
CHOICES["reply_consent"] = ("", "yes", "no")


def auto_allowed(s) -> bool:
    """Replies go to the translator by themselves only when automatic translation is on and the user said yes."""
    return bool(getattr(s, "reply_auto", False)) and getattr(s, "reply_consent", "yes") == "yes"


def bar_border_of(s) -> tuple[str, str] | None:
    """(colour, width) of the input bar's coloured border, None when it is off."""
    return (s.bar_border_color, s.bar_border_width) if s.bar_border else None


RANGES = {"max_record_seconds": (5, 3600), "reply_count": (0, 3), "tts_rate": (-50, 100)}

# Why the last load_settings fell back to safe defaults: "" — the file was read (or there was none yet).
LOAD_PROBLEM = ""


def valid_value(name: str, value) -> bool:
    if name in ("source_lang", "target_lang"):
        return value in LANGUAGES
    if name == "ui_lang":
        return value == "" or value in LANGUAGES
    if name in CHOICES:
        return value in CHOICES[name]
    if name in RANGES:
        lo, hi = RANGES[name]
        return lo <= value <= hi
    return True


def _keep_damaged_copy(path: Path) -> None:
    """Before the program writes defaults over a damaged config.json, keep it next to it."""
    import shutil
    import time
    try:
        shutil.copy2(path, path.with_name(f"{path.name}.damaged-{time.strftime('%Y%m%d-%H%M%S')}"))
    except OSError:
        pass


def load_settings(path: Path | None = None) -> Settings:
    """A missing file is a first start (defaults, automatic reply translation on). A file that cannot be read
    or is damaged is not: a copy of it is kept, automatic actions stay off, and LOAD_PROBLEM says why."""
    global LOAD_PROBLEM
    LOAD_PROBLEM = ""
    path = Path(path) if path is not None else CONFIG_PATH
    data = None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return Settings()
    except OSError:
        LOAD_PROBLEM = "unreadable"
    except ValueError:
        LOAD_PROBLEM = "damaged"
    if LOAD_PROBLEM == "" and not isinstance(data, dict):
        LOAD_PROBLEM = "damaged"
    if LOAD_PROBLEM:
        if LOAD_PROBLEM == "damaged":
            _keep_damaged_copy(path)
        return Settings(reply_auto=False, reply_speak_auto=False)

    defaults = Settings()
    values = {}
    for f in fields(Settings):
        if f.name == _KEY_FIELD:
            continue
        if f.name not in data:
            continue
        value = data[f.name]
        expected = type(getattr(defaults, f.name))
        # bool is a subclass of int: keep types strict in both directions
        if expected is int:
            ok = isinstance(value, int) and not isinstance(value, bool)
        else:
            ok = isinstance(value, expected)
        if ok and valid_value(f.name, value):
            values[f.name] = value
    # on by default only for new installs: settings saved before this option existed keep it off
    values.setdefault("reply_auto", False)
    enc = data.get(_KEY_ENC_FIELD)
    enc = enc if isinstance(enc, str) else ""
    plain = unprotect(enc)
    _remember_key(plain, enc)
    values[_KEY_FIELD] = plain
    return Settings(**values)


# The key as last read or written: (plain, stored form). Saving the same key again reuses the stored form —
# moving the input bar must not rewrite the Keychain or re-encrypt. A stored key that could not be read
# (plain "") is kept as it is, never replaced by an empty one.
_key_store: tuple[str, str] = ("", "")


def _remember_key(plain: str, stored: str) -> None:
    global _key_store
    _key_store = (plain, stored)


def _stored_key(plain: str) -> str:
    known_plain, known_stored = _key_store
    if known_stored and plain == known_plain:
        return known_stored                  # unchanged (or unreadable and not retyped): as it was
    stored = protect(plain)
    _remember_key(plain, stored)
    return stored


def save_settings(s: Settings, path: Path | None = None) -> None:
    path = Path(path) if path is not None else CONFIG_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    data = asdict(s)
    key = data.pop(_KEY_FIELD, "")
    data[_KEY_ENC_FIELD] = _stored_key(key)
    import tempfile
    fd, tmp = tempfile.mkstemp(prefix=path.name + ".", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(json.dumps(data, ensure_ascii=False, indent=2))
        os.replace(tmp, path)          # the old file stays whole until the new one is complete
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


# --- DPAPI (CryptProtectData / CryptUnprotectData) via ctypes ---

class _DataBlob(ctypes.Structure):
    _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]


_CRYPTPROTECT_UI_FORBIDDEN = 0x01


def _blob_from(data: bytes) -> tuple[_DataBlob, ctypes.Array]:
    buf = ctypes.create_string_buffer(data, len(data))
    return _DataBlob(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char))), buf


def _dpapi(data: bytes, encrypt: bool) -> bytes:
    if sys.platform != "win32":
        raise OSError("DPAPI is available only on Windows")
    crypt32 = ctypes.windll.crypt32
    kernel32 = ctypes.windll.kernel32
    blob_in, _buf = _blob_from(data)
    blob_out = _DataBlob()
    func = crypt32.CryptProtectData if encrypt else crypt32.CryptUnprotectData
    ok = func(ctypes.byref(blob_in), None, None, None, None,
              _CRYPTPROTECT_UI_FORBIDDEN, ctypes.byref(blob_out))
    if not ok:
        raise OSError("DPAPI call failed")
    try:
        return ctypes.string_at(blob_out.pbData, blob_out.cbData)
    finally:
        kernel32.LocalFree(blob_out.pbData)


def protect(plain: str) -> str:
    if not plain:
        return ""
    if sys.platform == "darwin":          # the key goes to the Keychain; the file keeps only a mark
        from . import macos
        if not macos.keychain_set("yandex_api_key", plain):
            raise OSError("Keychain: key not saved")
        return macos.KEYCHAIN_MARK + "yandex_api_key"
    return base64.b64encode(_dpapi(plain.encode("utf-8"), encrypt=True)).decode("ascii")


def unprotect(blob: str) -> str:
    if not blob:
        return ""
    if sys.platform == "darwin":
        from . import macos
        if blob.startswith(macos.KEYCHAIN_MARK):
            return macos.keychain_get(blob[len(macos.KEYCHAIN_MARK):])
        return ""
    try:
        raw = base64.b64decode(blob, validate=True)
        return _dpapi(raw, encrypt=False).decode("utf-8")
    except Exception:
        return ""
