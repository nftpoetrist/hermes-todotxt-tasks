"""Tests on todo.txt files written here, by the rules and examples of the format's own description.

Set ``TODOTXT_TASKS_REAL`` to todo.txt files or folders (separated by the OS path separator) to also read real
files and compare every task with the ``topydo`` package.
"""
import datetime as dt
import importlib
import json
import os
import re
import socket
import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
TODAY = dt.date(2026, 12, 23)

TODO = """\
(A) Thank Mom for the meatballs @phone
(B) 2026-12-01 Schedule Goodwill pickup +GarageSale @phone due:2026-12-20
Post signs around the neighborhood +GarageSale due:2026-12-23
@GroceryStore pies
(A) 2026-11-30 Renew passport +Travel due:2027-01-05 rec:+1y
(C) Water the plants @home h:1
Plan the summer trip +Travel t:2027-03-01
(b) Get back to the boss
Really gotta call Mom (A) @phone @someday
Learn how to add 2+2 at 12:30, see https://example.com/math

x 2026-12-22 2026-12-01 Review Tim's pull request +TodoTxtTouch @github
x (A) pay water bill
x 2026-12-20 pay gas bill pri:B +Bills due:2026-12-01
"""
DONE = """\
x 2026-12-10 2026-12-01 Buy wrapping paper +Christmas
xylophone lesson
X 2012-01-01 Make resolutions
"""


@pytest.fixture(scope="module")
def plugin():
    sys.path.insert(0, str(ROOT.parent))
    try:
        return importlib.import_module(ROOT.name)
    finally:
        sys.path.remove(str(ROOT.parent))


@pytest.fixture(scope="module")
def todotxt(plugin):
    return sys.modules[f"{ROOT.name}.todotxt"]


@pytest.fixture(scope="module")
def tasks_module(plugin):
    return sys.modules[f"{ROOT.name}.tasks"]


@pytest.fixture(autouse=True)
def fixed_today(tasks_module, monkeypatch):
    monkeypatch.setattr(tasks_module, "today", lambda: TODAY)


class _Ctx:
    """The slice of Hermes's PluginContext this plugin uses."""

    def __init__(self, settings):
        self.settings, self.tools = settings, {}

    def get_config(self, key, default=None):
        return self.settings.get(key, default)

    def register_tool(self, **kw):
        self.tools[kw["name"]] = kw


def _tools(plugin, *paths):
    ctx = _Ctx({"paths": [str(p) for p in paths]})
    plugin.register(ctx)
    return {name: (lambda handler: lambda **args: json.loads(handler(args)))(kw["handler"])
            for name, kw in ctx.tools.items()}


def _write(path: Path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text if isinstance(text, bytes) else text.encode())
    return path


@pytest.fixture
def folder(tmp_path):
    folder = tmp_path / "todo"
    _write(folder / "todo.txt", TODO)
    _write(folder / "done.txt", DONE)
    _write(folder / "notes.txt", "(A) not a task list")
    return folder


@pytest.fixture
def tools(plugin, folder):
    return _tools(plugin, folder)


def test_registers_the_declared_tools_only_while_configured(plugin):
    ctx = _Ctx({})
    plugin.register(ctx)
    declared = (ROOT / "plugin.yaml").read_text(encoding="utf-8")
    assert list(ctx.tools) == ["todotxt_list", "todotxt_overview"]
    assert all(f"  - {name}\n" in declared for name in ctx.tools)
    assert not any(kw["check_fn"]() for kw in ctx.tools.values())
    ctx.settings["paths"] = "~/todo"
    assert all(kw["check_fn"]() for kw in ctx.tools.values())
    ctx.settings["paths"] = [3]
    assert not any(kw["check_fn"]() for kw in ctx.tools.values())
    assert "settings.paths" in json.loads(ctx.tools["todotxt_overview"]["handler"]({}))["error"]
    ctx.settings["paths"] = []
    assert "no paths" in json.loads(ctx.tools["todotxt_list"]["handler"]({}))["error"]


# --- Reading, by the format's rules -----------------------------------------------------------------------

def _parse(todotxt, line):
    task = todotxt.parse_line(line, 1)
    return (task.done, task.priority, task.completed and task.completed.isoformat(),
            task.created and task.created.isoformat(), task.description)


@pytest.mark.parametrize("line, expected", [
    ("(A) Call Mom", (False, "A", None, None, "Call Mom")),
    ("Really gotta call Mom (A) @phone @someday", (False, "", None, None, "Really gotta call Mom (A) @phone @someday")),
    ("(b) Get back to the boss", (False, "", None, None, "(b) Get back to the boss")),
    ("(B)->Submit TPS report", (False, "", None, None, "(B)->Submit TPS report")),
    (" (A) indented", (False, "", None, None, "(A) indented")),
    ("2011-03-02 Document +TodoTxt task format", (False, "", None, "2011-03-02", "Document +TodoTxt task format")),
    ("(A) 2011-03-02 Call Mom", (False, "A", None, "2011-03-02", "Call Mom")),
    ("(A) Call Mom 2011-03-02", (False, "A", None, None, "Call Mom 2011-03-02")),
    ("2011-02-30 not a date", (False, "", None, None, "2011-02-30 not a date")),
    ("2011-03-02x no space", (False, "", None, None, "2011-03-02x no space")),
    ("2011-03-02", (False, "", None, "2011-03-02", "")),
    ("x 2011-03-03 Call Mom", (True, "", "2011-03-03", None, "Call Mom")),
    ("x 2011-03-05 2011-03-03 Call Dad", (True, "", "2011-03-05", "2011-03-03", "Call Dad")),
    ("x (A) pay water bill", (True, "A", None, None, "pay water bill")),
    ("x pay gas bill pri:A", (True, "A", None, None, "pay gas bill pri:A")),
    ("x 2011-03-05 2011-03-03 pay electric bill pri:A", (True, "A", "2011-03-05", "2011-03-03", "pay electric bill pri:A")),
    ("x pri:AB", (True, "", None, None, "pri:AB")),
    ("(C) open with pri:A", (False, "C", None, None, "open with pri:A")),
    ("open pri:A", (False, "", None, None, "open pri:A")),
    ("x Call 2011-03-03", (True, "", None, None, "Call 2011-03-03")),
    ("xylophone lesson", (False, "", None, None, "xylophone lesson")),
    ("X 2012-01-01 Make resolutions", (False, "", None, None, "X 2012-01-01 Make resolutions")),
    ("(A) x Find ticket prices", (False, "A", None, None, "x Find ticket prices")),
    ("x", (False, "", None, None, "x")),
    ("x ", (False, "", None, None, "x")),
])
def test_heads(todotxt, line, expected):
    assert _parse(todotxt, line) == expected


def test_projects_contexts_and_tags(todotxt):
    task = todotxt.parse_line("(A) Call Mom +Family +PeaceLoveAndHappiness @iphone @phone due:2026-12-24 "
                              "Learn how to add 2+2, at 9:30 or 12:30:15, https://x.example/a:b t:2026-12-01 "
                              "@ + a:b:c :x y: note:one note:two @x:y +p:q", 1)
    assert task.projects == ["Family", "PeaceLoveAndHappiness", "p:q"]
    assert task.contexts == ["iphone", "phone", "x:y"]
    assert task.tags == {"due": ["2026-12-24"], "t": ["2026-12-01"], "a": ["b:c"], "note": ["one", "two"]}
    assert task.tag_date("due") == dt.date(2026, 12, 24) and task.tag_date("note") is None
    assert task.tag_date("missing") is None
    assert todotxt.parse_line("Email SoAndSo at soandso@example.com", 1).contexts == []
    assert todotxt.parse_line("@GroceryStore pies", 1).contexts == ["GroceryStore"]
    assert todotxt.parse_line("x 2026-01-01 +Done @desk", 1).projects == ["Done"]
    assert todotxt.parse_line("due:2026-13-01", 1).tag_date("due") is None


def test_lines_files_and_encodings(todotxt):
    tasks = todotxt.parse("a\r\nb\rc\n\n   \n\x0cd\u2028e\n")
    assert [(t.line, t.description) for t in tasks] == [(1, "a"), (2, "b"), (3, "c"), (6, "d\u2028e")]
    assert todotxt.decode("caf\u00e9".encode()) == ("caf\u00e9", "utf-8")
    assert todotxt.decode(b"\xef\xbb\xbf(A) x") == ("(A) x", "utf-8")
    assert todotxt.decode("caf\u00e9 \u20ac".encode("cp1252")) == ("caf\u00e9 \u20ac", "windows-1252")
    assert todotxt.decode("caf\u00e9".encode("utf-16")) == ("caf\u00e9", "utf-16")


def test_long_lines_are_cut(todotxt, monkeypatch):
    monkeypatch.setattr(todotxt, "MAX_LINE_CHARS", 20)
    task = todotxt.parse_line("(A) " + "word " * 10 + "+late", 1)
    assert task.description == "word word word w" and task.projects == []


# --- todotxt_list --------------------------------------------------------------------------------------------

def test_open_tasks_by_priority_then_due_date(tools):
    out = tools["todotxt_list"]()
    assert out["files"] == [{"file": "done.txt", "open": 2, "done": 1}, {"file": "todo.txt", "open": 10, "done": 3}]
    assert (out["today"], out["total"]) == ("2026-12-23", 10)
    # Priority first, then due date; tasks alike keep the order of the files (done.txt sorts before todo.txt).
    assert [(t["file"], t["line"]) for t in out["tasks"]] == [
        ("todo.txt", 5), ("todo.txt", 1), ("todo.txt", 2), ("todo.txt", 3), ("done.txt", 2), ("done.txt", 3),
        ("todo.txt", 4), ("todo.txt", 8), ("todo.txt", 9), ("todo.txt", 10)]
    assert out["tasks"][-1] == {"file": "todo.txt", "line": 10,
                                "task": "Learn how to add 2+2 at 12:30, see https://example.com/math"}
    assert out["hidden"].startswith("2 hidden tasks")
    assert out["tasks"][0] == {"file": "todo.txt", "line": 5, "task": "Renew passport +Travel due:2027-01-05 rec:+1y",
                               "priority": "A", "created": "2026-11-30", "projects": ["Travel"],
                               "due": "2027-01-05", "due_in_days": 13,
                               "tags": {"due": "2027-01-05", "rec": "+1y"}}
    assert out["tasks"][2]["overdue_days"] == 3 and out["tasks"][3]["due_in_days"] == 0


def test_done_tasks_newest_first(tools):
    out = tools["todotxt_list"](status="done")
    assert [(t["task"], t.get("completed")) for t in out["tasks"]] == [
        ("Review Tim's pull request +TodoTxtTouch @github", "2026-12-22"), ("pay gas bill pri:B +Bills due:2026-12-01", "2026-12-20"),
        ("Buy wrapping paper +Christmas", "2026-12-10"), ("pay water bill", None)]
    gas = out["tasks"][1]
    assert gas["done"] is True and gas["priority"] == "B" and gas["due"] == "2026-12-01"
    assert "due_in_days" not in gas and "overdue_days" not in gas
    both = tools["todotxt_list"](status="all", limit=100)
    assert both["total"] == 14 and [t.get("done", False) for t in both["tasks"]] == [False] * 10 + [True] * 4


@pytest.mark.parametrize("filters, lines", [
    ({"project": "+GarageSale"}, [2, 3]), ({"project": "garagesale"}, [2, 3]), ({"project": "Garage"}, []),
    ({"context": "@phone"}, [1, 2, 9]), ({"context": "Phone"}, [1, 2, 9]), ({"context": "home"}, []),
    ({"priority": "A"}, [5, 1]), ({"priority": "a-b"}, [5, 1, 2]), ({"priority": "C-Z"}, []),
    ({"text": "MOM"}, [1, 9]), ({"text": "mom phone"}, [1, 9]), ({"text": "mom pies"}, []),
    ({"text": "math"}, [10]), ({"tag": "rec"}, [5]), ({"tag": "due"}, [5, 2, 3]),
    ({"due_within": 0}, [2, 3]), ({"due_within": 13}, [5, 2, 3]), ({"due_within": 12}, [2, 3]),
    ({"include_hidden": True, "context": "home"}, [6]), ({"include_hidden": True, "project": "travel"}, [5, 7]),
    ({"project": "travel"}, [5]), ({"file": "done.txt"}, [2, 3]), ({"project": "Bills", "status": "done"}, [14]),
    ({"project": "GarageSale", "context": "phone"}, [2]),
])
def test_filters(tools, filters, lines):
    assert [t["line"] for t in tools["todotxt_list"](limit=200, **filters)["tasks"]] == lines


def test_pages(tools):
    first = tools["todotxt_list"](limit=4)
    rest = tools["todotxt_list"](limit=4, offset=8)
    assert first["next_offset"] == 4 and "next_offset" not in rest and len(rest["tasks"]) == 2


def test_threshold_dates_unhide_tasks_once_reached(tools, tasks_module, monkeypatch):
    monkeypatch.setattr(tasks_module, "today", lambda: dt.date(2027, 3, 1))
    assert [t["line"] for t in tools["todotxt_list"](project="travel")["tasks"]] == [5, 7]


@pytest.mark.parametrize("args, message", [
    ({"priority": "AA"}, "priority"), ({"priority": "C-A"}, "priority"), ({"priority": "1"}, "priority"),
    ({"status": "closed"}, "status"), ({"due_within": -1}, "due_within"), ({"due_within": True}, "due_within"),
    ({"include_hidden": "yes"}, "include_hidden"), ({"limit": 0}, "limit"), ({"limit": 201}, "limit"),
    ({"offset": -1}, "offset"), ({"text": "x" * 201}, "text"), ({"project": 5}, "project"),
    ({"file": "nope.txt"}, "no configured file"),
])
def test_bad_arguments(tools, args, message):
    assert message in tools["todotxt_list"](**args)["error"]


# --- todotxt_overview ----------------------------------------------------------------------------------------

def test_overview(tools):
    out = tools["todotxt_overview"]()
    del out["files"]
    assert out == {
        "today": "2026-12-23", "open": 10, "hidden": 2, "done": 4, "done_in_the_last_7_days": 2,
        "overdue": 1, "due_today": 1, "due_in_the_next_7_days": 0,
        "by_priority": {"A": 2, "B": 1, "none": 7},
        "projects": {"GarageSale": {"open": 2, "done": 0, "next_due": "2026-12-20"},
                     "Travel": {"open": 2, "done": 0, "next_due": "2027-01-05"},
                     "Bills": {"open": 0, "done": 1}, "Christmas": {"open": 0, "done": 1},
                     "TodoTxtTouch": {"open": 0, "done": 1}},
        "contexts": {"phone": 3, "GroceryStore": 1, "someday": 1},
        "oldest_open": {"created": "2026-11-30", "task": "Renew passport +Travel due:2027-01-05 rec:+1y"},
    }


def test_overview_due_dates(plugin, tmp_path):
    days = [-1, 0, 1, 7, 8]
    text = "".join(f"task {d} due:{TODAY + dt.timedelta(days=d)}\n" for d in days)
    text += f"x {TODAY - dt.timedelta(days=6)} done six days ago\nx {TODAY - dt.timedelta(days=7)} done a week ago\n"
    out = _tools(plugin, _write(tmp_path / "todo.txt", text))["todotxt_overview"]()
    assert (out["overdue"], out["due_today"], out["due_in_the_next_7_days"], out["done_in_the_last_7_days"]) == (1, 1, 2, 1)


def test_overview_counts_a_name_once_per_task_and_caps_long_lists(plugin, tasks_module, tmp_path, monkeypatch):
    monkeypatch.setattr(tasks_module, "MAX_NAMES", 3)
    path = _write(tmp_path / "todo.txt", "a +p +p @c @c\n" + "".join(f"t +x{n} @y{n}\n" for n in range(5)))
    out = _tools(plugin, path)["todotxt_overview"]()
    assert out["projects"]["p"] == {"open": 1, "done": 0} and out["contexts"]["c"] == 1
    assert len(out["projects"]) == 3 and out["projects_not_shown"] == 3 and out["contexts_not_shown"] == 3


# --- Files, safety and limits ------------------------------------------------------------------------------

def test_files_folders_names_and_links(plugin, tmp_path):
    _write(tmp_path / "work/todo.txt", "(A) work task")
    _write(tmp_path / "home/todo.txt", "home task")
    _write(tmp_path / "home/sub/todo.txt", "deeper task")
    _write(tmp_path / "home/someday.todo.txt", "later")
    _write(tmp_path / "home/.hidden/todo.txt", "secret")
    _write(tmp_path / "home/.todo.txt", "secret")
    _write(tmp_path / "home/readme.txt", "(A) not tasks")
    (tmp_path / "home/linked.todo.txt").symlink_to(_write(tmp_path / "elsewhere/x.txt", "secret"))
    explicit = _write(tmp_path / "lists/my-tasks.txt", "named in the settings")
    tools = _tools(plugin, tmp_path / "work", tmp_path / "home", explicit, tmp_path / "work/todo.txt",
                   tmp_path / "missing")
    out = tools["todotxt_list"](limit=200)
    assert [f["file"] for f in out["files"]] == ["todo.txt", "someday.todo.txt", "home/todo.txt", "sub/todo.txt",
                                                 "my-tasks.txt"]
    assert sorted(t["task"] for t in out["tasks"]) == ["deeper task", "home task", "later", "named in the settings",
                                                       "work task"]
    assert out["problems"] == [f"{tmp_path / 'missing'}: no such file or folder"]
    assert [t["task"] for t in tools["todotxt_list"](file="home/todo.txt")["tasks"]] == ["home task"]


def test_repeated_names_in_one_folder_are_numbered(plugin, tasks_module, tmp_path):
    for n in range(3):
        _write(tmp_path / f"r{n}/list/todo.txt", f"task {n}")
    assert list(tasks_module.discover([tmp_path / f"r{n}" for n in range(3)], [])) == [
        "todo.txt", "list/todo.txt", "list/todo (2).txt"]


def test_windows1252_files(plugin, tmp_path):
    out = _tools(plugin, _write(tmp_path / "todo.txt", "caf\u00e9 \u20ac5".encode("cp1252")))["todotxt_list"](text="cafe")
    assert out["files"] == [{"file": "todo.txt", "open": 1, "done": 0, "read_as": "windows-1252"}]
    assert out["tasks"][0]["task"] == "caf\u00e9 \u20ac5"


def test_reads_nothing_but_todo_files_and_writes_nothing(plugin, folder, monkeypatch):
    before = {p: (p.read_bytes(), p.stat().st_mtime_ns) for p in folder.rglob("*")}

    def no_network(*args, **kwargs):
        raise AssertionError("network used")
    monkeypatch.setattr(socket, "socket", no_network)
    monkeypatch.setattr(socket, "create_connection", no_network)
    tools = _tools(plugin, folder)
    assert tools["todotxt_list"](status="all")["total"] == 14
    assert tools["todotxt_overview"]()["open"] == 10
    assert {p: (p.read_bytes(), p.stat().st_mtime_ns) for p in folder.rglob("*")} == before
    assert sorted(p.name for p in folder.iterdir()) == ["done.txt", "notes.txt", "todo.txt"]


def test_large_files_and_totals_are_bounded(plugin, tasks_module, tmp_path, monkeypatch):
    monkeypatch.setattr(tasks_module, "MAX_FILE_BYTES", 30)
    _write(tmp_path / "a/todo.txt", "small")
    _write(tmp_path / "b/todo.txt", "x" * 40)
    out = _tools(plugin, tmp_path / "a", tmp_path / "b")["todotxt_list"]()
    assert out["total"] == 1 and "larger than" in out["problems"][0]
    monkeypatch.setattr(tasks_module, "MAX_FILE_BYTES", 100)
    monkeypatch.setattr(tasks_module, "MAX_CALL_BYTES", 30)
    out = _tools(plugin, tmp_path / "a", tmp_path / "b")["todotxt_list"]()
    assert out["total"] == 1 and "in all" in out["problems"][0]
    monkeypatch.setattr(tasks_module, "MAX_FILES", 1)
    out = _tools(plugin, tmp_path / "a", tmp_path / "b")["todotxt_list"]()
    assert len(out["files"]) == 1 and "only the first 1 files" in out["problems"][0]


def test_long_answers_are_shortened(plugin, tasks_module, tmp_path):
    path = _write(tmp_path / "todo.txt", "".join(f"(A) task {n} " + "word " * 300 + "\n" for n in range(200)))
    out = _tools(plugin, path)["todotxt_list"](limit=200)
    assert len(json.dumps(out, ensure_ascii=False)) <= tasks_module.MAX_RESULT and "shortened" in out


def test_hostile_files_stay_fast(plugin, tmp_path):
    hostile = {
        "lines.todo.txt": "(A) +p @c due:2026-01-01\n" * 200_000,
        "long.todo.txt": "(A) " + "+p" * 1_000_000,
        "words.todo.txt": ("a " * 1_000_000) + "\n",
        "tags.todo.txt": " ".join(f"k{n}:v" for n in range(200_000)),
        "colons.todo.txt": ":" * 2_000_000,
        "projects.todo.txt": "".join(f"t +p{n} @c{n}\n" for n in range(100_000)),
        "blank.todo.txt": "\n" * 2_000_000,
        "nul.todo.txt": "\x00" * 2_000_000,
        "dates.todo.txt": "x 2026-01-01 2026-01-01 " * 100_000,
    }
    folder = tmp_path / "hostile"
    for name, text in hostile.items():
        _write(folder / name, text)
    tools = _tools(plugin, folder)
    start = time.monotonic()
    found = tools["todotxt_list"](text="zzz", status="all")
    listed = tools["todotxt_list"](limit=200, priority="A-Z", due_within=3660)
    over = tools["todotxt_overview"]()
    assert time.monotonic() - start < 60
    assert "error" not in found and "error" not in listed and "error" not in over
    assert len(over["files"]) == len(hostile) and len(over["projects"]) <= 200


# --- Real files -------------------------------------------------------------------------------------------

def _real_files():
    roots = [Path(p) for p in os.environ.get("TODOTXT_TASKS_REAL", "").split(os.pathsep) if p]
    return sorted({p for root in roots for p in ([root] if root.is_file() else root.rglob("*.txt"))})


@pytest.mark.skipif(not _real_files(), reason="set TODOTXT_TASKS_REAL to compare real files with topydo")
def test_real_files_agree_with_topydo(todotxt):
    parser = pytest.importorskip("topydo.lib.TodoParser")
    compared, set_aside = 0, 0

    def trim(names):  # topydo keeps a project or context only up to its last letter or digit
        return [m.group(0) for name in names if (m := re.match(r"\S*\w", name))]
    for path in _real_files():
        text, _ = todotxt.decode(path.read_bytes())
        for number, line in enumerate(re.split(r"\r\n|\n|\r", text), 1):
            mine = todotxt.parse_line(line, number)
            if mine is None:
                continue
            theirs = parser.parse_line(line[:todotxt.MAX_LINE_CHARS].rstrip())
            where = (path.name, number, line)
            assert mine.done == theirs["completed"], where
            if line.startswith("x ("):  # topydo leaves a done task's priority, and so its dates, in the text
                set_aside += 1
                continue
            assert mine.created == theirs["creationDate"], where
            assert mine.completed == theirs["completionDate"], where
            if not mine.done:
                assert (mine.priority or None) == theirs["priority"], where
            assert trim(mine.projects) == theirs["projects"], where
            assert trim(mine.contexts) == theirs["contexts"], where
            # topydo also reads URLs (http://...) and +a:b / @a:b words as tags.
            tags = {key: values for key, values in theirs["tags"].items()
                    if not key.startswith(("+", "@")) and not all(v.startswith("//") for v in values)}
            assert mine.tags == tags, where
            compared += 1
    print(f"\n{compared} tasks agree with topydo; {set_aside} done tasks with a priority set aside")
    assert compared
