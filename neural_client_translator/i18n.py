"""Interface language. Program texts are written in Russian in the code and wrapped in _T("…"); the Russian
text is the key of every catalog (i18n_<code>.py). The language is chosen once at start (set_language), before
the other modules are imported: their module-level texts are translated on import. Changing it restarts the
program."""

from __future__ import annotations

import json

DEFAULT = "ru"
# each language by its own name: the settings list shows these, so a wrong choice can be undone
NATIVE_NAMES: dict[str, str] = {
    "ru": "Русский", "en": "English", "uk": "Українська", "de": "Deutsch", "fr": "Français",
    "es": "Español", "it": "Italiano", "pt": "Português", "pl": "Polski", "tr": "Türkçe",
    "zh": "中文", "ja": "日本語", "ko": "한국어", "kk": "Қазақша", "be": "Беларуская",
}

_lang = DEFAULT
_catalog: dict[str, str] = {}


def catalogs() -> dict[str, dict[str, str]]:
    """All translations: language code -> {Russian text: text}. Imported statically, so the exe has them."""
    from . import (i18n_be, i18n_de, i18n_en, i18n_es, i18n_fr, i18n_it, i18n_ja, i18n_kk, i18n_ko, i18n_pl,
                   i18n_pt, i18n_tr, i18n_uk, i18n_zh)
    mods = (i18n_be, i18n_de, i18n_en, i18n_es, i18n_fr, i18n_it, i18n_ja, i18n_kk, i18n_ko, i18n_pl, i18n_pt,
            i18n_tr, i18n_uk, i18n_zh)
    return {m.__name__.rsplit("_", 1)[1]: m.T for m in mods}


def set_language(code: str) -> str:
    """Use `code` for every text from now on; an unknown code means Russian. Returns the code in use."""
    global _lang, _catalog
    code = code if code in NATIVE_NAMES else DEFAULT
    _catalog = {} if code == DEFAULT else catalogs().get(code, {})
    _lang = code
    return code


def language() -> str:
    return _lang


def ui_language(ui_lang: str, source_lang: str) -> str:
    """The interface language from the settings: ui_lang, or "" — the user's own language (source_lang)."""
    code = ui_lang or source_lang
    return code if code in NATIVE_NAMES else DEFAULT


def _app_dir():
    import os
    from pathlib import Path
    # config.APP_DIR, not imported: config has texts of its own, and they must load after set_language
    return Path(os.environ.get("APPDATA") or Path.home() / "AppData" / "Roaming") / "NeuralClientTranslator"


def pending_language(path=None) -> str:
    """The language chosen in the installer (it writes ui_lang.txt), or "" — none or not a known code."""
    from pathlib import Path
    try:
        code = Path(path or _app_dir() / "ui_lang.txt").read_text(encoding="utf-8-sig").strip()
    except OSError:
        return ""
    return code if code in NATIVE_NAMES else ""


def take_pending_language(settings, save, path=None):
    """Put the installer's choice into the settings (saved with `save`) and delete its file. Returns the
    settings, changed or not."""
    from dataclasses import replace
    from pathlib import Path
    path = Path(path or _app_dir() / "ui_lang.txt")
    code = pending_language(path)
    if code:
        settings = replace(settings, ui_lang=code)
        save(settings)
    try:
        path.unlink(missing_ok=True)
    except OSError:
        pass
    return settings


def language_from_config(path=None) -> str:
    """The interface language: the installer's fresh choice, else the one saved in config.json — read without
    loading the rest of the program."""
    from pathlib import Path
    if path is None and pending_language():
        return pending_language()
    path = path or _app_dir() / "config.json"
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return DEFAULT
    if not isinstance(data, dict):
        return DEFAULT
    return ui_language(str(data.get("ui_lang") or ""), str(data.get("source_lang") or DEFAULT))


def _T(text: str, **values) -> str:
    """`text` (Russian) in the interface language; {name} parts are filled from `values`."""
    out = _catalog.get(text, text)
    return out.format(**values) if values else out
