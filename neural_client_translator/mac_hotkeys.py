"""macOS: global hotkeys, with the part of the `keyboard` library's interface HotkeyManager uses
(add_hotkey, remove_hotkey, on_release, unhook).

A listen-only Quartz event tap on its own thread, keys by their virtual key code (layout-independent, like the
Windows version). Modifier names stay the same as on Windows: ctrl = Control, alt = Option, shift = Shift,
windows = Command. The tap needs the Accessibility (or Input Monitoring) permission. Imported only on macOS.
"""

from __future__ import annotations

import logging
import threading

log = logging.getLogger(__name__)

# macOS virtual key codes (kVK_*) -> the names hotkeys.py uses
KEY_NAMES: dict[int, str] = {
    0: "a", 11: "b", 8: "c", 2: "d", 14: "e", 3: "f", 5: "g", 4: "h", 34: "i", 38: "j", 40: "k", 37: "l",
    46: "m", 45: "n", 31: "o", 35: "p", 12: "q", 15: "r", 1: "s", 17: "t", 32: "u", 9: "v", 13: "w", 7: "x",
    16: "y", 6: "z",
    29: "0", 18: "1", 19: "2", 20: "3", 21: "4", 23: "5", 22: "6", 26: "7", 28: "8", 25: "9",
    49: "space", 36: "enter", 76: "enter", 48: "tab", 51: "backspace", 117: "delete", 115: "home", 119: "end",
    116: "page up", 121: "page down", 123: "left", 124: "right", 125: "down", 126: "up", 53: "esc",
    82: "num 0", 83: "num 1", 84: "num 2", 85: "num 3", 86: "num 4", 87: "num 5", 88: "num 6", 89: "num 7",
    91: "num 8", 92: "num 9",
    122: "f1", 120: "f2", 99: "f3", 118: "f4", 96: "f5", 97: "f6", 98: "f7", 100: "f8", 101: "f9", 109: "f10",
    103: "f11", 111: "f12", 105: "f13", 107: "f14", 113: "f15", 106: "f16", 64: "f17", 79: "f18", 80: "f19",
    90: "f20",
}
MOD_ORDER = ("ctrl", "alt", "shift", "windows")


def mods_from_flags(flags: int) -> frozenset[str]:
    out = set()
    if flags & (1 << 18):
        out.add("ctrl")
    if flags & (1 << 19):
        out.add("alt")
    if flags & (1 << 17):
        out.add("shift")
    if flags & (1 << 20):
        out.add("windows")
    return frozenset(out)


def parse_combo(combo: str) -> tuple[frozenset[str], str]:
    parts = [p.strip() for p in combo.lower().split("+") if p.strip()]
    mods = frozenset("windows" if p in ("win", "cmd", "command") else p for p in parts if p in
                     ("ctrl", "alt", "shift", "windows", "win", "cmd", "command"))
    keys = [p for p in parts if p not in ("ctrl", "alt", "shift", "windows", "win", "cmd", "command")]
    if len(keys) != 1 or keys[0] not in set(KEY_NAMES.values()):
        raise ValueError(f"unsupported combination: {combo}")
    return mods, keys[0]


class Backend:
    """The `keyboard`-library calls HotkeyManager makes, over a Quartz event tap."""

    def __init__(self):
        self._lock = threading.Lock()
        self._hotkeys: dict[int, tuple[frozenset[str], str, object]] = {}
        self._release: dict[int, object] = {}
        self._next = 0
        self._thread = None
        self._loop = None
        self._tap = None

    # --- keyboard-library interface ---
    def key_to_scan_codes(self, key: str) -> tuple[int, ...]:
        """macOS key codes of a key name (they do not depend on the keyboard layout)."""
        return tuple(code for code, name in KEY_NAMES.items() if name == key)

    def add_hotkey(self, combo: str, callback):
        mods, key = parse_combo(combo)
        self._start()
        with self._lock:
            self._next += 1
            self._hotkeys[self._next] = (mods, key, callback)
            return self._next

    def remove_hotkey(self, handle) -> None:
        with self._lock:
            self._hotkeys.pop(handle, None)

    def on_release(self, callback):
        self._start()
        with self._lock:
            self._next += 1
            self._release[self._next] = callback
            return self._next

    def unhook(self, handle) -> None:
        with self._lock:
            self._release.pop(handle, None)

    # --- the tap ---
    def _start(self) -> None:
        if self._thread is not None:
            return
        ready = threading.Event()
        self._thread = threading.Thread(target=self._run, args=(ready,), name="mac-hotkeys", daemon=True)
        self._thread.start()
        ready.wait(2.0)

    def _run(self, ready: threading.Event) -> None:
        import Quartz
        mask = (Quartz.CGEventMaskBit(Quartz.kCGEventKeyDown) | Quartz.CGEventMaskBit(Quartz.kCGEventKeyUp))

        def callback(_proxy, etype, event, _refcon):
            try:
                if etype in (Quartz.kCGEventTapDisabledByTimeout, Quartz.kCGEventTapDisabledByUserInput):
                    Quartz.CGEventTapEnable(self._tap, True)
                    return event
                code = Quartz.CGEventGetIntegerValueField(event, Quartz.kCGKeyboardEventKeycode)
                if etype == Quartz.kCGEventKeyDown:
                    self._key_down(code, int(Quartz.CGEventGetFlags(event)))
                elif etype == Quartz.kCGEventKeyUp:
                    self._key_up(code)
            except Exception:
                log.exception("hotkey callback failed")
            return event

        import time
        warned = False
        while True:         # until the user grants the permission: then the hotkeys start working by themselves
            self._tap = Quartz.CGEventTapCreate(Quartz.kCGSessionEventTap, Quartz.kCGHeadInsertEventTap,
                                                Quartz.kCGEventTapOptionListenOnly, mask, callback, None)
            if self._tap is not None:
                break
            if not warned:
                log.warning("hotkeys: event tap not created (no Accessibility / Input Monitoring permission)")
                warned = True
            ready.set()
            time.sleep(3)
        src = Quartz.CFMachPortCreateRunLoopSource(None, self._tap, 0)
        self._loop = Quartz.CFRunLoopGetCurrent()
        Quartz.CFRunLoopAddSource(self._loop, src, Quartz.kCFRunLoopCommonModes)
        Quartz.CGEventTapEnable(self._tap, True)
        ready.set()
        Quartz.CFRunLoopRun()

    @property
    def active(self) -> bool:
        return self._tap is not None

    def _key_down(self, code: int, flags: int) -> None:
        name = KEY_NAMES.get(code)
        if name is None:
            return
        mods = mods_from_flags(flags)
        with self._lock:
            hits = [cb for m, k, cb in self._hotkeys.values() if k == name and m == mods]
        for cb in hits:
            threading.Thread(target=cb, daemon=True).start()

    def _key_up(self, code: int | None = None) -> None:
        from types import SimpleNamespace
        event = SimpleNamespace(name=KEY_NAMES.get(code, ""), scan_code=code) if code is not None else None
        with self._lock:
            cbs = list(self._release.values())
        for cb in cbs:
            try:
                cb(event)
            except Exception:
                log.exception("release callback failed")


_backend: Backend | None = None


def backend() -> Backend:
    global _backend
    if _backend is None:
        _backend = Backend()
    return _backend


_MOD_KEYSYMS = {"Control_L": 0x11, "Control_R": 0x11, "Alt_L": 0x12, "Alt_R": 0x12, "Option_L": 0x12,
                "Option_R": 0x12, "Shift_L": 0x10, "Shift_R": 0x10, "Meta_L": 0x5B, "Meta_R": 0x5B,
                "Super_L": 0x5B, "Super_R": 0x5B}


def tk_event_vk(event) -> int:
    """The Windows virtual-key code of a Tk key event on macOS, so the Settings hotkey editor (hotkeys.py)
    works unchanged. Tk on macOS puts the Mac key code in the top byte of `keycode`."""
    from .hotkeys import _VK_NAMES, VK_ESCAPE
    vk = _MOD_KEYSYMS.get(str(getattr(event, "keysym", "")))
    if vk is not None:
        return vk
    name = KEY_NAMES.get((int(event.keycode) >> 24) & 0xFF)
    if name == "esc":
        return VK_ESCAPE
    for code, n in _VK_NAMES.items():
        if n == name:
            return code
    return 0
