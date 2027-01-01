"""Back-translation of Claude replies into the user's language — no Claude tokens, only this program.

Three ways in, one worker:
- translate_last_reply(): the bar button / tray — reads the last finished reply (reply_reader) and translates it;
- translate_clipboard(): the hotkey — translates whatever text the user copied (Ctrl+C) before;
- the auto watcher (setting reply_auto): when Claude finishes a whole turn, translates its last reply; when Claude
  stops in the middle of it to ask a question, translates the question card.
UI calls go through `post(fn, *args)` (Tk main thread); network and UI Automation run on worker threads.
"""

from __future__ import annotations

from .config import auto_allowed
from .translate import engine_name
from .i18n import _T

import logging
import re
import threading
import time
from collections import Counter
from typing import Callable

from . import reply_reader
from .errors import VTError
from .hotkeys import pretty_hotkey
from .reply_render import MARK_CHECK, MARK_RADIO, box_markdown, is_card
from .reply_translate import translate_card, translate_markdown

log = logging.getLogger(__name__)

WATCH_INTERVAL = 1.0       # seconds between looks at the Claude window in auto mode
QUIET_POLLS = 2            # Claude must look idle this many times in a row before the turn counts as finished
DRAWING_LOOKS = 3          # so many looks the end of a reply may still be growing on the screen
UNNUMBERED_POLLS = 8       # so many looks a finished reply may stay without its number before it is taken as it is
AUTO_RETRIES = 3           # a reply that could not be read yet is tried again this many times
MAX_CHARS = 20000          # longer replies are cut (free translators would refuse anyway)

MSG_PREVIOUS = _T("Claude ещё пишет новый ответ — это перевод предыдущего")
MSG_PLAIN = (_T("последний ответ прочитан с экрана: у него ещё не было кнопки «Копировать» — без жирного и ссылок; нажмите RU ещё раз через пару секунд для полного вида"))
MSG_PLAIN_PREVIOUS = _T("ответ прочитан с экрана: у него в окне Claude нет кнопки «Копировать» — без жирного и ссылок")
MSG_READING = _T("Читаю ответ Claude…")
MSG_FEWER = _T("на экране нашлось ответов: {found} из {asked}")
# titles over each reply when several are translated at once, from the newest back
TITLES = (_T("Последний ответ"), _T("Предпоследний ответ"), _T("Третий ответ с конца"), _T("Четвёртый ответ с конца"),
          _T("Пятый ответ с конца"))
TITLE_LAST_FINISHED = _T("Последний законченный ответ")


def reply_count(s) -> int:
    """How many last replies the bar button translates (setting reply_count, 1..3); 0 — automatically
    (reply_reader.AUTO: several short replies, a long one alone)."""
    try:
        return max(0, min(3, int(getattr(s, "reply_count", 0))))
    except (TypeError, ValueError):
        return 0


def titled(translations: list[str], previous: bool) -> str:
    """Several translated replies (oldest first) as one Markdown text with a title over each."""
    if len(translations) == 1:
        return translations[0]
    parts = []
    for back, text in zip(range(len(translations) - 1, -1, -1), translations):
        title = TITLE_LAST_FINISHED if back == 0 and previous else TITLES[back]
        parts.append(f"## {title}\n\n{text}")
    return "\n\n".join(parts)


MSG_PARTIAL = (_T("Claude ещё пишет — переведено то, что уже написано (без жирного и ссылок). "
               "Нажмите RU ещё раз, чтобы дополнить"))
MSG_QUESTION = _T("Claude задаёт вопрос и ждёт ответа — переведены вопрос и варианты ответа")


def split_blocks(markdown: str) -> list[str]:
    """Paragraphs, each translated once. A fenced code block (also one Claude has not closed yet) stays one
    block even with empty lines inside: code is never sent to the translator."""
    from .reply_translate import split_blocks as fenced
    out: list[str] = []
    for kind, text in fenced(markdown or ""):
        if kind == "code":
            out.append(text)
        else:
            out.extend(b.strip("\n") for b in text.split("\n\n") if b.strip())
    return out


QUESTION_LEAD = 800         # so many characters Claude wrote right before its question are translated with it


def question_part(turn: str) -> tuple[str, str]:
    """(the question card at the end of the turn's text, the card with the paragraphs right before it).
    Both "" when the text has no card with answer options."""
    blocks = split_blocks(turn)
    at = next((i for i in range(len(blocks) - 1, -1, -1) if is_card(blocks[i])
               and any(f"- {mark} " in blocks[i] for mark in (MARK_CHECK, MARK_RADIO))), None)
    if at is None:
        return "", ""
    first, room = at, QUESTION_LEAD
    while first and not is_card(blocks[first - 1]) and len(blocks[first - 1]) <= room:
        first -= 1
        room -= len(blocks[first])
    return blocks[at], "\n\n".join(blocks[first:at + 1])


class QuestionWatcher:
    """Offers each question card once: when two looks in a row saw the same one (it is drawn to the end).
    The next question of the same card is another card; a card left for another chat and opened again is still the same one.
    Answered (gone from its own chat), it may be asked again in the same words: that is a new question."""

    def __init__(self):
        self.done = self._last = self._title = ""
        self._gone = 0                 # looks in a row without the card in its own chat

    def feed(self, card: str, title: str = "") -> bool:
        same, self._last = card == self._last, card
        if card:
            self._gone = 0
            if card == self.done:
                self._title = title
        elif title and title == self._title:
            self._gone += 1
            if self._gone >= QUIET_POLLS:        # once may be a look at a chat just being opened
                self.done = ""
        if not card or not same or card == self.done:
            return False
        self.done, self._title = card, title
        return True

    def retry(self) -> None:
        self.done = ""


MSG_TRANSLATING = _T("Перевожу…")
MSG_EMPTY_CLIPBOARD = _T("В буфере обмена нет текста. Выделите текст, нажмите Ctrl+C, затем {hotkey}")
MSG_BUSY = _T("Перевод уже идёт — подождите")



def share_limit(lengths: list[int], total: int) -> list[int]:
    """How many characters of each reply to translate: all of them when everything fits; otherwise the short ones
    whole and the rest shared out, the newest (last) reply getting what is left over."""
    if sum(lengths) <= total:
        return list(lengths)
    out = [0] * len(lengths)
    left, rest = total, sorted(range(len(lengths)), key=lambda i: lengths[i])
    while rest:
        fair = left // len(rest)
        i = rest[0]
        if lengths[i] <= fair:              # fits in its fair share: whole
            out[i] = lengths[i]
            left -= lengths[i]
            rest.pop(0)
            continue
        for j in rest:                      # all the others are longer than a fair share
            out[j] = fair
        out[max(rest)] += left - fair * len(rest)      # the remainder to the newest of them
        break
    return out


class _Tracked:
    """Remembers which services really translated the pieces of one reply, in the order they were used."""

    def __init__(self, translator):
        self._t = translator
        self.engines: list[str] = []

    def __getattr__(self, name):
        return getattr(self._t, name)

    def translate(self, text: str, source: str, target: str) -> str:
        out = self._t.translate(text, source, target)
        name = engine_name(self._t)
        if name and name not in self.engines:
            self.engines.append(name)
        return out


def _send(translator, text: str, src: str, dst: str) -> str:
    """Same language on both sides: nothing to translate, nothing leaves the computer."""
    return text if src == dst else translator.translate(text, src, dst)

class ReplyService:
    def __init__(self, *, get_settings: Callable, post: Callable, window_getter: Callable,
                 make_translator: Callable, get_clipboard: Callable[[], str | None],
                 reader=reply_reader):
        self.get_settings = get_settings
        self.post = post
        self.window = window_getter          # -> ReplyWindow (created lazily on the main thread)
        self.make_translator = make_translator
        self.get_clipboard = get_clipboard
        self.reader = reader
        self._busy = threading.Lock()
        self._auto_missed = False           # the automatic job found no finished new reply
        self._watch_stop: threading.Event | None = None
        self._watch_thread: threading.Thread | None = None
        self._partial_cache: dict[tuple[str, str, str], str] = {}   # paragraphs already translated

    # --- entry points (any thread) ---
    def translate_last_reply(self, auto: bool = False) -> bool:
        """False when another translation is running (auto mode then tries again on the next look)."""
        return self._start(lambda: self._last_reply_job(auto), quiet=auto)

    def translate_clipboard(self) -> None:
        self._start(self._clipboard_job)

    def _start(self, job: Callable[[], None], quiet: bool = False) -> bool:
        if not self._busy.acquire(blocking=False):
            if not quiet:            # an automatic attempt never covers the result on screen with «busy»
                self.post(lambda: self.window().show_message(MSG_BUSY))
            return False

        def run():
            try:
                job()
            except Exception:
                log.exception("reply translation failed")
                self._show_error(_T("Не удалось перевести ответ — подробности в журнале программы"))
            finally:
                self._busy.release()
        threading.Thread(target=run, name="reply-translate", daemon=True).start()
        return True

    # --- jobs (worker thread) ---
    def _last_reply_job(self, auto: bool) -> None:
        if not auto and self._partial_job():
            return
        self._finished_reply_job(auto)

    def _partial_job(self) -> bool:
        """RU while Claude is still writing: translate what is written so far, read straight from the window
        (nothing is pressed). Each paragraph is translated once; pressing RU again adds the new ones.
        False when Claude is not writing or has written no text yet (then the finished reply is translated)."""
        read_partial = getattr(self.reader, "read_unfinished", None)
        if read_partial is None:
            return False
        part = read_partial()
        if part.status != reply_reader.OK or not part.running or not part.text.strip():
            return False
        self._translate_blocks(part.text, MSG_QUESTION if getattr(part, "question", False) else MSG_PARTIAL)
        return True

    def translate_question(self, text: str) -> bool:
        """Automatic: the question Claude is waiting with. False when another translation is running."""
        return self._start(lambda: self._translate_blocks(text, MSG_QUESTION, auto=True), quiet=True)

    def _translate_blocks(self, text: str, note: str, auto: bool = False) -> None:
        """Text read from the window, paragraph by paragraph; the ones translated before are not sent again."""
        s = self.get_settings()
        translator = _Tracked(self.make_translator(s))
        src, dst = s.target_lang, s.source_lang
        if not auto:
            self.post(lambda: self.window().show_message(MSG_TRANSLATING))
        out = []
        began = time.monotonic()
        try:
            for block in split_blocks(text[:MAX_CHARS]):
                key = (src, dst, block)
                if key not in self._partial_cache:
                    tr = lambda x: _send(translator, x, src, dst)
                    self._partial_cache[key] = translate_card(block, tr) if is_card(block) \
                        else translate_markdown(block, tr)
                out.append(self._partial_cache[key])
        except VTError as e:
            self._show_error(str(e))
            return
        if len(self._partial_cache) > 400:
            self._partial_cache.clear()
        used = getattr(translator, "last_used", "") or getattr(translator, "name", "")
        footer = " · ".join(x for x in (note, _T("Переводчик: {used}", used=used) if used else "") if x)
        log.info("unfinished reply translated in %.1f s: %s", time.monotonic() - began, ", ".join(translator.engines))
        self._show_result("\n\n".join(out), footer, translator.engines, auto,
                          speak=auto and bool(getattr(s, "reply_speak_auto", False)))

    def _finished_reply_job(self, auto: bool) -> None:
        if not auto:
            self.post(lambda: self.window().show_message(MSG_READING))
        asked = 1 if auto else reply_count(self.get_settings())
        r = self.reader.read_last_reply(asked)
        if auto and (r.status != reply_reader.OK or r.previous):
            log.info("automatic translation: the new reply is not ready (%s)", r.status)
            self._auto_missed = True      # wait for the new reply itself
            return
        if r.status != reply_reader.OK:
            if not auto:
                self._show_error(reply_reader.MESSAGES.get(r.status, reply_reader.MESSAGES[reply_reader.FAILED]),
                                 kind="muted" if r.status == reply_reader.STREAMING else "error")
            return
        texts = r.texts or [r.text]
        notes = [MSG_PREVIOUS] if r.previous else []
        if getattr(r, "plain", False):
            notes.append(MSG_PLAIN_PREVIOUS if r.previous else MSG_PLAIN)
        if asked and len(texts) < asked:
            notes.append(MSG_FEWER.format(found=len(texts), asked=asked))
        self._translate_and_show(texts, auto, note=" · ".join(notes), previous=r.previous,
                                 box=getattr(r, "box", None), cards=getattr(r, "cards", None) or [])

    def _clipboard_job(self) -> None:
        text = (self.get_clipboard() or "").strip()
        if not text:
            self._show_error(MSG_EMPTY_CLIPBOARD.format(hotkey=pretty_hotkey(self.get_settings().hotkey_reply)), kind="muted")
            return
        self._translate_and_show([text], auto=False)

    def _translate_and_show(self, texts: list[str], auto: bool, note: str = "", previous: bool = False,
                            box=None, cards: list[str] = ()) -> None:
        """texts: one or several replies, oldest first; several are shown with a title over each.
        box: Claude's next-step box under the newest reply (reply_reader.NextStep), translated and shown last."""
        s = self.get_settings()
        if not auto:
            self.post(lambda: self.window().show_message(MSG_TRANSLATING))
        limits = share_limit([len(t) for t in texts], MAX_CHARS)
        cut = [n < len(t) for n, t in zip(limits, texts)]
        limit = min((n for n, c in zip(limits, cut) if c), default=MAX_CHARS)
        translator = _Tracked(self.make_translator(s))   # a fresh instance: last_used stays per request
        src, dst = s.target_lang, s.source_lang    # the reply is in the language we translate into
        began = time.monotonic()
        try:
            tr = lambda x: translate_markdown(x, lambda y: _send(translator, y, src, dst)) if x.strip() else x
            result = titled([tr(t[:n]) for t, n in zip(texts, limits)], previous)
            for card in cards:                        # suggested tasks under the newest reply
                result += "\n\n" + translate_card(card, lambda y: _send(translator, y, src, dst))
            if box is not None:
                result += "\n\n" + box_markdown(tr(box.recap), tr(box.ask), [tr(o) for o in box.options])
        except VTError as e:
            self._show_error(str(e))
            return
        used = getattr(translator, "last_used", "") or getattr(translator, "name", "")
        log.info("reply translated in %.1f s: %s", time.monotonic() - began, ", ".join(translator.engines))
        footer = _T("Переводчик: {used}", used=used) if used else ""
        if any(cut):
            footer += _T(" · показаны первые {limit} символов", limit=limit) + (_T(" каждого ответа") if len(texts) > 1 else "")
        if note:
            footer = f"{note} · {footer}" if footer else note
        self._show_result(result, footer, translator.engines, auto, bool(getattr(s, "reply_speak_auto", False)))

    def _show_result(self, result: str, footer: str, engines: list[str], auto: bool, speak: bool = False) -> None:
        def show():
            if auto and not auto_allowed(self.get_settings()):
                return               # automatic translation was turned off meanwhile: nothing pops up
            w = self.window()
            w.show_translation(result, footer, engines=engines)
            if speak:
                try:
                    w.speak_now()
                except VTError as e:
                    w.footer.config(text=str(e))
        self.post(show)

    def _show_error(self, text: str, kind: str = "error") -> None:
        self.post(lambda: self.window().show_message(text, kind))

    # --- auto mode ---
    def sync_auto(self) -> None:
        """Start or stop the watcher to match the reply_auto setting."""
        on = auto_allowed(self.get_settings())
        if on and self._watch_thread is None:
            self._watch_stop = threading.Event()
            self._watch_thread = threading.Thread(target=self._watch, args=(self._watch_stop,),
                                                  name="reply-watch", daemon=True)
            self._watch_thread.start()
        elif not on and self._watch_thread is not None:
            self.stop()

    def stop(self) -> None:
        if self._watch_stop is not None:
            self._watch_stop.set()
        self._watch_thread = self._watch_stop = None

    def _watch(self, stop: threading.Event) -> None:
        watcher, questions = TurnWatcher(), QuestionWatcher()
        open_question = getattr(self.reader, "open_question", None)
        started, turn, tries = "", 0, 0
        seen = None
        while not stop.wait(WATCH_INTERVAL):
            try:
                running, rid, *where = self.reader.turn_state()
            except Exception:
                log.exception("turn state failed")
                continue
            if self._auto_missed:
                self._auto_missed = False
                if tries < AUTO_RETRIES:
                    watcher.retry(started)
            finished = watcher.feed(running, rid, *where)
            now = (running, rid, watcher.seen_running, watcher._moved)
            if now != seen:              # ids and states only, never any text: tells why a reply was not translated
                seen = now
                log.info("watch: writing=%s reply=%s turn seen=%s other chat=%s done=%s", running, rid or "-",
                         watcher.seen_running, watcher._moved, watcher.done_id or "-")
            if finished:
                rid = watcher.done_id    # an old reply's id is replaced by FEED_END
                tries = tries + 1 if (rid, watcher.turns) == (started, turn) else 0
                started, turn = rid, watcher.turns
                log.info("automatic translation: Claude has finished (%s)", rid)
                if not self.translate_last_reply(auto=True):
                    watcher.retry(rid)   # busy with another translation: this reply is not done, try again
            elif open_question is not None:      # Claude waits for an answer: its turn does not end
                card, text = question_part(open_question()) if running else ("", "")
                if questions.feed(card, where[0] if where else ""):
                    log.info("automatic translation: Claude asks a question")
                    if not self.translate_question(text):
                        questions.retry()


def is_unnumbered(reply_id: str) -> bool:
    """A Claude Code reply that Claude still calls «the message being sent now»: a moment after it is finished
    it gets its number («Сообщение 42»), and only then is it complete."""
    return reply_id.startswith("feed|") and reply_id != reply_reader.FEED_END and not reply_id.rstrip()[-1:].isdigit()


OWN_WORDS = 30            # a message's first words this long tell it from the others («yes», «Done.» do not)
OWN_SHORT = 3             # ...or this many shorter messages, each of them said only once


def renumbered(known, trail, shift: int) -> int | None:
    """By how much Claude's message numbers differ now from the ones in `known`, None: these are other messages,
    or the chat repeats itself so much that nobody can tell.
    Claude counts only the messages it has loaded: scrolling far up loads older ones, and all the numbers grow.
    Meanwhile it keeps the last messages loaded right next to much older ones.
    `shift` is the difference found last time: it stays while the messages agree with it."""
    by_number: dict[int, set] = {}
    for n, kind, text in known:
        by_number.setdefault(n, set()).add((kind, text))
    if not by_number:
        return None
    newest = max(by_number)
    numbers = {n for n, _kind, _text in trail}
    texts = Counter(what for there in by_number.values() for what in there)

    def fits(d: int) -> bool:
        same = other = 0
        for n, kind, text in trail:
            there = by_number.get(n - d)
            if there and (kind, text) in there:
                same += 1
            elif there and not any(k == kind == "reply" and (t.startswith(text) or text.startswith(t)) for k, t in there):
                if n - d == newest:
                    return False
                other += 1                      # (the first words of a reply being written may still grow)
        # messages newer than all the known ones come right after them, never after a gap
        return same > other and (max(numbers) <= newest + d or newest + d in numbers)

    def certain(d: int) -> bool:
        own = {(kind, text) for n, kind, text in trail
               if texts[(kind, text)] == 1 and (kind, text) in by_number.get(n - d, ())}
        return len(own) >= OWN_SHORT or any(len(text) >= OWN_WORDS for _kind, text in own)

    if fits(shift) and (max(numbers) - shift - newest <= 2 or certain(shift)):    # a question and its answer are new
        return shift
    # The newest known message must be there. Said several times — its last place: the ones before it are old
    for d in sorted({n - newest for n, *what in trail if tuple(what) in by_number[newest]} - {shift}, reverse=True):
        if fits(d):
            return d if certain(d) else None
    return None


class TurnWatcher:
    """Decides when a whole Claude turn has finished: Claude was seen writing, then looked idle
    QUIET_POLLS times in a row, and the last reply is not the one already translated.
    A short reply may be written between two looks: then a newer message number in the same conversation is
    enough. Opening another conversation or scrolling up also changes the last reply, so the conversation is
    recognized by its last messages; when Claude numbers them anew, by their words and order.
    Replies that existed before the watcher started are never translated."""

    def __init__(self, quiet_polls: int = QUIET_POLLS):
        self.quiet_polls = quiet_polls
        self.started = False
        self.seen_running = False
        self.quiet = 0
        self.done_id = ""
        self._known: set = set()       # messages seen in the followed conversation
        self._shift = 0                # Claude's numbers now minus the numbers in _known, done_id and _top
        self._same_chat = False        # this look shows messages of the followed conversation
        self._look_shift = 0           # the difference already taken away from this look's numbers
        self._title = self._last_title = ""
        self._moved = False
        self._top = 0                  # number of its newest reply already dealt with
        self._last_id = ""
        self.done_tail: str | None = ""   # last words of the reply already dealt with; None: any words are new
        self._end = ""                 # the pieces of text the reply dealt with ended with...
        self._end_looks = 0            # ...and for how many looks (Claude may still be drawing them at first)
        self._run_looks = 0            # looks in a row that saw Claude writing in _run_title
        self.turns = 0                 # turns seen being written
        self._run_title = ""           # the conversation Claude was seen writing in
        self._end_done = False         # the last turn was dealt with without knowing its reply's number

    def _follow(self, title: str, trail) -> int | None:
        """Number of the newest reply when it is new in the followed conversation, else None."""
        if not trail:
            return None
        newest = max((n for n, kind, _text in trail if kind == "reply"), default=0)
        if self._same_chat:
            self._known |= set(trail)
            if title == self._last_title:       # renamed; for one look the title may belong to the next one
                self._title = title
            self._last_title = title
            return newest if newest > self._top else None
        if self.seen_running and title == self._run_title and self._run_looks > 1:
            # the followed turn itself: none of its messages was loaded while Claude was writing (a long turn)
            self._settle(title, trail, newest)
            return None
        if not self._known or (title and title != self._title):       # the first look or another conversation
            if self._known:
                self.seen_running = False
                self._moved = True
            self._settle(title, trail, newest)
        return None                    # else: scrolled far up in the same one, or nothing to tell them apart

    def _older_reply(self, trail) -> bool:
        """The newest loaded reply stands before a message of the user seen earlier: after a long turn Claude may
        keep an old reply loaded and only the end of the new one."""
        if self._moved or not self._same_chat:
            return False
        asked = max((n for n, kind, _text in self._known if kind == "user"), default=0)
        return asked > max((n for n, kind, _text in trail if kind == "reply"), default=0)

    def _settle(self, title: str, trail, newest: int) -> None:
        self._known, self._title, self._last_title, self._top = set(trail), title, title, newest
        self._shift = self._look_shift

    def _numbers(self, reply_id: str, trail) -> tuple[str, tuple]:
        """The look with the numbers the followed conversation had at first, whatever Claude has loaded since."""
        found = renumbered(self._known, trail, self._shift) if trail else None
        self._same_chat, self._look_shift = found is not None, found or 0
        if not trail:
            self._look_shift = self._shift
        elif found is not None:
            self._shift = found
        if not self._look_shift:
            return reply_id, trail
        m = re.fullmatch(r"(feed\|\D+)(\d+)", reply_id)
        if m:
            reply_id = f"{m[1]}{int(m[2]) - self._look_shift}"
        return reply_id, tuple((n - self._look_shift, kind, text) for n, kind, text in trail)

    def _done(self, reply_id: str, tail: str | None) -> None:
        self.done_id, self.done_tail = reply_id, tail
        self._end, self._end_looks = tail or "", 0

    def _went_on(self, tail: str) -> bool:
        """Claude has added something short to the reply dealt with, between two looks: after its last piece there
        are new ones now. Scrolling also changes the pieces, but then the old last one is not before them."""
        old, new = self._end.split("\n")[-1], tail.split("\n")
        if old and old in new[:-1] and old != new[-1]:
            if self._end_looks >= DRAWING_LOOKS:
                return True
            self._end, self._end_looks = tail, 0
        self._end_looks += 1
        return False

    def _same_reply(self, reply_id: str, tail: str) -> bool:
        """The reply already dealt with. A long turn is one message with one number from start to finish, also when
        Claude stops and goes on after a background task: after Claude was seen writing, new last words are news."""
        if reply_id != self.done_id:
            return False
        return not self.seen_running or (self.done_tail is not None and tail == self.done_tail)

    def feed(self, running: bool, reply_id: str, title: str = "", trail=(), tail: str = "") -> bool:
        self._moved = False
        reply_id, trail = self._numbers(reply_id, trail)
        fresh = self._follow(title, trail)
        unnumbered = is_unnumbered(reply_id)
        if reply_id and not unnumbered and self._older_reply(trail):
            reply_id = reply_reader.FEED_END
        same, self._last_id = reply_id == self._last_id, reply_id
        if self._moved:                # another conversation was opened
            self._done(reply_id, tail)
            self._end_done = False
        elif self._end_done and not running and not unnumbered and reply_id not in ("", reply_reader.FEED_END):
            # the beginning of the reply translated as FEED_END is loaded now: it is the same reply
            self._end_done = False
            self._done(reply_id, tail)
            self._settle(title, trail, max((n for n, kind, _text in trail if kind == "reply"), default=0))
            return False
        if not self.started:
            self.started = True
            self._done(reply_id, tail)
            self.seen_running = running
            self._run_title = title if running else ""
            self._run_looks = int(running)
            return False
        if running:
            self.turns += not self.seen_running
            self.seen_running = True
            self._run_looks = self._run_looks + 1 if title == self._run_title else 1
            self._run_title = title
            self._end_done = False
            self.quiet = 0
            return False
        if not self.seen_running:
            if trail and not self._same_chat and not self._moved:
                self.quiet = 0               # scrolled far up: an old message may have the number of a new one
                return False
            if reply_id == self.done_id and reply_id != reply_reader.FEED_END and self._went_on(tail):
                self.seen_running = True
                self._run_title = title
                self.quiet = 0
            elif reply_id == self.done_id:
                self.done_tail = tail        # Claude may still be drawing its last words
        if not self.seen_running:
            if fresh is None or tail and tail == self.done_tail:     # the same last words: only the number is new
                self.quiet = 0
                return False
            if not same:
                self.quiet = 0
        self.quiet += 1
        if reply_id == reply_reader.FEED_END:      # tells no reply from another: only right after a turn seen here
            if not self.seen_running or title != self._run_title:
                self.quiet = 0
                return False
        elif self._same_reply(reply_id, tail):
            return False
        if self.quiet < (UNNUMBERED_POLLS if unnumbered else self.quiet_polls) or not reply_id:
            return False
        self._end_done = unnumbered or reply_id == reply_reader.FEED_END
        self._previous_done = self.done_id
        self._done(reply_id, tail)
        self._end_looks = self.quiet          # its end has already been seen drawn
        self.seen_running = False
        self.quiet = 0
        if trail and not self._end_done:
            self._settle(title, trail, max((n for n, kind, _text in trail if kind == "reply"), default=0))
        return True

    def retry(self, reply_id: str) -> None:
        """The finished reply could not be started: the next quiet look offers it again."""
        if self.done_id == reply_id:
            self._done(getattr(self, "_previous_done", ""), None)
            self.seen_running = True
            self._end_done = False
            self.quiet = self.quiet_polls - 1
