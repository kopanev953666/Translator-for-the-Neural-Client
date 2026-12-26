"""The accurate offline translator: Tencent Hy-MT3 1.8B run by llama.cpp's own server on the graphics card.

Unlike the light one (offline_translate) it sees a whole passage, so words are translated by their context. The
model and the engine are downloaded when the user picks it. The server listens only on this computer, with a key
that is new at every start; it frees the graphics memory when it is not used and ends together with the program.
Windows x64 only: there is no Intel Mac build of the engine.
"""

from __future__ import annotations

from .i18n import _T

import hashlib
import json
import logging
import platform
import re
import secrets
import shutil
import socket
import subprocess
import sys
import threading
import time
import zipfile
from pathlib import Path
from typing import Callable

import requests

from .errors import TranslationError, VTError

log = logging.getLogger(__name__)

MODEL_FILE = "Hy-MT3-1.8B-Q4_K_M.gguf"
MODEL_URL = ("https://huggingface.co/tencent/Hy-MT3-1.8B-GGUF/resolve/"
             "02969629feae5b30a9c084179517a5de188f8862/" + MODEL_FILE)
MODEL_SIZE = 1348432160
MODEL_SHA256 = "bae6e591103654ff43ef0de7d1492f6e6df1f955505f6bb2cc52e86fc399a942"
ENGINE_BUILD = "b13718"
ENGINE_FILE = f"llama-{ENGINE_BUILD}-bin-win-vulkan-x64.zip"
ENGINE_URL = f"https://github.com/ggml-org/llama.cpp/releases/download/{ENGINE_BUILD}/{ENGINE_FILE}"
ENGINE_SIZE = 31191918
ENGINE_SHA256 = "5d23e70dfc05201518b05ec7d5b3f475c8a068febf9faf86e79d6d717597f5af"

NAMES = {"ru": "Russian", "en": "English", "uk": "Ukrainian", "de": "German", "fr": "French", "es": "Spanish",
         "it": "Italian", "pt": "Portuguese", "pl": "Polish", "tr": "Turkish", "zh": "Simplified Chinese",
         "ja": "Japanese", "ko": "Korean", "kk": "Kazakh (Cyrillic script)", "be": "Belarusian"}
PROMPT = ("Translate the following {source} text into {lang}. Note that you should **only output the translated result "
          "without any additional explanation**:\n\n{text}")
MAX_PIECE = 2500           # characters in one request
IDLE_SECONDS = 600         # then the engine frees the graphics memory
START_TIMEOUT = 90
REQUEST_TIMEOUT = 120
SLOW = 25                  # tokens a second; below that a long reply takes half a minute or more
CHECKED = "checked.json"   # written when a test translation worked on this computer
NO_WINDOW = 0x08000000

_install_lock = threading.Lock()


def supported() -> bool:
    return sys.platform == "win32" and platform.machine().upper() in ("AMD64", "X86_64")


def folder() -> Path:
    from .config import MODELS_DIR
    return Path(MODELS_DIR) / "hy-mt3-1.8b"


def engine_exe() -> Path:
    return folder() / f"engine-{ENGINE_BUILD}" / "llama-server.exe"


def _checked() -> dict:
    try:
        data = json.loads((folder() / CHECKED).read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def pair_ok(source: str, target: str) -> bool:
    return supported() and source in NAMES and target in NAMES and source != target


def ready(source: str, target: str) -> bool:
    return (pair_ok(source, target) and _checked().get("engine") == ENGINE_BUILD
            and engine_exe().is_file() and (folder() / MODEL_FILE).is_file())


def slow() -> bool:
    speed = _checked().get("speed")
    return isinstance(speed, (int, float)) and speed < SLOW


# ---------------------------------------------------------------- download

def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while chunk := f.read(1 << 20):
            h.update(chunk)
    return h.hexdigest()


def _download(url: str, part: Path, size: int, sha256: str, on_chunk: Callable[[int], None]) -> None:
    from .offline_translate import fetch
    fetch(url, part, size, on_chunk)
    if _sha256(part) != sha256:
        part.unlink(missing_ok=True)
        raise OSError(f"{part.name}: wrong checksum")


def unpack_engine(archive: Path, target: Path) -> None:
    """The server and its libraries, without the other tools; `target` appears complete or not at all."""
    tmp = target.with_name(target.name + ".tmp")
    shutil.rmtree(tmp, ignore_errors=True)
    tmp.mkdir(parents=True)
    with zipfile.ZipFile(archive) as z:
        for info in z.infolist():
            name = Path(info.filename).name
            if name == "llama-server.exe" or name.endswith(".dll") or name.startswith("LICENSE"):
                with z.open(info) as src, open(tmp / name, "wb") as dst:
                    shutil.copyfileobj(src, dst, 1 << 20)
    shutil.rmtree(target, ignore_errors=True)
    tmp.rename(target)


def graphics_cards(output: str) -> list[str]:
    """Devices in the answer of `llama-server --list-devices`."""
    return re.findall(r"^\s+Vulkan\d+: (.+?)\s*$", output, re.M)


def _list_cards() -> list[str]:
    r = subprocess.run([str(engine_exe()), "--list-devices"], capture_output=True, text=True, encoding="utf-8",
                       errors="replace", timeout=60, stdin=subprocess.DEVNULL, creationflags=NO_WINDOW)
    return graphics_cards(r.stdout + "\n" + r.stderr)


def ensure_ready(progress: Callable[[str], None]) -> None:
    """Download what is missing and try it. The big file comes only after a graphics card has been found."""
    failed = _T("Не удалось скачать офлайн-переводчик — проверьте интернет и попробуйте снова")
    with _install_lock:
        base = folder()
        total, shown = (MODEL_SIZE + ENGINE_SIZE) // 1_000_000, -1

        def step(done: int) -> None:
            nonlocal shown
            if done // 1_000_000 != shown:
                shown = done // 1_000_000
                progress(_T("Скачиваю точный переводчик: {done} из {total} МБ", done=shown, total=total))

        try:
            base.mkdir(parents=True, exist_ok=True)
            if not engine_exe().is_file():
                part = base / (ENGINE_FILE + ".part")
                _download(ENGINE_URL, part, ENGINE_SIZE, ENGINE_SHA256, step)
                unpack_engine(part, engine_exe().parent)
                part.unlink(missing_ok=True)
            cards = _list_cards()
            log.info("accurate translator: graphics cards %s", cards)
            if not cards:
                raise VTError(_T("Точному переводчику нужна видеокарта, а она не нашлась — выберите обычный "
                                 "перевод на компьютере"))
            model = base / MODEL_FILE
            if not model.is_file():
                part = base / (MODEL_FILE + ".part")
                _download(MODEL_URL, part, MODEL_SIZE, MODEL_SHA256, lambda have: step(ENGINE_SIZE + have))
                part.replace(model)
        except (OSError, zipfile.BadZipFile, requests.RequestException, subprocess.SubprocessError):
            log.exception("accurate translator download failed")
            raise VTError(failed) from None
        # the first start prepares the graphics card (about 20 seconds once), so it is done here
        progress(_T("Проверяю переводчик на этом компьютере…"))
        try:
            SERVER.ask("Hello, how are you?", "en", "ru")
            _text, speed = SERVER.ask("The weather was nice yesterday, so we went for a long walk along the river "
                                      "and came back only in the evening, tired but happy.", "en", "ru")
        except Exception:
            log.exception("accurate translator does not work here")
            raise VTError(_T("Точный переводчик не заработал на этом компьютере — выберите другой")) from None
        log.info("accurate translator works: %.0f tokens a second", speed)
        (base / CHECKED).write_text(json.dumps({"engine": ENGINE_BUILD, "speed": round(speed, 1)}), encoding="utf-8")


# ---------------------------------------------------------------- the engine

def _end_with_program(process: subprocess.Popen):
    """Windows closes the engine when this program ends in any way, a crash included. Returns the job's handle:
    it must stay open while the engine is needed."""
    import ctypes
    from ctypes import wintypes

    class Basic(ctypes.Structure):
        _fields_ = [("a", ctypes.c_int64), ("b", ctypes.c_int64), ("LimitFlags", wintypes.DWORD),
                    ("c", ctypes.c_size_t), ("d", ctypes.c_size_t), ("e", wintypes.DWORD),
                    ("f", ctypes.c_size_t), ("g", wintypes.DWORD), ("h", wintypes.DWORD)]

    class Extended(ctypes.Structure):
        _fields_ = [("Basic", Basic), ("io", ctypes.c_uint64 * 6), ("m", ctypes.c_size_t * 4)]

    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.CreateJobObjectW.restype = wintypes.HANDLE
    k.CreateJobObjectW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR]
    k.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
    k.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
    job = k.CreateJobObjectW(None, None)
    info = Extended()
    info.Basic.LimitFlags = 0x2000          # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
    if not (job and k.SetInformationJobObject(job, 9, ctypes.byref(info), ctypes.sizeof(info))
            and k.AssignProcessToJobObject(job, int(process._handle))):
        raise OSError(ctypes.get_last_error(), "the engine cannot be tied to the program")
    return job


class Server:
    """llama-server, started at the first translation."""

    def __init__(self):
        self._lock = threading.Lock()
        self._process: subprocess.Popen | None = None
        self._job = None
        self._url = self._key = ""
        self._http = requests.Session()
        self._http.trust_env = False        # a system proxy must not see requests to this computer

    def _start(self) -> None:
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]
        self._key = secrets.token_urlsafe(24)
        self._url = f"http://127.0.0.1:{port}"
        import os
        began = time.monotonic()
        self._process = subprocess.Popen(
            [str(engine_exe()), "-m", str(folder() / MODEL_FILE), "--host", "127.0.0.1", "--port", str(port),
             "-c", "8192", "-np", "1", "--no-ui", "--offline", "--log-disable",
             "--sleep-idle-seconds", str(IDLE_SECONDS)],
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            env={**os.environ, "LLAMA_API_KEY": self._key},      # not in the command line: others can read that
            cwd=str(engine_exe().parent), creationflags=NO_WINDOW)
        try:
            self._job = _end_with_program(self._process)
            while time.monotonic() - began < START_TIMEOUT:
                if self._process.poll() is not None:
                    raise OSError(f"the engine ended with code {self._process.returncode}")
                try:
                    if self._http.get(self._url + "/health", timeout=2).status_code == 200:
                        log.info("accurate translator started in %.1f s", time.monotonic() - began)
                        return
                except requests.RequestException:
                    pass
                time.sleep(0.1)
            raise OSError("the engine did not start in time")
        except BaseException:
            self.stop()
            raise

    def stop(self) -> None:
        p, self._process = self._process, None
        if p is not None and p.poll() is None:
            p.kill()
            p.wait(10)
        if self._job:
            import ctypes
            from ctypes import wintypes
            ctypes.windll.kernel32.CloseHandle(wintypes.HANDLE(self._job))
            self._job = None

    def ask(self, text: str, source: str, target: str) -> tuple[str, float]:
        """(translation, tokens a second)."""
        body = {"messages": [{"role": "user", "content": PROMPT.format(source=NAMES[source], lang=NAMES[target], text=text)}],
                "temperature": 0, "repeat_penalty": 1.05, "max_tokens": min(4096, 200 + 2 * len(text))}
        with self._lock:
            if self._process is None or self._process.poll() is not None:
                self.stop()
                self._start()
            try:
                r = self._http.post(self._url + "/v1/chat/completions", json=body, timeout=REQUEST_TIMEOUT,
                                    headers={"Authorization": f"Bearer {self._key}"})
                r.raise_for_status()
            except requests.RequestException:
                self.stop()                 # the next translation starts a fresh one
                raise
        data = r.json()
        choice = data["choices"][0]
        if choice.get("finish_reason") != "stop":
            raise ValueError(f"unfinished translation: {choice.get('finish_reason')}")
        return choice["message"]["content"], float((data.get("timings") or {}).get("predicted_per_second") or 0)


SERVER = Server()


def translate_text(text: str, source: str, target: str, ask: Callable[[str, str, str], tuple[str, float]]) -> str:
    """Spaces around the text stay; long text goes in parts."""
    from .translate import split_keep
    body = text.strip()
    lead, tail = text[:len(text) - len(text.lstrip())], text[len(text.rstrip()):]
    return lead + "".join(ask(p, source, target)[0].strip() + ws for p, ws in split_keep(body, MAX_PIECE)) + tail


class PreciseTranslator:
    name = "Hy-MT3"

    def translate(self, text: str, source: str, target: str) -> str:
        if not text.strip():
            return text
        from . import offline_translate
        try:
            if not ready(source, target):
                raise TranslationError(_T("Офлайн-переводчик не скачан — выберите его в Настройках"))
            try:
                out = translate_text(text, source, target, SERVER.ask)
            except Exception:
                log.exception("accurate translation failed")
                raise TranslationError(_T("Офлайн-переводчик не смог перевести")) from None
            if not out.strip():
                raise TranslationError(_T("{name} вернул пустой перевод", name=self.name))
        except TranslationError:
            if not offline_translate.ready(source, target):
                raise
            light = offline_translate.OfflineTranslator()        # still nothing leaves the computer
            out = light.translate(text, source, target)
            self.last_used = self.last_engine = light.name
            return out
        self.last_used = self.last_engine = self.name
        return out
