"""Offline translation: Argos Translate language packs (CTranslate2 models) downloaded on demand.

One pack per direction, always with English on one side. The engine (ctranslate2) is installed like the offline
speech engine; the text splitter (sentencepiece) is part of the program. Nothing is loaded at import time.
The models translate one sentence at a time and do not keep markup, so lines are cut into table cells and
sentences, and code, links and the [[N]] marks of reply_translate travel as ZQ<n> placeholders.
"""

from __future__ import annotations

from .i18n import _T

import importlib
import importlib.util
import logging
import re
import shutil
import sys
import threading
import zipfile
from pathlib import Path
from typing import Callable

import requests

from .errors import TranslationError, VTError

log = logging.getLogger(__name__)

BASE_URL = "https://argos-net.com/v1/"
# language -> ((version, bytes) of the pack to English, (version, bytes) of the pack from English).
# Only versions that use sentencepiece.
PACKS: dict[str, tuple[tuple[str, int], tuple[str, int]]] = {
    "ru": (("1_9", 156239112), ("1_9", 195746693)),
    "uk": (("1_4", 98942484), ("1_4", 119889246)),
    "de": (("1_3", 150512831), ("1_3", 150508297)),
    "es": (("1_0", 87381097), ("1_0", 87503191)),
    "fr": (("1_9", 66585033), ("1_9", 65472327)),
    "it": (("1_0", 87190224), ("1_0", 87660780)),
    "pt": (("1_9", 69447231), ("1_9", 66179184)),
    "pl": (("1_9", 71696499), ("1_1", 99337861)),
    "tr": (("1_5", 120561223), ("1_5", 124742526)),
    "zh": (("1_9", 74481402), ("1_9", 70743021)),
    "ja": (("1_1", 117155716), ("1_1", 120470284)),
    "ko": (("1_1", 118852077), ("1_1", 120789009)),
}
ENGINE_PACKAGE = "ctranslate2"
MAX_PIECE = 400            # characters in one model input
BATCH = 16

# what must reach the result unchanged: [[N]] marks, `code`, web addresses
KEEP = re.compile(r"\[\[\d+\]\]|`[^`\n]+`|https?://[^\s)\]]+")
LINK_LABEL = re.compile(r"\[((?:[^\[\]\n]|\[\[\d+\]\])+)(\[\[\d+\]\])")      # "[label[[1]]": a link after reply_translate
PLACEHOLDER = re.compile(r"ZQ(\d+)")
SENTENCE_END = re.compile(r"(?<=[.!?…])(\s+)|(?<=[。！？])(\s*)")
LETTER = re.compile(r"[^\W\d_]")

# Words in another alphabet inside an English text (quoted names and phrases): the English models turn them into
# nonsense, so they stay as written. File names go whole («Плакат.html»); a phrase goes with its punctuation.
_OTHER = "\u0400-\u04ff\u3040-\u30ff\u3400-\u9fff\uac00-\ud7af"
_OTHER_WORD = rf"[\w./\\-]*[{_OTHER}](?:[\w./\\-]*[\w])?"
FOREIGN = re.compile(rf"{_OTHER_WORD}(?:[ ,.!?:;…—–-]+{_OTHER_WORD})*")
FOREIGN_BASE = 900_000     # numbers of their [[N]] marks, far from those of reply_translate

_lock = threading.Lock()
_install_lock = threading.Lock()      # a reopened Settings window must not download the same file twice at once
_models: dict[str, tuple] = {}


def directions(source: str, target: str) -> list[tuple[str, str]] | None:
    """The pack a translation needs as [(from, to)], or None when there is none for this pair."""
    if source == "en" and target in PACKS:
        return [("en", target)]
    if target == "en" and source in PACKS:
        return [(source, "en")]
    return None


def packs_for(a: str, b: str) -> list[tuple[str, str]]:
    """Both directions of a language pair (the typed text goes one way, Claude's replies the other)."""
    one, two = directions(a, b), directions(b, a)
    return one + two if one and two else []


def pack_dir(pair: tuple[str, str], models_dir: Path | None = None) -> Path:
    if models_dir is None:
        from .config import MODELS_DIR as models_dir
    return Path(models_dir) / f"argos-{pair[0]}_{pair[1]}"


def pack_ready(pair: tuple[str, str], models_dir: Path | None = None) -> bool:
    d = pack_dir(pair, models_dir)
    return (d / "sentencepiece.model").is_file() and (d / "model" / "model.bin").is_file()


def engine_installed() -> bool:
    from . import whisper_setup
    whisper_setup.add_libs_to_path()
    return importlib.util.find_spec(ENGINE_PACKAGE) is not None


def ready(source: str, target: str) -> bool:
    need = directions(source, target)
    return bool(need) and all(pack_ready(p) for p in need) and engine_installed()


def pack_info(pair: tuple[str, str]) -> tuple[str, int]:
    """(file name, size in bytes) of a direction's pack."""
    other, side = (pair[0], 0) if pair[1] == "en" else (pair[1], 1)
    version, size = PACKS[other][side]
    return f"translate-{pair[0]}_{pair[1]}-{version}.argosmodel", size


def download_mb(a: str, b: str) -> int:
    return sum(pack_info(p)[1] for p in packs_for(a, b) if not pack_ready(p)) // 1_000_000


def install_engine(progress: Callable[[str], None]) -> None:
    if engine_installed():
        return
    from . import whisper_setup
    progress(_T("Устанавливаю офлайн-переводчик…"))
    try:
        whisper_setup.pip_install(ENGINE_PACKAGE)
    except VTError:
        log.exception("offline translator engine install failed")
        raise VTError(_T("Не удалось установить офлайн-переводчик — проверьте интернет и попробуйте снова")) from None


def fetch(url: str, part: Path, size: int, on_chunk: Callable[[int], None]) -> None:
    """Download into `part`, continuing what is already there."""
    have = part.stat().st_size if part.exists() else 0
    if have > size:
        part.unlink()
        have = 0
    if have < size:
        headers = {"Range": f"bytes={have}-"} if have else {}
        with requests.get(url, headers=headers, stream=True, timeout=60) as resp:
            resp.raise_for_status()
            if have and resp.status_code != 206:      # the server sends the whole file again
                have = 0
            with open(part, "ab" if have else "wb") as f:
                for chunk in resp.iter_content(1 << 18):
                    f.write(chunk)
                    have += len(chunk)
                    on_chunk(have)
    if have != size:
        raise OSError(f"downloaded {have} bytes of {size}")


def unpack(archive: Path, target: Path) -> None:
    """Only the files the translator needs, under fixed names; `target` appears complete or not at all."""
    tmp = target.with_name(target.name + ".tmp")
    shutil.rmtree(tmp, ignore_errors=True)
    wanted = ("sentencepiece.model", "metadata.json", "README.md", "model/model.bin", "model/config.json",
              "model/shared_vocabulary.json", "model/shared_vocabulary.txt")
    with zipfile.ZipFile(archive) as z:
        for info in z.infolist():
            name = info.filename.split("/", 1)[-1]
            if name in wanted:
                out = tmp / name
                out.parent.mkdir(parents=True, exist_ok=True)
                with z.open(info) as src, open(out, "wb") as dst:
                    shutil.copyfileobj(src, dst, 1 << 20)
    shutil.rmtree(target, ignore_errors=True)
    tmp.rename(target)


def install_packs(a: str, b: str, progress: Callable[[str], None], models_dir: Path | None = None) -> None:
    todo = [p for p in packs_for(a, b) if not pack_ready(p, models_dir)]
    total = sum(pack_info(p)[1] for p in todo)
    before, shown = 0, -1
    for pair in todo:
        name, size = pack_info(pair)
        target = pack_dir(pair, models_dir)
        target.parent.mkdir(parents=True, exist_ok=True)
        part = target.parent / (name + ".part")

        def step(have: int) -> None:
            nonlocal shown
            done = (before + have) // 1_000_000
            if done != shown:
                shown = done
                progress(_T("Скачиваю словарь перевода: {done} из {total} МБ", done=done, total=total // 1_000_000))

        try:
            fetch(BASE_URL + name, part, size, step)
            unpack(part, target)
        except zipfile.BadZipFile:
            log.exception("language pack %s is broken", name)
            part.unlink(missing_ok=True)
            raise VTError(_T("Не удалось скачать офлайн-переводчик — проверьте интернет и попробуйте снова")) from None
        except (OSError, requests.RequestException):
            log.exception("language pack %s download failed", name)
            raise VTError(_T("Не удалось скачать офлайн-переводчик — проверьте интернет и попробуйте снова")) from None
        part.unlink(missing_ok=True)
        before += size


def ensure_ready(a: str, b: str, progress: Callable[[str], None]) -> None:
    with _install_lock:
        install_engine(progress)
        install_packs(a, b, progress)


def cpu_options() -> dict:
    """macOS: with several threads CTranslate2 4.9.4 (Intel build) returned broken, changing sentences and was
    3-5 times slower; with one thread the result is right."""
    return {"intra_threads": 1} if sys.platform == "darwin" else {}


def _load(pair: tuple[str, str]) -> Callable[[list[str]], list[str]]:
    import ctranslate2
    import sentencepiece

    d = pack_dir(pair)
    with _lock:
        if str(d) not in _models:
            _models[str(d)] = (
                ctranslate2.Translator(str(d / "model"), device="cpu", compute_type="int8", **cpu_options()),
                sentencepiece.SentencePieceProcessor(model_file=str(d / "sentencepiece.model")))
        model, sp = _models[str(d)]

    def run(pieces: list[str]) -> list[str]:
        res = model.translate_batch([sp.encode(p, out_type=str) for p in pieces], beam_size=4,
                                    replace_unknowns=True, max_batch_size=BATCH)
        return [sp.decode(r.hypotheses[0]) for r in res]

    return run


def _sentences(text: str) -> list[str]:
    """[sentence, gap, sentence, gap, …, sentence]; long sentences are cut further."""
    from .translate import split_keep

    parts = SENTENCE_END.split(text)
    flat: list[str] = []
    for i in range(0, len(parts), 3):
        for piece, ws in split_keep(parts[i], MAX_PIECE) or [("", "")]:
            flat += [piece, ws]
        gap = next((g for g in parts[i + 1:i + 3] if g is not None), "")
        flat[-1] += gap
    return flat


def hide_foreign(text: str) -> tuple[str, list[str]]:
    kept: list[str] = []

    def take(m: re.Match) -> str:
        kept.append(m.group(0))
        return f"[[{FOREIGN_BASE + len(kept) - 1}]]"

    return FOREIGN.sub(take, text), kept


def show_foreign(text: str, kept: list[str]) -> str:
    for i, words in enumerate(kept):
        text = text.replace(f"[[{FOREIGN_BASE + i}]]", words)
    return text


def translate_with(text: str, run: Callable[[list[str]], list[str]]) -> str:
    """`run` translates a list of plain sentences; line breaks, tables, code and links stay as they are."""
    wanted: list[str] = []          # sentences for the model

    def plan(sentence: str):
        """A function that builds the sentence's translation from the model's results."""
        if not LETTER.search(KEEP.sub("", sentence)):
            return lambda done: sentence
        labels = []

        def take_link(m: re.Match) -> str:
            labels.append((plan(m.group(1)), m.group(2)))
            return f"[[L{len(labels) - 1}]]"

        body = LINK_LABEL.sub(take_link, sentence)
        kept: list[str] = []

        def take(m: re.Match) -> str:
            kept.append(m.group(0))
            return f"ZQ{len(kept) - 1}"

        masked = re.sub(r"\[\[L\d+\]\]|" + KEEP.pattern, take, body)
        at = len(wanted)
        wanted.append(masked)
        fragments = [p for p in PLACEHOLDER.split(masked)[::2]]
        spare = []                  # used only when the model loses a placeholder
        for frag in fragments:
            if LETTER.search(frag):
                spare.append((len(wanted), frag))
                wanted.append(frag.strip())
            else:
                spare.append((None, frag))

        def back(i: int, done: list[str]) -> str:
            item = kept[i]
            if item.startswith("[[L"):
                label, address = labels[int(item[3:-2])]
                return "[" + label(done) + address
            return item

        def build(done: list[str]) -> str:
            out = done[at]
            if sorted(PLACEHOLDER.findall(out)) == sorted(str(i) for i in range(len(kept))):
                return PLACEHOLDER.sub(lambda m: back(int(m.group(1)), done), out)
            pieces = []
            for n, (index, frag) in enumerate(spare):
                if index is None:
                    pieces.append(frag)
                else:
                    lead = frag[:len(frag) - len(frag.lstrip())]
                    pieces.append(lead + done[index] + frag[len(frag.rstrip()):])
                if n < len(kept):
                    pieces.append(back(n, done))
            return "".join(pieces)

        return build

    lines = []
    for line in text.split("\n"):
        cells = line.split("|") if line.lstrip().startswith("|") else [line]
        planned = []
        for cell in cells:
            body = cell.strip()
            lead = cell[:len(cell) - len(cell.lstrip())]
            tail = cell[len(cell.rstrip()):] if body else ""
            parts = _sentences(body) if body else []
            planned.append((lead, [(plan(parts[i]), parts[i + 1]) for i in range(0, len(parts), 2)], tail))
        lines.append(planned)
    done = run(wanted) if wanted else []
    return "\n".join(
        "|".join(lead + "".join(build(done) + gap for build, gap in parts) + tail for lead, parts, tail in planned)
        for planned in lines)


class OfflineTranslator:
    name = _T("на компьютере")

    def translate(self, text: str, source: str, target: str) -> str:
        need = directions(source, target)
        if not need or not ready(source, target):
            raise TranslationError(_T("Офлайн-переводчик не скачан — выберите его в Настройках"))
        try:
            body, kept = hide_foreign(text) if source == "en" else (text, [])
            out = show_foreign(translate_with(body, _load(need[0])), kept)
        except Exception:
            log.exception("offline translation failed")
            raise TranslationError(_T("Офлайн-переводчик не смог перевести")) from None
        if text.strip() and not out.strip():
            raise TranslationError(_T("{name} вернул пустой перевод", name=self.name))
        self.last_used = self.last_engine = self.name
        return out
