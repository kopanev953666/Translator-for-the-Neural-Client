"""Updates from GitHub Releases: is there a newer version, download its installer, check it, start it.
No windows here (app.py shows them). Network calls go through `get` (requests.get by default; tests pass a fake).

The public repository holds only the description and the installers (one .exe per release, tag v<version>).
Nothing is installed without the user: the normal installer opens, with its usual pages and the admin prompt.
"""

from __future__ import annotations

from .i18n import _T

import hashlib
import logging
import os
import re
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from .errors import VTError

log = logging.getLogger(__name__)

REPO = "kopanev953666/Translator-for-the-Neural-Client"
API_LATEST = f"https://api.github.com/repos/{REPO}/releases/latest"
DOWNLOAD_PREFIX = f"https://github.com/{REPO}/releases/download/"
DOWNLOAD_PREFIXES = (DOWNLOAD_PREFIX,)
HEADERS = {"Accept": "application/vnd.github+json", "User-Agent": "NeuralClientTranslator-updater"}
TIMEOUT = 20                  # seconds for the version check (GitHub sometimes answers slowly); runs in the background
CHECK_DELAY_MS = 10_000       # after start, so the check never slows the program down
CHECK_EVERY = 24 * 3600 // 5  # seconds: while the program runs, look again five times a day (every 4 h 48 min)
CHECK_TICK_MS = 30 * 60_000   # how often the program asks "is a check due?" (wall clock: sleep is counted)


def check_due(last: float | None, now: float, every: float = CHECK_EVERY) -> bool:
    """A periodic check is due: never checked yet, `every` seconds have passed, or the clock went back."""
    return last is None or now - last >= every or now < last


def next_tick_ms(last: float | None, now: float, every: float = CHECK_EVERY, tick_ms: int = CHECK_TICK_MS) -> int:
    """When to look again: at the moment the next check is due, but at least every tick_ms (sleep and clock
    changes are noticed then) and never sooner than a minute (no busy loop while checks are off or waiting)."""
    if last is None or now < last:
        return tick_ms
    due_in = int((last + every - now) * 1000)
    return max(60_000, min(tick_ms, due_in))
MAX_SIZE = 300 * 1024 * 1024  # an installer larger than this is not ours

MSG_NO_NETWORK = _T("Не удалось связаться с GitHub — проверьте интернет и повторите позже")
MSG_BAD_FILE = _T("Скачанный файл не совпадает с файлом на GitHub — обновление отменено, попробуйте позже")
MSG_DOWNLOAD = _T("Не удалось скачать обновление — проверьте интернет и повторите позже")


@dataclass(frozen=True)
class Update:
    version: str          # "1.0.25"
    url: str              # the installer's download address (in our repository only)
    name: str             # NeuralClientTranslator-Setup-1.0.25.exe
    size: int
    sha256: str = ""      # from GitHub's asset digest, when it gives one
    page: str = ""        # the release page


def parse_version(text: str) -> tuple[int, ...] | None:
    """"v1.0.25" / "1.0.25" -> (1, 0, 25); anything else (e.g. "1.0.19-beta") -> None."""
    m = re.fullmatch(r"v?(\d+(?:\.\d+)*)", (text or "").strip())
    return tuple(int(x) for x in m.group(1).split(".")) if m else None


def is_newer(candidate: str, current: str) -> bool:
    a, b = parse_version(candidate), parse_version(current)
    if a is None or b is None:
        return False
    n = max(len(a), len(b))
    return a + (0,) * (n - len(a)) > b + (0,) * (n - len(b))


def is_installer_name(name: str, platform: str = sys.platform, version: str = "") -> bool:
    """Windows: NeuralClientTranslator-Setup-<version>.exe; macOS: NeuralClientTranslator-<version>-mac.dmg.
    With `version`, the file must be that release's own."""
    n = name.lower()
    if version:
        want = (f"neuralclienttranslator-{version}-mac.dmg" if platform == "darwin"
                else f"neuralclienttranslator-setup-{version}.exe")
        return n == want
    if platform == "darwin":
        return n.startswith("neuralclienttranslator-") and n.endswith("-mac.dmg")
    return n.startswith("neuralclienttranslator-setup") and n.endswith(".exe")


SHA256 = re.compile(r"sha256:([0-9a-f]{64})")


def update_from_release(data: dict, current: str, platform: str = sys.platform) -> Update | None:
    """The newer version in a GitHub "latest release" answer, or None (same or older, a draft or prerelease,
    no installer for this system in it)."""
    if not isinstance(data, dict) or data.get("draft") or data.get("prerelease"):
        return None
    version = (data.get("tag_name") or "").lstrip("v")
    if not is_newer(version, current):
        return None
    for asset in data.get("assets") or []:
        if not isinstance(asset, dict):
            continue
        name = asset.get("name") or ""
        url = asset.get("browser_download_url") or ""
        size = asset.get("size") or 0
        if not (isinstance(name, str) and isinstance(url, str) and isinstance(size, int)):
            continue
        if is_installer_name(name, platform, version) and url.startswith(DOWNLOAD_PREFIXES) and 0 < size <= MAX_SIZE:
            m = SHA256.fullmatch(str(asset.get("digest") or "").strip().lower())
            if not m:                       # no checksum from GitHub: the file cannot be checked, not offered
                log.warning("update %s: the installer has no SHA-256 on GitHub", version)
                return None
            return Update(version, url, name, int(size), m.group(1), data.get("html_url") or "")
    return None


def _get(url: str, **kw):
    import requests
    return requests.get(url, **kw)


def check(current: str, get: Callable = _get, platform: str = sys.platform) -> Update | None:
    """The newer release, or None when this is the newest. Raises VTError when GitHub cannot be reached."""
    try:
        r = get(API_LATEST, headers=HEADERS, timeout=TIMEOUT)
    except Exception as e:
        log.info("update check failed: %s", type(e).__name__)
        raise VTError(MSG_NO_NETWORK) from None
    if getattr(r, "status_code", 0) == 404:
        return None                       # no release yet
    if getattr(r, "status_code", 0) != 200:
        log.info("update check: HTTP %s", getattr(r, "status_code", "?"))
        raise VTError(MSG_NO_NETWORK)
    try:
        data = r.json()
    except ValueError:
        raise VTError(MSG_NO_NETWORK) from None
    return update_from_release(data, current, platform)


def download(update: Update, progress: Callable[[int], None] | None = None, get: Callable = _get,
             folder: Path | None = None) -> Path:
    """Download the installer to a temporary folder and check its size (and SHA-256 when GitHub gave it).
    progress(percent) is called as it goes. Returns the file path; raises VTError."""
    folder = Path(folder or Path(tempfile.gettempdir()) / "NeuralClientTranslator-update")
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / update.name
    part = path.with_suffix(".part")
    sha = hashlib.sha256()
    done = 0
    try:
        with get(update.url, headers={"User-Agent": HEADERS["User-Agent"]}, stream=True, timeout=30) as r:
            if getattr(r, "status_code", 0) != 200:
                raise VTError(MSG_DOWNLOAD)
            last = -1
            with open(part, "wb") as f:
                for chunk in r.iter_content(256 * 1024):
                    if not chunk:
                        continue
                    done += len(chunk)
                    if done > update.size:
                        raise VTError(MSG_BAD_FILE)
                    f.write(chunk)
                    sha.update(chunk)
                    pct = done * 100 // update.size
                    if progress and pct != last:
                        last = pct
                        progress(pct)
    except VTError:
        _remove(part)
        raise
    except Exception as e:
        log.info("update download failed: %s", type(e).__name__)
        _remove(part)
        raise VTError(MSG_DOWNLOAD) from None
    if done != update.size or not update.sha256 or sha.hexdigest() != update.sha256:
        log.warning("update file check failed: %d of %d bytes", done, update.size)
        _remove(part)
        raise VTError(MSG_BAD_FILE)
    _remove(path)
    part.rename(path)
    return path


def _remove(p: Path) -> None:
    try:
        p.unlink()
    except OSError:
        pass


def start_installer(path: Path) -> None:
    """Open the installer the usual way (Windows asks for admin rights). Raises VTError when it did not start,
    e.g. the user said «Нет» to the admin prompt. macOS: see start_mac_update."""
    if sys.platform == "darwin":
        start_mac_update(path)
        return
    try:
        os.startfile(str(path))            # ShellExecute: shows the admin prompt the installer asks for
    except OSError as e:
        log.info("installer not started: %s", e)
        raise VTError(_T("Установщик не запустился. Его можно запустить вручную: {path}", path=path)) from None


# ---------------------------------------------------------------- macOS: replace the .app from the .dmg

MAC_SCRIPT = r"""#!/bin/sh
# Waits for the old program to close, puts the new .app in its place, starts it. Logs to $4.
PID="$1"; DMG="$2"; APP="$3"; LOG="$4"
exec >>"$LOG" 2>&1
echo "update: waiting for $PID"
while kill -0 "$PID" 2>/dev/null; do sleep 0.3; done
MNT=$(mktemp -d /tmp/ntc-update.XXXXXX)
hdiutil attach -nobrowse -readonly -noautoopen -mountpoint "$MNT" "$DMG" || { open "$APP"; exit 1; }
NEW=$(ls -d "$MNT"/*.app | head -1)
if [ -z "$NEW" ]; then hdiutil detach "$MNT" -quiet; open "$APP"; exit 1; fi
rm -rf "$APP.new" && ditto "$NEW" "$APP.new" && rm -rf "$APP" && mv "$APP.new" "$APP"
STATUS=$?
hdiutil detach "$MNT" -quiet
rm -rf "$MNT" "$DMG"
echo "update: replaced ($STATUS)"
open "$APP"
"""


def mac_app_path(executable: str | None = None) -> Path:
    """The running .app bundle (…/Name.app/Contents/MacOS/exe -> …/Name.app)."""
    return Path(executable or sys.executable).resolve().parents[2]


def _designated_requirement(app: Path) -> str:
    out = subprocess.run(["codesign", "-d", "-r-", str(app)], capture_output=True, text=True, timeout=60)
    for line in (out.stdout + out.stderr).splitlines():
        if line.startswith("designated =>"):
            return line.split("=>", 1)[1].strip()
    return ""


def _signed_like(new_dmg: Path, requirement: str) -> bool:
    """The .app inside the .dmg is signed with the same certificate as this program (so it is ours, and macOS
    keeps the program's permissions after the update)."""
    if not requirement or "certificate" not in requirement:
        return False                     # an ad-hoc build: no certificate to compare
    mnt = Path(tempfile.mkdtemp(prefix="ntc-check."))
    try:
        r = subprocess.run(["hdiutil", "attach", "-nobrowse", "-readonly", "-noautoopen", "-mountpoint", str(mnt),
                            str(new_dmg)], capture_output=True, timeout=120)
        if r.returncode != 0:
            return False
        apps = list(mnt.glob("*.app"))
        ok = bool(apps) and subprocess.run(
            ["codesign", "--verify", "--deep", f"-R={requirement}", str(apps[0])],
            capture_output=True, timeout=300).returncode == 0
        subprocess.run(["hdiutil", "detach", str(mnt), "-quiet"], capture_output=True, timeout=60)
        return ok
    finally:
        try:
            mnt.rmdir()
        except OSError:
            pass


def start_mac_update(dmg: Path) -> None:
    """Check the new .app, then start a small script that replaces the program after it closes and opens it again.
    The caller quits the program right after. Raises VTError (nothing changed then)."""
    app = mac_app_path()
    if app.suffix != ".app" or not os.access(app.parent, os.W_OK):
        subprocess.run(["open", str(dmg)])        # e.g. no rights to «Программы»: the user drags it as at install
        raise VTError(_T("Не удалось обновить программу самой — открыт файл обновления: перетащите программу "
                         "в «Программы» с заменой"))
    if not _signed_like(dmg, _designated_requirement(app)):
        log.warning("update: the new program is not signed like this one")
        raise VTError(MSG_BAD_FILE)
    script = Path(tempfile.gettempdir()) / "ntc-update.sh"
    script.write_text(MAC_SCRIPT, encoding="utf-8")
    from .config import APP_DIR
    logfile = Path(APP_DIR) / "update.log"
    subprocess.Popen(["/bin/sh", str(script), str(os.getpid()), str(dmg), str(app), str(logfile)],
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                     close_fds=True, start_new_session=True)
