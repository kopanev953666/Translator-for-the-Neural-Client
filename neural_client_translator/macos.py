"""macOS system parts: the clipboard, finding and activating Claude, Cmd+V, the message box focus, windows that
do not take the focus, the single-instance lock, the Keychain. Imported only on macOS (pyobjc).

Everything that is Windows API elsewhere in the program has its macOS counterpart here, so the other modules
only branch on `sys.platform == "darwin"` and call into this module.
"""

from __future__ import annotations

import logging
import os
import subprocess
import time
from pathlib import Path

log = logging.getLogger(__name__)

CLAUDE_BUNDLES = ("com.anthropic.claudefordesktop", "com.anthropic.claude")
KEYCHAIN_SERVICE = "NeuralClientTranslator"
KEYCHAIN_MARK = "keychain:"           # the config file keeps only this mark; the key itself is in the Keychain
KVK_V = 9                             # virtual key code of V (layout-independent)


# ---------------------------------------------------------------- clipboard

def _pb():
    from AppKit import NSPasteboard
    return NSPasteboard.generalPasteboard()


def clipboard_seq() -> int:
    return int(_pb().changeCount())


def get_clipboard_text() -> str | None:
    s = _pb().stringForType_("public.utf8-plain-text")
    return str(s) if s is not None else None


def set_clipboard_text(text: str) -> bool:
    pb = _pb()
    pb.clearContents()
    return bool(pb.setString_forType_(text, "public.utf8-plain-text"))


MAX_TOTAL = 200 * 1024 * 1024


def save_all() -> list[list[tuple[str, bytes]]] | None:
    """Every item on the pasteboard with all its types (text, pictures, files…)."""
    try:
        items = []
        total = 0
        for item in _pb().pasteboardItems() or []:
            parts = []
            for t in item.types() or []:
                data = item.dataForType_(t)
                if data is None:
                    continue
                if total + int(data.length()) > MAX_TOTAL:     # checked before copying the bytes
                    log.warning("clipboard too large to save")
                    return None
                raw = bytes(data)
                total += len(raw)
                parts.append((str(t), raw))
            items.append(parts)
        return items
    except Exception:
        log.exception("clipboard not saved")
        return None


def restore_all(saved) -> bool:
    from AppKit import NSPasteboardItem
    from Foundation import NSData
    objs = []                       # prepared before the clipboard is emptied
    for parts in saved or []:
        it = NSPasteboardItem.alloc().init()
        for t, raw in parts:
            if not it.setData_forType_(NSData.dataWithBytes_length_(raw, len(raw)), t):
                log.warning("clipboard type not restored")
                return False
        objs.append(it)
    pb = _pb()
    pb.clearContents()
    return True if not objs else bool(pb.writeObjects_(objs))


# ---------------------------------------------------------------- Claude, activation, keys

def _claude_app():
    from AppKit import NSWorkspace
    for app in NSWorkspace.sharedWorkspace().runningApplications():
        if (app.bundleIdentifier() or "") in CLAUDE_BUNDLES and not app.isTerminated():
            return app
    return None


def claude_pid() -> int | None:
    app = _claude_app()
    return int(app.processIdentifier()) if app is not None else None


def frontmost_pid() -> int | None:
    from AppKit import NSWorkspace
    app = NSWorkspace.sharedWorkspace().frontmostApplication()
    return int(app.processIdentifier()) if app is not None else None


def activate(pid: int, timeout: float = 1.0) -> bool:
    """Bring the app to the front (unhide, raise its window). True when it is frontmost."""
    import ApplicationServices as AX
    from AppKit import NSRunningApplication
    app = NSRunningApplication.runningApplicationWithProcessIdentifier_(pid)
    if app is None:
        return False
    if app.isHidden():
        app.unhide()
    ax = AX.AXUIElementCreateApplication(pid)
    err, win = AX.AXUIElementCopyAttributeValue(ax, "AXMainWindow", None)
    if err == 0 and win is not None:
        err2, mini = AX.AXUIElementCopyAttributeValue(win, "AXMinimized", None)
        if err2 == 0 and mini:
            AX.AXUIElementSetAttributeValue(win, "AXMinimized", False)
    AX.AXUIElementSetAttributeValue(ax, "AXFrontmost", True)
    try:
        app.activateWithOptions_(1 << 1)     # NSApplicationActivateIgnoringOtherApps (still honoured as a hint)
    except Exception:
        pass
    if err == 0 and win is not None:
        AX.AXUIElementPerformAction(win, "AXRaise")
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if frontmost_pid() == pid:
            return True
        time.sleep(0.03)
    return frontmost_pid() == pid


def activate_self() -> None:
    """Make this program the active one (so its input bar gets the keyboard)."""
    try:
        from AppKit import NSApplication
        NSApplication.sharedApplication().activateIgnoringOtherApps_(True)
    except Exception:
        log.exception("not activated")


def modifiers_held() -> bool:
    import Quartz
    flags = Quartz.CGEventSourceFlagsState(Quartz.kCGEventSourceStateHIDSystemState)
    mask = (Quartz.kCGEventFlagMaskCommand | Quartz.kCGEventFlagMaskControl
            | Quartz.kCGEventFlagMaskAlternate | Quartz.kCGEventFlagMaskShift)
    return bool(flags & mask)


def wait_modifiers_released(limit: float = 2.0) -> bool:
    """Otherwise Claude would get Cmd+Shift+V while the hotkey is still held. False: still held after `limit`."""
    deadline = time.monotonic() + limit
    while modifiers_held():
        if time.monotonic() >= deadline:
            return False
        time.sleep(0.03)
    return True


def send_paste() -> None:
    """Cmd+V (paste only; never Enter)."""
    import Quartz
    src = Quartz.CGEventSourceCreate(Quartz.kCGEventSourceStateHIDSystemState)
    for down in (True, False):
        ev = Quartz.CGEventCreateKeyboardEvent(src, KVK_V, down)
        Quartz.CGEventSetFlags(ev, Quartz.kCGEventFlagMaskCommand)
        Quartz.CGEventPost(Quartz.kCGHIDEventTap, ev)
        time.sleep(0.01)


def focus_prompt(pid: int) -> str:
    """Put the focus into the open session's message box (the ProseMirror editor). Returns what was done."""
    import ApplicationServices as AX
    from . import mac_uia
    root = mac_uia.Automation.ElementFromHandle(pid)
    edits = root.FindAll(4, mac_uia.Automation.CreatePropertyCondition(mac_uia.CONTROL_TYPE_PROPERTY, mac_uia.EDIT))
    boxes = [edits.GetElement(i) for i in range(edits.Length)
             if "ProseMirror" in edits.GetElement(i).CurrentClassName]
    if not boxes:
        total = root.FindAll(4, mac_uia.Automation.CreateTrueCondition()).Length
        return "not found" if total >= 40 else "unavailable"     # only the frame: the page is unknown
    from .prompt_focus import in_composer
    walker = mac_uia.Automation.ControlViewWalker
    boxes = [b for b in boxes if in_composer(walker, b)] or boxes     # not a document open beside the chat
    err = AX.AXUIElementSetAttributeValue(boxes[-1].ref, "AXFocused", True)
    return "focused" if err == 0 else f"error {err}"


# ---------------------------------------------------------------- Tk windows

def make_no_activate(win) -> None:
    """A floating window that never takes the focus from Claude (an NSPanel-like Tk window)."""
    try:
        win.tk.call("::tk::unsupported::MacWindowStyle", "style", win._w, "help", "noActivates")
    except Exception:
        log.exception("window style not set")


_quiet = False
_quiet_ready = False


def show_quietly(win) -> None:
    """Show a hidden Tk window and leave the active program as it is. Tk makes its own program the active one
    whenever it shows a window (also a "noActivates" one): that single request is ignored meanwhile."""
    global _quiet, _quiet_ready
    if not _quiet_ready:
        try:
            import objc
            from AppKit import NSApplication
            cls = type(NSApplication.sharedApplication())        # Tk's own TKApplication

            def activateIgnoringOtherApps_(self, flag):          # noqa: N802 — the Objective-C name
                if not _quiet:
                    objc.super(cls, self).activateIgnoringOtherApps_(flag)

            objc.classAddMethods(cls, [objc.selector(activateIgnoringOtherApps_, signature=b"v@:Z",
                                                     selector=b"activateIgnoringOtherApps:")])
        except Exception:
            log.exception("windows will take the focus when shown")
        _quiet_ready = True
    _quiet = True
    try:
        win.deiconify()
        win.update_idletasks()
    finally:
        _quiet = False


KEY_WINDOW_TITLE = "NeuralClientTranslator input"   # the one borderless Tk window that may take the keyboard
_key_patch = False


def allow_keyboard(win) -> None:
    """Tk's borderless windows refuse the keyboard on macOS (canBecomeKeyWindow = NO). The input bar needs it:
    Tk's window class answers YES for the window titled KEY_WINDOW_TITLE (the title is never shown)."""
    global _key_patch
    win.title(KEY_WINDOW_TITLE)
    if _key_patch:
        return
    try:
        import objc
        tk_window = objc.lookUpClass("TKWindow")

        class TKWindow(objc.Category(tk_window)):     # noqa: N801 — pyobjc wants the class's own name
            def canBecomeKeyWindow(self):
                if str(self.title() or "") == KEY_WINDOW_TITLE:
                    return True
                return bool(self.styleMask() & 1)          # titled windows (Settings) as before

        _key_patch = True
    except Exception:
        log.exception("keyboard for the input bar not allowed")


def round_corners(radius: float, title: str = KEY_WINDOW_TITLE) -> None:
    """Tk on macOS has no colour key for see-through corners (and draws no pictures in a transparent window):
    the window's own view is clipped to a rounded rectangle instead — smooth corners, the desktop shows through."""
    try:
        import AppKit
        for nw in AppKit.NSApp.windows():
            if str(nw.title() or "") != title:
                continue
            nw.setOpaque_(False)
            nw.setBackgroundColor_(AppKit.NSColor.clearColor())
            view = nw.contentView()
            view.setWantsLayer_(True)
            view.layer().setCornerRadius_(float(radius))
            view.layer().setMasksToBounds_(True)
            nw.invalidateShadow()
    except Exception:
        log.exception("rounded corners not set")


def work_area(root) -> tuple[int, int, int, int]:
    """The screen without the menu bar and the Dock, in Tk coordinates (top-left origin)."""
    try:
        from AppKit import NSScreen
        scr = NSScreen.mainScreen()
        full, vis = scr.frame(), scr.visibleFrame()
        top = int(full.size.height - (vis.origin.y + vis.size.height))
        return (int(vis.origin.x), top, int(vis.origin.x + vis.size.width), int(top + vis.size.height))
    except Exception:
        return 0, 25, root.winfo_screenwidth(), root.winfo_screenheight() - 80


def hide_dock_icon() -> None:
    """A menu-bar app: no Dock icon, no app menu (as a tray program on Windows)."""
    try:
        from AppKit import NSApplication
        NSApplication.sharedApplication().setActivationPolicy_(1)    # NSApplicationActivationPolicyAccessory
    except Exception:
        log.exception("activation policy not set")


# ---------------------------------------------------------------- single instance, restart, message box

_lock_fd: int | None = None


def single_instance(app_dir: Path) -> bool:
    global _lock_fd
    import fcntl
    app_dir.mkdir(parents=True, exist_ok=True)
    fd = os.open(str(app_dir / "instance.lock"), os.O_RDWR | os.O_CREAT, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        os.close(fd)
        return False
    _lock_fd = fd
    return True


def release_instance() -> None:
    global _lock_fd
    if _lock_fd is not None:
        try:
            os.close(_lock_fd)
        finally:
            _lock_fd = None


def message_box(text: str, title: str) -> None:
    script = 'display dialog (item 1 of argv) with title (item 2 of argv) buttons {"OK"} default button 1'
    try:
        subprocess.run(["osascript", "-e", f"on run argv\n{script}\nend run", text, title], timeout=600)
    except Exception:
        log.exception("message box failed")


# ---------------------------------------------------------------- Keychain

def keychain_set(account: str, secret: str) -> bool:
    """Store the secret in the login Keychain. It goes to `security` through stdin, never on a command line."""
    if any(c in secret for c in "\"\\\n\r"):
        log.warning("keychain: unsupported characters in the secret")
        return False
    cmd = f'add-generic-password -U -s {KEYCHAIN_SERVICE} -a {account} -w "{secret}"\n'
    try:
        r = subprocess.run(["/usr/bin/security", "-i"], input=cmd, text=True, capture_output=True, timeout=20)
        return r.returncode == 0 and "error" not in (r.stderr or "").lower()
    except Exception:
        log.exception("keychain: not saved")
        return False


def keychain_get(account: str) -> str:
    try:
        r = subprocess.run(["/usr/bin/security", "find-generic-password", "-s", KEYCHAIN_SERVICE,
                            "-a", account, "-w"], capture_output=True, text=True, timeout=20)
        return r.stdout.rstrip("\n") if r.returncode == 0 else ""
    except Exception:
        return ""
