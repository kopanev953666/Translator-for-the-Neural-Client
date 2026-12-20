"""Markdown of a translated reply -> pieces the translation window draws (no Tk here, tested).

Supported, the way Claude writes: headings, **bold**, *italic*, ***both***, ~~strike~~, `code`, ``` code blocks,
[links](url), bulleted and numbered lists (nested by indentation), > quotes, tables, --- rules.

Items:
- ("text", text, tags, url) — tags: "b", "i", "s", "code", "h1".."h3", "codeblock", "quote", "li0".."li3", "link";
  url is set for link text;
- ("table", rows) — rows of cell texts (formatting marks removed), the first row is the header;
- ("hr",) — a horizontal rule;
- ("box", recap, ask, options) — Claude's next-step box (recap, question, answer buttons), see box_markdown;
- ("card", caption, title, rows) — a framed card inside the text: Claude's question with its answer options, or its
  task list; rows are (mark, title, note), see card_block.
"""

from __future__ import annotations

import re

FENCE = re.compile(r"^\s*(```|~~~)")
HEADING = re.compile(r"^\s{0,3}(#{1,6})\s+(.*)$")
RULE = re.compile(r"^\s{0,3}([-*_])(\s*\1){2,}\s*$")
QUOTE = re.compile(r"^\s{0,3}>\s?(.*)$")
LIST = re.compile(r"^(\s*)([-*+]|\d{1,3}[.)])\s+(.*)$")
TABLE_SEP = re.compile(r"^\s*\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)*\|?\s*$")
INLINE = re.compile(
    r"(?P<code>`[^`\n]+`)"
    r"|\[(?P<ltext>[^\]\n]+)\]\((?P<url><[^>\n]+>|[^)\s]+)\)"
    r"|\*\*\*(?P<bi>.+?)\*\*\*"
    r"|\*\*(?P<b>.+?)\*\*"
    r"|__(?P<b2>.+?)__"
    r"|~~(?P<s>.+?)~~"
    r"|(?<![\w*])\*(?P<i>[^\s*](?:.*?[^\s*])?)\*(?![\w*])"
)
BULLETS = ("•", "◦", "▪", "▪")
BOX_MARK = ":::"        # a line around Claude's next-step box; no letters: not read aloud, easy to drop when copying
CARD_MARK = "::::"      # a line around a framed card (question with options, task list)
# a row's mark: an answer to tick, an answer to choose, a task done / being done / not started
MARK_CHECK, MARK_RADIO, MARK_DONE, MARK_DOING, MARK_TODO = "☐", "○", "✓", "◐", "·"
MARKS = (MARK_CHECK, MARK_RADIO, MARK_DONE, MARK_DOING, MARK_TODO)


def _one_line(text: str) -> str:
    return " ".join((text or "").split())


def card_block(caption: str, title: str, rows: list[tuple[str, str, str]]) -> str:
    """A framed card as a block of Markdown, no blank lines inside (a paragraph for the translator):
    CARD_MARK, *caption*, **title**, "- mark **title** — note" rows, CARD_MARK."""
    lines = [CARD_MARK]
    if _one_line(caption):
        lines.append(f"*{_one_line(caption)}*")
    if _one_line(title):
        lines.append(f"**{_one_line(title)}**")
    for mark, t, note in rows:
        t, note = _one_line(t), _one_line(note)
        body = f"**{t}** — {note}" if t and note else t or note
        if body:
            lines.append(f"- {mark} {body}" if mark else f"- {body}")
    lines.append(CARD_MARK)
    return "\n".join(lines)


def is_card(block: str) -> bool:
    lines = block.strip().split("\n")
    return len(lines) >= 2 and lines[0].strip() == CARD_MARK and lines[-1].strip() == CARD_MARK


def card_row(line: str) -> tuple[str, str, str]:
    """"- ✓ **title** — note" -> (mark, title, note); the title keeps its inline Markdown."""
    s = line.strip()[2:].strip()
    mark = ""
    if s[:1] in MARKS and s[1:2] == " ":
        mark, s = s[0], s[2:].strip()
    if s.startswith("**"):
        end = s.find("**", 2)
        if end > 2:
            title, rest = s[2:end], s[end + 2:].strip()
            if rest.startswith("—") or rest.startswith("-"):
                rest = rest[1:].strip()
            return mark, title.strip(), rest
    return mark, s, ""


def parse_card(lines: list[str]) -> "Item":
    caption, title, rows = "", [], []
    for line in lines:
        s = line.strip()
        if not s:
            continue
        if s.startswith("- "):
            rows.append(card_row(s))
        elif s.startswith("**") and s.endswith("**") and len(s) > 4:
            title.append(s[2:-2].strip())
        elif s.startswith("*") and s.endswith("*") and len(s) > 2 and not caption and not title:
            caption = s[1:-1].strip()
        else:
            title.append(plain(s))
    return ("card", caption, " ".join(title), [(m, plain(t), plain(n)) for m, t, n in rows])


def box_markdown(recap: str, ask: str, options: list[str]) -> str:
    """Claude's next-step box as a block of the translation's Markdown: recap, **question**, "- option" lines."""
    parts = [recap.strip()] if recap.strip() else []
    if ask.strip():
        parts.append(f"**{ask.strip()}**")
    if options:
        parts.append("\n".join(f"- {o.strip()}" for o in options if o.strip()))
    return f"{BOX_MARK}\n" + "\n\n".join(parts) + f"\n{BOX_MARK}"


def parse_box(lines: list[str]) -> Item:
    recap, ask, options = [], "", []
    for line in lines:
        s = line.strip()
        if not s:
            continue
        if s.startswith("- "):
            options.append(plain(s[2:]))
        elif s.startswith("**") and s.endswith("**") and len(s) > 4:
            ask = s[2:-2].strip()
        else:
            recap.append(plain(s))
    return ("box", " ".join(recap), ask, options)


def without_box_marks(md: str) -> str:
    """The Markdown for copying: the box keeps its text, the marks around it go."""
    return "\n".join(line for line in md.replace("\r\n", "\n").split("\n")
                     if line.strip() not in (BOX_MARK, CARD_MARK))

Item = tuple


def inline(text: str, tags: tuple[str, ...] = (), url: str | None = None) -> list[Item]:
    """One line's inline formatting -> ("text", ...) items."""
    out: list[Item] = []
    pos = 0
    for m in INLINE.finditer(text):
        if m.start() > pos:
            out.append(("text", text[pos:m.start()], tags, url))
        g = m.groupdict()
        if g["code"]:
            out.append(("text", g["code"][1:-1], tags + ("code",), url))
        elif g["ltext"]:
            out += inline(g["ltext"], tags + ("link",), g["url"].strip("<>"))
        elif g["bi"]:
            out += inline(g["bi"], tags + ("b", "i"), url)
        elif g["b"] or g["b2"]:
            out += inline(g["b"] or g["b2"], tags + ("b",), url)
        elif g["s"]:
            out += inline(g["s"], tags + ("s",), url)
        elif g["i"]:
            out += inline(g["i"], tags + ("i",), url)
        pos = m.end()
    if pos < len(text):
        out.append(("text", text[pos:], tags, url))
    return out


def plain(text: str) -> str:
    """Cell text: formatting marks removed, link text kept."""
    return "".join(item[1] for item in inline(text))


def table_cells(line: str) -> list[str]:
    s = line.strip()
    if s.startswith("|"):
        s = s[1:]
    if s.endswith("|"):
        s = s[:-1]
    return [plain(c.strip()) for c in s.split("|")]


def render(md: str) -> list[Item]:
    lines = md.replace("\r\n", "\n").split("\n")
    out: list[Item] = []
    i, in_code, blank = 0, False, False

    def newline(tags=()):
        out.append(("text", "\n", tags, None))

    while i < len(lines):
        line = lines[i]
        if not in_code and line.strip() == CARD_MARK:
            end = next((j for j in range(i + 1, len(lines)) if lines[j].strip() == CARD_MARK), len(lines))
            out.append(parse_card(lines[i + 1:end]))
            i, blank = end + 1, False
            continue
        if not in_code and line.strip() == BOX_MARK:
            end = next((j for j in range(i + 1, len(lines)) if lines[j].strip() == BOX_MARK), len(lines))
            out.append(parse_box(lines[i + 1:end]))
            i, blank = end + 1, False
            continue
        if FENCE.match(line):
            in_code = not in_code
            i += 1
            continue
        if in_code:
            out.append(("text", line + "\n", ("codeblock",), None))
            i += 1
            continue
        if not line.strip():
            if not blank and out:
                newline()
            blank = True
            i += 1
            continue
        blank = False
        if line.lstrip().startswith("|") and i + 1 < len(lines) and TABLE_SEP.match(lines[i + 1]):
            rows = [table_cells(line)]
            i += 2
            while i < len(lines) and lines[i].lstrip().startswith("|"):
                rows.append(table_cells(lines[i]))
                i += 1
            width = max(len(r) for r in rows)
            out.append(("table", [r + [""] * (width - len(r)) for r in rows]))
            continue
        if RULE.match(line):
            out.append(("hr",))
            i += 1
            continue
        m = HEADING.match(line)
        if m:
            level = min(len(m.group(1)), 3)
            out += inline(m.group(2), (f"h{level}",))
            newline((f"h{level}",))
            i += 1
            continue
        m = QUOTE.match(line)
        if m:
            out += inline(m.group(1), ("quote",))
            newline(("quote",))
            i += 1
            continue
        m = LIST.match(line)
        if m:
            level = min(len(m.group(1).replace("\t", "    ")) // 2, 3)
            mark = m.group(2)
            bullet = BULLETS[level] if mark in "-*+" else mark
            tag = f"li{level}"
            out.append(("text", f"{bullet}\t", (tag,), None))
            out += inline(m.group(3), (tag,))
            newline((tag,))
            i += 1
            continue
        out += inline(line)
        newline()
        i += 1
    while out and out[-1][0] == "text" and out[-1][1] == "\n":
        out.pop()
    return out


def is_web_link(url: str) -> bool:
    """A link the translation window may open: an http(s) address with a host. A file path, file://, a custom
    scheme (which could start a program) is shown as text only."""
    from urllib.parse import urlsplit
    try:
        parts = urlsplit((url or "").strip())
    except ValueError:
        return False
    return parts.scheme.lower() in ("http", "https") and bool(parts.hostname)
