"""Where the program keeps its files. No texts and no other imports of the program: the language is read from
here before anything else loads (i18n), and the settings use the same folder (config)."""

from __future__ import annotations

import os
import sys
from pathlib import Path


def app_dir() -> Path:
    """Settings, models, logs. macOS: ~/Library/Application Support/…; Windows: %APPDATA%\\…"""
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "NeuralClientTranslator"
    return Path(os.environ.get("APPDATA") or Path.home() / "AppData" / "Roaming") / "NeuralClientTranslator"
