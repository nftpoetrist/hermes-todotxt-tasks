"""What the tools answer: listing tasks, and an overview of projects, contexts and due dates."""
from __future__ import annotations

import datetime as dt
import json
import os
import time as clock
import unicodedata
from collections import Counter
from collections.abc import Iterator
from pathlib import Path
from typing import Any

from . import todotxt
from .todotxt import Task

MAX_FILES = 200
WALK_BUDGET = 20_000
MAX_FILE_BYTES = 64 * 1024 * 1024
MAX_CALL_BYTES = 256 * 1024 * 1024  # of all files one call reads
MAX_SECONDS = 60  # for reading the files in one call
MAX_VALUE = 2_000  # characters of one description in a result
MAX_NAMES = 200  # projects and contexts listed in an overview
MAX_RESULT = 120_000  # characters of one answer
STATUSES = ("open", "done", "all")


class SettingsError(ValueError):
    """The plugin settings are unusable."""


class LookupFailed(ValueError):
    """A file asked for does not exist."""


def today() -> dt.date:
    return dt.date.today()


def configured_paths(value: Any) -> list[Path]:
    if value in (None, ""):
        return []
    if isinstance(value, str):
        value = [value]
    if not isinstance(value, list) or not all(isinstance(p, str) and p.strip() for p in value):
        raise SettingsError("settings.paths must be a list of todo.txt files or folders holding them")
    return [Path(p.strip()).expanduser() for p in value]


def is_todo_file(name: str) -> bool:
    """In a folder: todo.txt, done.txt, and lists named like someday.todo.txt."""
    lower = name.lower()
    return lower in ("todo.txt", "done.txt") or lower.endswith(".todo.txt")


def discover(paths: list[Path], problems: list[str]) -> dict[str, Path]:
    """The files under *paths* by the name the tools use: the file name; its folder's name too when it repeats
    (work/todo.txt), then a number."""
    found: dict[str, Path] = {}
    seen: set[str] = set()
    for root in paths:
        if root.is_file():
            files: Iterator[Path] = iter([root])  # a file named in the settings is used whatever its name
        elif root.is_dir():
            files = _walk(root, problems)
        else:
            problems.append(f"{root}: no such file or folder")
            continue
        for path in files:
            real = os.path.realpath(path)
            if real in seen:
                continue
            seen.add(real)
            if len(found) >= MAX_FILES:
                problems.append(f"only the first {MAX_FILES} files are used")
                return found
            name, number = path.name, 2
            if name in found:
                name = f"{path.parent.name}/{path.name}"
            while name in found:
                name, number = f"{path.parent.name}/{path.stem} ({number}){path.suffix}", number + 1
            found[name] = path
    return found


def _walk(root: Path, problems: list[str]) -> Iterator[Path]:
    looked = 0
    for folder, names, files in os.walk(root, onerror=lambda exc: problems.append(str(exc))):
        looked += 1
        if looked > WALK_BUDGET:
            problems.append(f"{root}: stopped looking after {WALK_BUDGET} folders")
            return
        names[:] = sorted(n for n in names if not n.startswith("."))
        for name in sorted(files):
            path = Path(folder, name)
            if is_todo_file(name) and not name.startswith(".") and not path.is_symlink():
                yield path


def fold(text: str) -> str:
    """For comparing: case and accents ignored, so that cafe finds café."""
    decomposed = unicodedata.normalize("NFKD", text.casefold())
    return "".join(char for char in decomposed if not unicodedata.combining(char))


class TodoFiles:
    """The configured files for one call."""

    def __init__(self, paths: list[Path], wanted: str | None):
        self.problems: list[str] = []
        self.files_read: list[dict[str, Any]] = []
        self.files = discover(paths, self.problems)
        if wanted is not None:
            if wanted not in self.files:
                raise LookupFailed(f"no configured file is named {wanted!r}; the files are: "
                                   + (", ".join(list(self.files)[:20]) or "none"))
            self.files = {wanted: self.files[wanted]}

    def tasks(self) -> list[tuple[str, Task]]:
        left = MAX_CALL_BYTES
        end = clock.monotonic() + MAX_SECONDS
        found: list[tuple[str, Task]] = []
        for file, path in self.files.items():
            if clock.monotonic() > end:
                self.problems.append(f"{file} and the files after it were not read: more than {MAX_SECONDS} s")
                break
            try:
                size = path.stat().st_size
                if size > MAX_FILE_BYTES:
                    self.problems.append(f"{file}: larger than {MAX_FILE_BYTES // 2**20} MB, not read")
                    continue
                left -= size
                if left < 0:
                    self.problems.append(f"{file} and the files after it were not read: more than "
                                         f"{MAX_CALL_BYTES // 2**20} MB in all; pass file")
                    break
                with open(path, "rb") as handle:
                    data = handle.read(MAX_FILE_BYTES + 1)
            except OSError as exc:
                self.problems.append(f"{file}: {exc.strerror or exc}")
                continue
            content, encoding = todotxt.decode(data)
            tasks = todotxt.parse(content)
            row: dict[str, Any] = {"file": file, "open": sum(not t.done for t in tasks),
                                   "done": sum(t.done for t in tasks)}
            if encoding != "utf-8":
                row["read_as"] = encoding
            self.files_read.append(row)
            found.extend((file, task) for task in tasks)
        return found

    def finish(self, out: dict[str, Any]) -> dict[str, Any]:
        out = {"files": self.files_read, **out}
        if self.problems:
            out["problems"] = self.problems[:50]
        for most in (100, 50, 20, 10, 5, 2):
            if len(json.dumps(out, ensure_ascii=False)) <= MAX_RESULT:
                break
            out = _shorten(out, most)
            out["shortened"] = f"too long: only the first {most} entries of each list, and long texts are cut"
        return out


def _shorten(value: Any, most: int) -> Any:
    if isinstance(value, dict):
        return {key: _shorten(item, most) for key, item in list(value.items())[:most]}
    if isinstance(value, list):
        return [_shorten(item, most) for item in value[:most]]
    return value[:most * 10] + "…" if isinstance(value, str) and len(value) > most * 10 else value


# --- Which tasks -----------------------------------------------------------------------------------------

def hidden(task: Task, day: dt.date) -> bool:
    """Hidden by the conventions of Simpletask and topydo: h:1, or a threshold date (t:) still to come."""
    threshold = task.tag_date("t")
    return "1" in task.tags.get("h", []) or (threshold is not None and threshold > day and not task.done)


def priority_range(text: str) -> tuple[str, str]:
    """A or A-C."""
    text = text.strip().upper()
    if len(text) == 1 and "A" <= text <= "Z":
        return text, text
    first, dash, last = text.partition("-")
    if dash and len(first.strip()) == 1 and len(last.strip()) == 1 and "A" <= first.strip() <= last.strip() <= "Z":
        return first.strip(), last.strip()
    raise ValueError("priority must be a letter A to Z, or a range such as A-C")


def _name(word: str, sign: str) -> str:
    return fold(word.strip().removeprefix(sign))


def select(tasks: list[tuple[str, Task]], wanted: dict[str, Any], day: dt.date) -> tuple[list[tuple[str, Task]], int]:
    """The tasks that pass every filter, and how many of them hidden tasks were left out."""
    words = fold(wanted.get("text", "")).split()
    project = _name(wanted.get("project", ""), "+")
    context = _name(wanted.get("context", ""), "@")
    tag = wanted.get("tag", "")
    low, high = priority_range(wanted["priority"]) if wanted.get("priority") else ("", "")
    status = wanted.get("status", "open")
    due_by = day + dt.timedelta(days=wanted["due_within"]) if "due_within" in wanted else None
    out, left_out = [], 0
    for file, task in tasks:
        if (status == "open" and task.done) or (status == "done" and not task.done):
            continue
        if words and not all(word in fold(task.description) for word in words):
            continue
        if project and project not in (fold(p) for p in task.projects):
            continue
        if context and context not in (fold(c) for c in task.contexts):
            continue
        if tag and tag not in task.tags:
            continue
        if low and not (task.priority and low <= task.priority <= high):
            continue
        if due_by is not None:
            due = task.tag_date("due")
            if due is None or due > due_by:
                continue
        if not wanted.get("include_hidden") and hidden(task, day):
            left_out += 1
            continue
        out.append((file, task))
    return out, left_out


def _order(item: tuple[str, Task]) -> tuple:
    """Open tasks first, by priority (none last), then due date (none last); done tasks newest first."""
    task = item[1]
    if task.done:
        return (1, -(task.completed or dt.date.min).toordinal())
    due = task.tag_date("due")
    return (0, task.priority or "[", due or dt.date.max)


def row(file: str, task: Task, day: dt.date) -> dict[str, Any]:
    out: dict[str, Any] = {"file": file, "line": task.line, "task": task.description[:MAX_VALUE]}
    if task.done:
        out["done"] = True
    for key, value in (("priority", task.priority), ("created", task.created), ("completed", task.completed),
                       ("projects", task.projects[:50]), ("contexts", task.contexts[:50])):
        if value:
            out[key] = value.isoformat() if isinstance(value, dt.date) else value
    if due := task.tag_date("due"):
        out["due"] = due.isoformat()
        if not task.done:
            late = (day - due).days
            out["due_in_days" if late <= 0 else "overdue_days"] = abs(late)
    tags = {key: values[0] if len(values) == 1 else values[:20] for key, values in list(task.tags.items())[:50]}
    if tags:
        out["tags"] = tags
    return out


def list_tasks(book: TodoFiles, wanted: dict[str, Any], limit: int, offset: int) -> dict[str, Any]:
    day = today()
    chosen, left_out = select(book.tasks(), wanted, day)
    chosen.sort(key=_order)  # a stable sort: ties keep the order of the files
    out: dict[str, Any] = {"today": day.isoformat(), "total": len(chosen),
                           "tasks": [row(file, task, day) for file, task in chosen[offset:offset + limit]]}
    if len(chosen) > offset + limit:
        out["next_offset"] = offset + limit
    if left_out:
        out["hidden"] = f"{left_out} hidden tasks (h:1, or a t: date still to come) left out; pass include_hidden"
    return book.finish(out)


def overview(book: TodoFiles) -> dict[str, Any]:
    day = today()
    tasks = book.tasks()
    open_tasks = [task for _, task in tasks if not task.done and not hidden(task, day)]
    projects: dict[str, dict[str, Any]] = {}
    contexts: Counter[str] = Counter()
    for _, task in tasks:
        for name in dict.fromkeys(task.projects):
            entry = projects.setdefault(name, {"open": 0, "done": 0})
            entry["done" if task.done else "open"] += 1
            due = task.tag_date("due")
            if due and not task.done and ("next_due" not in entry or due.isoformat() < entry["next_due"]):
                entry["next_due"] = due.isoformat()
    for task in open_tasks:
        contexts.update(set(task.contexts))  # once per task
    dues = [due for task in open_tasks if (due := task.tag_date("due"))]
    week_ago = day - dt.timedelta(days=6)
    out: dict[str, Any] = {
        "today": day.isoformat(),
        "open": len(open_tasks),
        "hidden": sum(not task.done and hidden(task, day) for _, task in tasks),
        "done": sum(task.done for _, task in tasks),
        "done_in_the_last_7_days": sum(task.done and task.completed is not None and task.completed >= week_ago
                                       for _, task in tasks),
        "overdue": sum(due < day for due in dues),
        "due_today": sum(due == day for due in dues),
        "due_in_the_next_7_days": sum(day < due <= day + dt.timedelta(days=7) for due in dues),
        "by_priority": dict(sorted(Counter(task.priority or "none" for task in open_tasks).items(),
                                   key=lambda item: item[0] if item[0] != "none" else "[")),
        "projects": dict(sorted(projects.items(), key=lambda item: (-item[1]["open"], fold(item[0])))[:MAX_NAMES]),
        "contexts": dict(sorted(contexts.items(), key=lambda item: (-item[1], fold(item[0])))[:MAX_NAMES]),
    }
    oldest = sorted((task for task in open_tasks if task.created), key=lambda task: task.created)
    if oldest:
        out["oldest_open"] = {"created": oldest[0].created.isoformat(), "task": oldest[0].description[:MAX_VALUE]}
    for key, total in (("projects", len(projects)), ("contexts", len(contexts))):
        if total > MAX_NAMES:
            out[f"{key}_not_shown"] = total - MAX_NAMES
    return book.finish(out)
