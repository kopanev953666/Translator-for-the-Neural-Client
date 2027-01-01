"""macOS: the parts of Windows UI Automation that reply_reader uses, made from the macOS Accessibility API.

Claude Desktop is Chromium on both systems, so its window tree has the same shape. Each Accessibility element
is wrapped to answer the UIA names reply_reader reads (CurrentControlType, CurrentAriaRole, CurrentName,
CurrentClassName, FindAll, the Invoke pattern), so its rules stay the same on both systems.
Imported only on macOS (pyobjc).
"""

from __future__ import annotations

import logging

import ApplicationServices as AX
from CoreFoundation import CFEqual

log = logging.getLogger(__name__)

# UIA control types (values as in reply_reader)
GROUP, TOOLBAR, BUTTON, EDIT, CHECKBOX, RADIO, STATUS, LISTITEM = 50026, 50021, 50000, 50004, 50002, 50013, 50017, 50007
TEXT, LIST, HYPERLINK, TABLE, WINDOW, DOCUMENT, PANE = 50020, 50008, 50005, 50036, 50032, 50030, 50033
CONTROL_TYPE_PROPERTY = 30003
INVOKE_PATTERN, SCROLL_PATTERN = 10000, 10004
FULL_DESCRIPTION = 30159

_ATTRS = ["AXRole", "AXSubrole", "AXTitle", "AXDescription", "AXValue", "AXDOMClassList", "AXHelp"]

_ROLES = {   # AXRole -> (UIA control type, ARIA role)
    "AXButton": (BUTTON, "button"),
    "AXPopUpButton": (BUTTON, "button"),
    "AXMenuButton": (BUTTON, "button"),
    "AXRadioButton": (RADIO, "radio"),
    "AXToolbar": (TOOLBAR, "toolbar"),
    "AXTextArea": (EDIT, "textbox"),
    "AXTextField": (EDIT, "textbox"),
    "AXStaticText": (TEXT, "description"),
    "AXHeading": (TEXT, "heading"),
    "AXList": (LIST, "list"),
    "AXLink": (HYPERLINK, "link"),
    "AXTable": (TABLE, "table"),
    "AXRow": (GROUP, "row"),
    "AXCell": (GROUP, "cell"),
    "AXWindow": (WINDOW, ""),
    "AXWebArea": (DOCUMENT, ""),
    "AXScrollArea": (PANE, ""),
}
_WORD_STYLES = ("AXStrongStyleGroup", "AXEmphasisStyleGroup", "AXDeleteStyleGroup", "AXInsertStyleGroup")
_SUBROLES = {
    "AXDocumentArticle": (GROUP, "article"),
    "AXApplicationStatus": (STATUS, "status"),
    "AXCodeStyleGroup": (GROUP, "code"),
    "AXToggleButton": (BUTTON, "button"),
}


class _Cond:
    def __init__(self, kind, *args):
        self.kind, self.args = kind, args

    def match(self, el) -> bool:
        if self.kind == "eq":
            prop, value = self.args
            return prop == CONTROL_TYPE_PROPERTY and el.CurrentControlType == value
        if self.kind == "or":
            return any(c.match(el) for c in self.args)
        return True


class _Found:
    def __init__(self, items):
        self._items = items
        self.Length = len(items)

    def GetElement(self, i):
        return self._items[i]


class _Invoke:
    def __init__(self, el):
        self._el = el

    def QueryInterface(self, _iface):
        return self

    def Invoke(self):
        err = AX.AXUIElementPerformAction(self._el.ref, "AXPress")
        if err:
            raise OSError(f"AXPress failed: {err}")


class Element:
    """One Accessibility element with the UIA property names reply_reader uses."""

    __slots__ = ("ref", "_a", "_kids", "_parent")

    def __init__(self, ref, parent: "Element | None" = None):
        self.ref = ref
        self._a: dict | None = None
        self._kids: list | None = None
        self._parent = parent

    def _attrs(self) -> dict:
        if self._a is None:
            err, vals = AX.AXUIElementCopyMultipleAttributeValues(self.ref, _ATTRS, 0, None)
            a = {}
            if err == 0 and vals:
                for k, v in zip(_ATTRS, vals):
                    # missing attributes come back as AXValue error objects
                    if v is not None and type(v).__name__ not in ("AXValueRef", "__NSCFType"):
                        a[k] = v
            self._a = a
        return self._a

    def _get(self, name):
        return self._attrs().get(name)

    @property
    def role(self) -> str:
        return str(self._get("AXRole") or "")

    @property
    def subrole(self) -> str:
        return str(self._get("AXSubrole") or "")

    def _kind(self) -> tuple[int, str]:
        sub = _SUBROLES.get(self.subrole)
        if sub:
            return sub
        if self.role == "AXCheckBox":
            return CHECKBOX, "checkbox"
        if self.role == "AXGroup" and self.subrole == "AXApplicationGroup" and (
                self._is_message_list() or self._holds_articles()):
            return GROUP, "feed"
        if self.role == "AXGroup" and "group/answer" in self.CurrentClassName.split():
            return LISTITEM, "listitem"      # an answer of a question card: on macOS a plain group in the list
        return _ROLES.get(self.role, (GROUP, ""))

    def _holds_articles(self) -> bool:
        return any(k.subrole == "AXDocumentArticle" for k in self.children())

    def _is_message_list(self) -> bool:
        """The feed by its place, for when no message is loaded with its number (a long turn): a named group
        without classes in the session's group ("isolate"). Its own role is told only in Claude's language."""
        if self.CurrentClassName or not self.CurrentName:
            return False
        p = self.parent()
        for _ in range(4):
            if p is None:
                return False
            if p.subrole == "AXApplicationGroup":
                return "isolate" in p.CurrentClassName.split()
            p = p.parent()
        return False

    @property
    def CurrentControlType(self) -> int:
        return self._kind()[0]

    @property
    def CurrentAriaRole(self) -> str:
        return self._kind()[1]

    @property
    def CurrentName(self) -> str:
        if self.role == "AXStaticText":
            v = self._get("AXValue")
            return str(v) if v is not None else ""
        t = self._get("AXTitle") or self._get("AXDescription") or ""
        return str(t)

    @property
    def CurrentClassName(self) -> str:
        cl = self._get("AXDOMClassList")
        return " ".join(str(c) for c in cl) if cl else ""

    @property
    def CurrentIsOffscreen(self) -> bool:
        return False

    def GetCurrentPropertyValue(self, prop):
        if prop == FULL_DESCRIPTION:
            return str(self._get("AXHelp") or "")
        return None

    def GetCurrentPattern(self, pattern):
        if pattern == INVOKE_PATTERN:
            return _Invoke(self)
        return None          # scrolling: not on macOS yet (the conversation is read as drawn)

    # --- tree ---
    def refresh(self) -> None:
        """Forget what was read, so the next look sees the window as it is now."""
        self._a = self._kids = None

    def _raw_children(self) -> list["Element"]:
        err, kids = AX.AXUIElementCopyAttributeValue(self.ref, "AXChildren", None)
        return [Element(k, self) for k in (kids or [])] if err == 0 else []

    def children(self) -> list["Element"]:
        """Children as UIA's control view shows them. The feed's messages sit in one more plain group on macOS
        (no name, class or role), and the answer buttons under the last reply in another: both are skipped, so
        the feed's children are the messages and the next-step box, as on Windows."""
        if self._kids is None:
            kids = self._raw_children()
            if self.role == "AXGroup" and self.subrole == "AXApplicationGroup":
                flat, messages = [], self._is_message_list()
                for k in kids:
                    if messages and k._is_plain_wrapper():       # around everything, whatever is loaded in it
                        flat += [e for x in k._raw_children() for e in x._unwrapped()]
                    else:
                        flat += k._unwrapped()
                kids = [e for k in flat for e in k._message_parts()] if messages else flat
            elif self.subrole == "AXDocumentArticle":
                kids = [e for k in kids for e in (k._row_parts() if k._is_message_row() else [k])]
            elif self._is_next_step_box():
                kids = [k._as_text() for k in kids]
            self._kids = [e for k in kids for e in k._bare_words()]
        return self._kids

    def _unwrapped(self) -> list["Element"]:
        """What a feed child stands for: itself, or the contents of a wrapper macOS adds."""
        if not self._is_plain_wrapper():
            return [self]
        kids = self._raw_children()
        if any(k.subrole == "AXDocumentArticle" or k._is_next_step_box() for k in kids):
            return [e for k in kids for e in k._unwrapped()]
        return [self]

    def _is_message_row(self) -> bool:
        return self.role == "AXGroup" and "group/message-row" in self.CurrentClassName.split()

    def _message_parts(self) -> list["Element"]:
        """A part of Claude's message in the feed: on macOS two groups deeper ("relative" > message row)."""
        if self.role == "AXGroup" and not self.subrole and self.CurrentClassName.split() == ["relative"]:
            rows = self._raw_children()
            if len(rows) == 1 and rows[0]._is_message_row():
                return rows[0]._row_parts()
        return [self]

    def _row_parts(self) -> list["Element"]:
        """The paragraphs, lists and tool rows of a message row. A hidden empty group after each paragraph keeps
        it apart from the next one (on Windows the texts lie side by side)."""
        out = []
        for k in self._raw_children():
            text = k._paragraph()
            out += [k] if text is None else [text, _made(self, {"AXRole": "AXGroup", "AXDOMClassList": ["sr-only"]})]
        return out

    def _paragraph(self) -> "Element | None":
        """A group of nothing but running text as one text, inline code in `marks`; None for anything else."""
        if not self._is_plain_wrapper():
            return None
        words = []

        def read(el) -> bool:
            for k in el._raw_children():
                if k.role == "AXStaticText":
                    words.append(k.CurrentName)
                elif k.subrole == "AXCodeStyleGroup":
                    code = "".join(t.CurrentName for t in k._raw_children())
                    if not code or "\n" in code:
                        return False
                    words.append(f"`{code}`")
                elif k.role == "AXButton" and "inline" in k.CurrentClassName.split():    # a clickable file name
                    words.append(k.CurrentName)
                elif k.subrole in _WORD_STYLES or k.role == "AXLink":
                    if not read(k):
                        return False
                else:
                    return False
            return True

        if not read(self) or not "".join(words).strip():
            return None
        return _made(self, {"AXRole": "AXStaticText", "AXValue": "".join(words)})

    def _bare_words(self) -> list["Element"]:
        """Bold, italic and struck-out words are a group of their own on macOS: only the words, as on Windows,
        so that they stay in their sentence."""
        if self.subrole not in _WORD_STYLES:
            return [self]
        return [e for k in self._raw_children() for e in k._bare_words()]

    def _is_next_step_box(self) -> bool:
        """The box under Claude's last reply: a "contents" group with a group of answer buttons in it."""
        return self.role == "AXGroup" and self.CurrentClassName.split() == ["contents"] and any(
            k.role == "AXGroup" and any(b.role == "AXButton" for b in k._raw_children())
            for k in self._raw_children())

    def _as_text(self) -> "Element":
        """A paragraph of the next-step box is a group around its text on macOS: shown as one text, as on Windows.
        Groups with buttons and texts for the screen reader stay as they are."""
        if self.role != "AXGroup" or self.subrole or "sr-only" in self.CurrentClassName.split():
            return self
        words, todo = [], self._raw_children()
        while todo:
            el = todo.pop(0)
            if el.role == "AXButton":
                return self
            if el.role == "AXStaticText":
                words.append(el.CurrentName)
            else:
                todo[:0] = el._raw_children()
        if not "".join(words).strip():
            return self
        return _made(self, {"AXRole": "AXStaticText", "AXValue": "".join(words)})

    def _is_plain_wrapper(self) -> bool:
        return self.role == "AXGroup" and not self.subrole and not self.CurrentName and not self.CurrentClassName

    def parent(self) -> "Element | None":
        if self._parent is not None:
            return self._parent
        err, p = AX.AXUIElementCopyAttributeValue(self.ref, "AXParent", None)
        return Element(p) if err == 0 and p is not None else None

    def FindAll(self, _scope, cond: _Cond) -> _Found:
        out = []

        def walk(el, depth):
            if depth > 60:
                return
            for k in el.children():
                if cond.match(k):
                    out.append(k)
                walk(k, depth + 1)

        walk(self, 0)
        return _Found(out)

    def __bool__(self):
        return True


class _Walker:
    @staticmethod
    def GetParentElement(el):
        return el.parent()


def _made(el: Element, attrs: dict) -> Element:
    """An element shown in place of `el`, with these attributes and without children."""
    new = Element(el.ref, el._parent)
    new._a, new._kids = attrs, []
    return new


class Automation:
    """The IUIAutomation methods reply_reader calls."""

    ControlViewWalker = _Walker()

    @staticmethod
    def CreatePropertyCondition(prop, value):
        return _Cond("eq", prop, value)

    @staticmethod
    def CreateTrueCondition():
        return _Cond("true")

    @staticmethod
    def CreateOrCondition(a, b):
        return _Cond("or", a, b)

    @staticmethod
    def CompareElements(a, b) -> bool:
        return bool(CFEqual(a.ref, b.ref))

    @staticmethod
    def ElementFromHandle(pid: int):
        """The Claude window to read: its focused (or main, or first) window."""
        app = AX.AXUIElementCreateApplication(int(pid))
        enable_tree(app)
        for attr in ("AXFocusedWindow", "AXMainWindow"):
            err, w = AX.AXUIElementCopyAttributeValue(app, attr, None)
            if err == 0 and w is not None:
                return Element(w)
        err, wins = AX.AXUIElementCopyAttributeValue(app, "AXWindows", None)
        if err == 0 and wins:
            return Element(wins[0])
        return Element(app)


class Patterns:
    """Stand-in for comtypes.gen.UIAutomationClient (only the interface names are used)."""
    IUIAutomationInvokePattern = object()
    IUIAutomationScrollPattern = object()


_enabled: set[int] = set()


def enable_tree(app_ref) -> None:
    """Chromium builds its full Accessibility tree only when asked (as for VoiceOver)."""
    try:
        err, pid = AX.AXUIElementGetPid(app_ref, None)
    except Exception:
        pid = None
    if pid in _enabled:
        return
    AX.AXUIElementSetAttributeValue(app_ref, "AXManualAccessibility", True)
    if pid is not None:
        _enabled.add(pid)
        import time
        time.sleep(0.5)      # the first time: let Chromium build the tree


def is_trusted(prompt: bool = False) -> bool:
    """The Accessibility permission (System Settings › Privacy & Security › Accessibility)."""
    if prompt:
        return bool(AX.AXIsProcessTrustedWithOptions({"AXTrustedCheckOptionPrompt": True}))
    return bool(AX.AXIsProcessTrusted())
