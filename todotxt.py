"""Reading todo.txt files, by the format's rules (https://github.com/todotxt/todo.txt).

One line is one task. A done task starts with "x ", then may have its completion date and its creation date. An
open task may start with a priority, "(A) " to "(Z) ", then its creation date. The rest is the description, in
which +project and @context words and key:value tags may appear anywhere.
"""
from __future__ import annotations

import datetime as dt
import re
from dataclasses import dataclass, field

MAX_LINE_CHARS = 10_000  # longer lines are cut; a task is one line

_DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
_PRIORITY = re.compile(r"\(([A-Z])\) ")
_TAG = re.compile(r"([^\s:]+):(\S+)")
_TIME = re.compile(r"[0-9]{1,2}:[0-9]{2}(:[0-9]{2})?([aApP][mM])?[^\w:]*")  # 12:30, is a time, not a tag
_LINE = re.compile(r"\r\n|\n|\r")  # not str.splitlines, which also splits at form feeds and U+2028


@dataclass
class Task:
    line: int
    done: bool = False
    priority: str = ""  # A to Z, or ""
    completed: dt.date | None = None
    created: dt.date | None = None
    description: str = ""
    projects: list[str] = field(default_factory=list)
    contexts: list[str] = field(default_factory=list)
    tags: dict[str, list[str]] = field(default_factory=dict)

    def tag_date(self, key: str) -> dt.date | None:
        """The date of a tag such as due:2026-12-24, if it is one."""
        values = self.tags.get(key)
        return to_date(values[0]) if values else None


def to_date(text: str) -> dt.date | None:
    if not _DATE.fullmatch(text):
        return None
    try:
        return dt.date.fromisoformat(text)
    except ValueError:
        return None


def _take_date(rest: str) -> tuple[dt.date | None, str]:
    """A date at the start of *rest*, followed by a space or the end of the line, and what follows it."""
    day = to_date(rest[:10]) if rest[10:11] in ("", " ") else None
    return (day, rest[11:]) if day else (None, rest)


def decode(data: bytes) -> tuple[str, str]:
    """The text of a file, and the encoding it was read in: UTF-8 if it is valid, else Windows-1252."""
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        return data.decode("utf-16", "replace"), "utf-16"
    if data.startswith(b"\xef\xbb\xbf"):
        data = data[3:]
    try:
        return data.decode("utf-8"), "utf-8"
    except UnicodeDecodeError:
        return data.decode("cp1252", "replace"), "windows-1252"


def parse_line(text: str, number: int) -> Task | None:
    """The task on one line; None for a blank line."""
    if not text.strip():
        return None
    task = Task(number)
    rest = text[:MAX_LINE_CHARS].rstrip()
    if rest.startswith("x "):
        task.done, rest = True, rest[2:]
    if found := _PRIORITY.match(rest):  # "x (A) pay water bill" keeps its priority too
        task.priority, rest = found.group(1), rest[4:]
    if task.done:  # the first date is when it was done, the second when it was created
        task.completed, rest = _take_date(rest)
    task.created, rest = _take_date(rest)
    task.description = rest.strip()
    for word in rest.split():
        if word[0] == "+" and len(word) > 1:
            task.projects.append(word[1:])
        elif word[0] == "@" and len(word) > 1:
            task.contexts.append(word[1:])
        elif (tag := _TAG.fullmatch(word)) and not tag.group(2).startswith("//") and not _TIME.fullmatch(word):
            task.tags.setdefault(tag.group(1), []).append(tag.group(2))
    if task.done and not task.priority and re.fullmatch(r"[A-Z]", (task.tags.get("pri") or [""])[0]):
        task.priority = task.tags["pri"][0]  # clients keep a done task's priority as pri:A
    return task


def parse(text: str) -> list[Task]:
    return [task for number, line in enumerate(_LINE.split(text), 1) if (task := parse_line(line, number))]
