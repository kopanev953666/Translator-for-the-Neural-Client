"""Translation engines: Yandex Cloud Translate v2; free = Google gtx endpoint with MyMemory as its backup
(Google sometimes answers 429 "too many requests" for hours); Auto = Yandex -> free."""

from __future__ import annotations

from .i18n import _T

import time
from concurrent.futures import ThreadPoolExecutor
from typing import Protocol

import requests

from .errors import AuthError, NetworkError, TranslationError, VTError

YANDEX_TRANSLATE_URL = "https://translate.api.cloud.yandex.net/translate/v2/translate"
FREE_TRANSLATE_URL = "https://translate.googleapis.com/translate_a/single"
MYMEMORY_URL = "https://api.mymemory.translated.net/get"
MYMEMORY_CHUNK = 450       # characters: a piece size for split_for_limit
YANDEX_LIMIT = 10_000     # characters of source text per Yandex Translate request
MYMEMORY_BYTES = 500       # MyMemory accepts up to 500 bytes of UTF-8 in q (Cyrillic: 2 bytes a letter, CJK: 3)
MYMEMORY_PARALLEL = 4      # requests at a time: one after another a long reply took half a minute
GOOGLE_REST = 300          # seconds without asking Google after its «too many requests»
MYMEMORY_REST = 1800      # the same after MyMemory's daily limit
TIMEOUT = 15

MSG_NO_KEY = _T("Не задан ключ Yandex Cloud — откройте Настройки")
MSG_BAD_KEY = _T("Ключ Yandex Cloud не подошёл")
MSG_NETWORK = _T("Нет связи с сервисом перевода")


class Translator(Protocol):
    name: str

    def translate(self, text: str, source: str, target: str) -> str: ...


class YandexTranslator:
    name = _T("Яндекс")

    def __init__(self, api_key: str, folder_id: str = ""):
        self._api_key = api_key
        self.folder_id = folder_id

    def __repr__(self) -> str:  # never expose the key
        return f"YandexTranslator(folder_id={self.folder_id!r})"

    def translate(self, text: str, source: str, target: str) -> str:
        if not self._api_key:
            raise AuthError(MSG_NO_KEY)
        if len(text) > YANDEX_LIMIT:         # Yandex takes up to 10 000 characters a request: in parts, in order
            return "".join(self.translate(p, source, target) + ws for p, ws in split_keep(text, YANDEX_LIMIT))
        body = {"sourceLanguageCode": source, "targetLanguageCode": target, "texts": [text]}
        if self.folder_id:
            body["folderId"] = self.folder_id
        try:
            resp = requests.post(
                YANDEX_TRANSLATE_URL,
                headers={"Authorization": f"Api-Key {self._api_key}"},
                json=body,
                timeout=TIMEOUT,
            )
        except (requests.ConnectionError, requests.Timeout):
            raise NetworkError(MSG_NETWORK) from None
        except requests.RequestException:
            raise TranslationError(_T("Ошибка запроса к Яндекс Переводчику")) from None
        if resp.status_code in (401, 403):
            raise AuthError(MSG_BAD_KEY)
        if resp.status_code != 200:
            raise TranslationError(_T("Яндекс Переводчик вернул ошибку (код {status_code})", status_code=resp.status_code))
        try:
            out = "".join(item["text"] for item in resp.json()["translations"])
        except (ValueError, KeyError, TypeError):
            raise TranslationError(_T("Яндекс Переводчик вернул непонятный ответ")) from None
        return _not_empty(out, text, self.name)


class GoogleFreeTranslator:
    name = "Google"
    rest_until = 0.0           # shared by all instances: a new one is made for every reply

    def translate(self, text: str, source: str, target: str) -> str:
        if time.monotonic() < GoogleFreeTranslator.rest_until:
            raise TranslationError(_T("Google временно отказывает: слишком много запросов (код 429)"))
        params = {"client": "gtx", "sl": source, "tl": target, "dt": "t", "q": text}
        try:
            resp = requests.get(FREE_TRANSLATE_URL, params=params, timeout=TIMEOUT)
        except (requests.ConnectionError, requests.Timeout):
            raise NetworkError(MSG_NETWORK) from None
        except requests.RequestException:
            raise TranslationError(_T("Ошибка запроса к Google")) from None
        if resp.status_code == 429:
            GoogleFreeTranslator.rest_until = time.monotonic() + GOOGLE_REST
            raise TranslationError(_T("Google временно отказывает: слишком много запросов (код 429)"))
        if resp.status_code != 200:
            raise TranslationError(_T("Google вернул ошибку (код {status_code})", status_code=resp.status_code))
        try:
            segments = resp.json()[0]
            out = "".join(seg[0] for seg in segments if seg and isinstance(seg[0], str))
        except (ValueError, KeyError, IndexError, TypeError):
            raise TranslationError(_T("Google вернул непонятный ответ")) from None
        return _not_empty(out, text, self.name)


def utf8_len(text: str) -> int:
    return len(text.encode("utf-8"))


def split_by_bytes(text: str, limit: int) -> list[tuple[str, str]]:
    """Pieces of at most `limit` UTF-8 bytes (see split_keep)."""
    return split_keep(text, limit, utf8_len)


def split_keep(text: str, limit: int, measure=len) -> list[tuple[str, str]]:
    """Cut text into pieces with measure(piece) <= limit: at a sentence end, else a space, else between two
    characters (never inside one). Returns (piece, whitespace that followed it) so the result joins back
    without an added or lost space."""
    out: list[tuple[str, str]] = []
    rest = text
    while measure(rest) > limit:
        n, size = 0, 0
        for ch in rest:                      # the longest prefix that fits
            size += measure(ch)
            if size > limit:
                break
            n += 1
        window = rest[:n]
        cut = max(window.rfind(". "), window.rfind("! "), window.rfind("? "), window.rfind("\n"))
        if cut > 0:
            cut += 1
        else:
            cut = window.rfind(" ")
            if cut <= 0:
                cut = max(n, 1)
        piece, rest = rest[:cut], rest[cut:]
        body = piece.rstrip()
        lead = rest[:len(rest) - len(rest.lstrip())]
        rest = rest.lstrip()
        out.append((body, piece[len(body):] + lead))
    if rest:
        out.append((rest, ""))
    return out


def _not_empty(result: str, source_text: str, name: str) -> str:
    """A service that answers «200 OK» with nothing in it has not translated: never paste an empty string."""
    if source_text.strip() and not (result or "").strip():
        raise TranslationError(_T("{name} вернул пустой перевод", name=name))
    return result


def split_for_limit(text: str, limit: int = MYMEMORY_CHUNK) -> list[str]:
    """Cut text into pieces <= limit characters, preferring sentence ends, then spaces."""
    text = text.strip()
    pieces: list[str] = []
    while len(text) > limit:
        window = text[:limit]
        cut = max(window.rfind(". "), window.rfind("! "), window.rfind("? "), window.rfind("\n"))
        if cut > 0:
            cut += 1
        else:
            cut = window.rfind(" ")
            if cut <= 0:
                cut = limit
        pieces.append(text[:cut].strip())
        text = text[cut:].strip()
    if text:
        pieces.append(text)
    return pieces


class MyMemoryTranslator:
    """Free MyMemory API, no key (about 5000 characters a day per computer)."""
    name = "MyMemory"
    rest_until = 0.0

    def _one(self, text: str, source: str, target: str) -> str:
        if time.monotonic() < MyMemoryTranslator.rest_until:
            raise TranslationError(_T("MyMemory: дневной лимит бесплатных переводов исчерпан"))
        try:
            resp = requests.get(MYMEMORY_URL, params={"q": text, "langpair": f"{source}|{target}"}, timeout=TIMEOUT)
        except (requests.ConnectionError, requests.Timeout):
            raise NetworkError(MSG_NETWORK) from None
        except requests.RequestException:
            raise TranslationError(_T("Ошибка запроса к MyMemory")) from None
        if resp.status_code == 429:
            MyMemoryTranslator.rest_until = time.monotonic() + MYMEMORY_REST
            raise TranslationError(_T("MyMemory: дневной лимит бесплатных переводов исчерпан"))
        if resp.status_code != 200:
            raise TranslationError(_T("MyMemory вернул ошибку (код {status_code})", status_code=resp.status_code))
        try:
            data = resp.json()
            out = data["responseData"]["translatedText"]
            status = int(data.get("responseStatus", 200))
        except (ValueError, KeyError, TypeError):
            raise TranslationError(_T("MyMemory вернул непонятный ответ")) from None
        if data.get("quotaFinished") or status == 429 or (isinstance(out, str) and out.startswith("MYMEMORY WARNING")):
            MyMemoryTranslator.rest_until = time.monotonic() + MYMEMORY_REST
            raise TranslationError(_T("MyMemory: дневной лимит бесплатных переводов исчерпан"))
        if status != 200 or not isinstance(out, str) or not out.strip():
            raise TranslationError(_T("MyMemory не смог перевести (код {status})", status=status))
        return out

    def translate(self, text: str, source: str, target: str) -> str:
        """Lines are kept: they go in batches as large as MyMemory takes, a few at a time; a longer line is cut."""
        from .reply_translate import batch_lines, translate_lines

        def piece(chunk: str) -> str:
            if not chunk.strip():
                return chunk
            if utf8_len(chunk) <= MYMEMORY_BYTES:
                return self._one(chunk, source, target)
            if "\n" in chunk:                 # a batch of lines: each line on its own
                return "\n".join(piece(line) for line in chunk.split("\n"))
            return "".join(self._one(p, source, target) + ws for p, ws in split_by_bytes(chunk, MYMEMORY_BYTES))

        lines = text.strip().split("\n")
        if len(lines) == 1:
            return piece(lines[0])
        widest = max(utf8_len(line) / len(line) for line in lines if line)       # bytes a character
        limit = int(MYMEMORY_BYTES / widest)
        batches = batch_lines(lines, limit)
        with ThreadPoolExecutor(MYMEMORY_PARALLEL) as pool:
            results = list(pool.map(lambda b: translate_lines([lines[i] for i in b], piece, limit), batches))
        for batch, done in zip(batches, results):
            for i, line in zip(batch, done):
                lines[i] = line
        return "\n".join(lines)


def backup_engine(choice: str, source: str, target: str):
    """The downloaded offline translator that steps in when the online service fails, or None.
    A chosen one that is not there (or cannot run on this computer) is replaced by the other."""
    from . import offline_translate, precise_translate
    if choice == "none":
        return None
    precise = precise_translate.ready(source, target)
    light = offline_translate.ready(source, target)
    if precise and (choice == "precise" or not light or (choice == "auto" and not precise_translate.slow())):
        return precise_translate.PreciseTranslator()
    return offline_translate.OfflineTranslator() if light else None


class WithOfflineBackup:
    """An online translator; when it fails, the downloaded offline one."""

    def __init__(self, online: Translator, choice: str):
        self.online = online
        self.choice = choice
        self.name = online.name
        self.last_used = ""

    def translate(self, text: str, source: str, target: str) -> str:
        try:
            result = self.online.translate(text, source, target)
        except VTError as e:
            backup = backup_engine(self.choice, source, target)
            if backup is None:
                raise
            try:
                result = backup.translate(text, source, target)
            except VTError as e2:
                raise type(e2)(f"{self.online.name}: {e}; {backup.name}: {e2}") from None
            self.last_engine = engine_name(backup)
            self.last_used = _T("{used} ({name} недоступен: {e})", used=self.last_engine, name=self.online.name, e=e)
            return result
        self.last_used = self.last_engine = engine_name(self.online)
        return result


class FreeTranslator:
    """Free translation without a key: Google first, MyMemory if Google refuses."""
    name = _T("бесплатный")

    def __init__(self, engines: list | None = None, offline_backup: str = "auto"):
        # the downloaded offline translator, when both services fail
        self.offline_backup = offline_backup if engines is None else "none"
        self.engines = engines if engines is not None else [GoogleFreeTranslator(), MyMemoryTranslator()]
        self.last_used: str = ""

    def translate(self, text: str, source: str, target: str) -> str:
        errors: list[tuple[str, VTError]] = []
        backup = backup_engine(self.offline_backup, source, target)
        engines = self.engines + ([backup] if backup else [])
        for engine in engines:
            try:
                result = engine.translate(text, source, target)
            except VTError as e:
                errors.append((engine.name, e))
                continue
            note = _T(", {value} недоступен", value=errors[0][0]) if errors else ""
            self.last_used = f"{self.name} ({engine.name}{note})"
            self.last_engine = engine_name(engine)
            return result
        last = errors[-1][1]
        if len(errors) == 1:
            raise last
        raise type(last)(_T("Бесплатные переводчики недоступны — ") + "; ".join(f"{n}: {e}" for n, e in errors)) from None


class AutoTranslator:
    name = _T("авто")

    def __init__(self, primary: Translator | None, fallback: Translator):
        self.primary = primary
        self.fallback = fallback
        self.last_used: str = ""

    def translate(self, text: str, source: str, target: str) -> str:
        if self.primary is not None:
            try:
                result = self.primary.translate(text, source, target)
                self.last_used = self.primary.name
                self.last_engine = engine_name(self.primary)
                return result
            except VTError as e:
                try:
                    result = self.fallback.translate(text, source, target)
                except VTError as e2:
                    raise type(e2)(f"{self.primary.name}: {e}; {self.fallback.name}: {e2}") from None
                used = getattr(self.fallback, "last_used", "") or self.fallback.name
                self.last_used = _T("{used} ({name} недоступен: {e})", used=used, name=self.primary.name, e=e)
                self.last_engine = engine_name(self.fallback)
                return result
        result = self.fallback.translate(text, source, target)
        self.last_used = getattr(self.fallback, "last_used", "") or self.fallback.name
        self.last_engine = engine_name(self.fallback)
        return result


def engine_name(translator) -> str:
    """The service that really did the last translation: Яндекс, Google or MyMemory (not «авто»/«бесплатный»)."""
    return getattr(translator, "last_engine", "") or getattr(translator, "name", "")


def make_translator(s) -> Translator:
    if s.translator == "yandex":
        return WithOfflineBackup(YandexTranslator(s.yandex_api_key, s.yandex_folder_id), s.offline_backup)
    if s.translator == "free":
        return FreeTranslator(offline_backup=s.offline_backup)
    if s.translator == "precise":
        from . import precise_translate
        if precise_translate.pair_ok(s.source_lang, s.target_lang):      # never goes online by itself
            return precise_translate.PreciseTranslator()
    if s.translator in ("offline", "precise"):
        from . import offline_translate
        if offline_translate.packs_for(s.source_lang, s.target_lang):    # never goes online by itself
            return offline_translate.OfflineTranslator()
        return FreeTranslator(offline_backup=s.offline_backup)           # no pack for this language
    primary = YandexTranslator(s.yandex_api_key, s.yandex_folder_id) if s.yandex_api_key else None
    return AutoTranslator(primary, FreeTranslator(offline_backup=s.offline_backup))


def translate_text(t: Translator, text: str, source: str, target: str) -> str:
    if not text or not text.strip() or source == target:
        return text
    return t.translate(text, source, target)
