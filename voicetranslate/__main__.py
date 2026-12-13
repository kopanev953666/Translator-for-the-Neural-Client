"""Entry point: `python -m voicetranslate` (pythonw — без консоли)."""

import sys

from . import i18n

i18n.set_language(i18n.language_from_config())   # before the modules with texts load

from .app import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main())
