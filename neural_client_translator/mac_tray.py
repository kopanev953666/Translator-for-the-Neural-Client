"""macOS: the menu-bar icon, with the small part of the pystray interface the app uses (Icon, Menu, MenuItem).

pystray on macOS runs its own Cocoa loop on the main thread, which Tk already owns; this icon lives in Tk's
loop instead (NSStatusItem). Its menu actions run on the main thread. Imported only on macOS (pyobjc).
"""

from __future__ import annotations

import io
import logging

import objc
from AppKit import NSImage, NSMenu, NSMenuItem, NSStatusBar, NSVariableStatusItemLength
from Foundation import NSData, NSObject

log = logging.getLogger(__name__)


class MenuItem:
    def __init__(self, text, action, default: bool = False):
        self.text, self.action, self.default = text, action, default

    def title(self) -> str:
        return str(self.text(self) if callable(self.text) else self.text)


class Menu:
    SEPARATOR = object()

    def __init__(self, *items):
        self.items = items


class _Target(NSObject):
    def initWithIcon_(self, icon):
        self = objc.super(_Target, self).init()
        if self is None:
            return None
        self.icon = icon
        return self

    def act_(self, sender):
        item = self.icon._by_tag.get(int(sender.tag()))
        if item is None:
            return
        try:
            item.action(self.icon, item)
        except Exception:
            log.exception("menu action failed")

    def menuWillOpen_(self, _menu):
        self.icon.update_menu()


def _nsimage(img, points: int = 18):
    buf = io.BytesIO()
    img.convert("RGBA").resize((points * 2, points * 2)).save(buf, format="PNG")
    raw = buf.getvalue()
    ns = NSImage.alloc().initWithData_(NSData.dataWithBytes_length_(raw, len(raw)))
    ns.setSize_((points, points))
    return ns


class Icon:
    def __init__(self, name, icon, title, menu: Menu):
        self.name = name
        self._icon = icon
        self._title = title
        self.menu = menu
        self._item = None
        self._ns_menu = None
        self._target = None
        self._by_tag: dict[int, MenuItem] = {}

    # pystray properties the app sets
    @property
    def icon(self):
        return self._icon

    @icon.setter
    def icon(self, img):
        self._icon = img
        if self._item is not None:
            self._item.button().setImage_(_nsimage(img))

    @property
    def title(self):
        return self._title

    @title.setter
    def title(self, text):
        self._title = text
        if self._item is not None:
            self._item.button().setToolTip_(text)

    def run_detached(self) -> None:
        """Create the icon (main thread: called from the Tk thread)."""
        self._item = NSStatusBar.systemStatusBar().statusItemWithLength_(NSVariableStatusItemLength)
        self._target = _Target.alloc().initWithIcon_(self)
        self._ns_menu = NSMenu.alloc().init()
        self._ns_menu.setAutoenablesItems_(False)
        self._ns_menu.setDelegate_(self._target)
        tag = 0
        for it in self.menu.items:
            if it is Menu.SEPARATOR:
                self._ns_menu.addItem_(NSMenuItem.separatorItem())
                continue
            tag += 1
            ni = NSMenuItem.alloc().initWithTitle_action_keyEquivalent_(it.title(), "act:", "")
            ni.setTarget_(self._target)
            ni.setTag_(tag)
            self._by_tag[tag] = it
            self._ns_menu.addItem_(ni)
        self._item.setMenu_(self._ns_menu)
        self.icon = self._icon
        self.title = self._title

    def update_menu(self) -> None:
        if self._ns_menu is None:
            return
        for ni in self._ns_menu.itemArray():
            it = self._by_tag.get(int(ni.tag()))
            if it is not None and not ni.isSeparatorItem():
                try:
                    ni.setTitle_(it.title())
                except Exception:
                    pass

    def stop(self) -> None:
        if self._item is not None:
            NSStatusBar.systemStatusBar().removeStatusItem_(self._item)
            self._item = None
