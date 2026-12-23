"""todo.txt task lists for Hermes: list tasks and see an overview of projects and due dates, read-only.

Configure ``plugins.entries.todotxt-tasks.settings.paths`` with todo.txt files or folders holding them (see
README.md). The plugin registers two fixed tools, offered to the model only while a path is configured.
Everything is read locally with the standard library; nothing is written and nothing goes over the network.
"""
from __future__ import annotations

import json
import logging

from . import schemas, tasks

logger = logging.getLogger(__name__)

TOOLSET = "todotxt_tasks"
MAX_ARGUMENT_CHARS = 200


class _BadArgument(ValueError):
    pass


def _text(args: dict, keys: tuple[str, ...]) -> dict[str, str]:
    out = {}
    for key in keys:
        value = args.get(key)
        if value is None or (isinstance(value, str) and not value.strip()):
            continue
        if not isinstance(value, str) or len(value) > MAX_ARGUMENT_CHARS:
            raise _BadArgument(f"{key} must be text of at most {MAX_ARGUMENT_CHARS} characters")
        out[key] = value.strip()
    return out


def _number(args: dict, key: str, default: int | None, low: int, high: int) -> int | None:
    value = args.get(key)
    if value is None:
        return default
    if not isinstance(value, int) or isinstance(value, bool) or not low <= value <= high:
        raise _BadArgument(f"{key} must be an integer from {low} to {high}")
    return value


def register(ctx):
    def paths():
        return tasks.configured_paths(ctx.get_config("paths", default=[]))

    def files(args):
        chosen = paths()
        if not chosen:
            raise tasks.SettingsError("no paths are configured (plugins.entries.todotxt-tasks.settings.paths)")
        return tasks.TodoFiles(chosen, _text(args, ("file",)).get("file"))

    def list_tasks(args):
        wanted: dict = _text(args, ("text", "project", "context", "priority", "tag"))
        if "priority" in wanted:
            try:
                tasks.priority_range(wanted["priority"])
            except ValueError as exc:
                raise _BadArgument(str(exc)) from None
        status = args.get("status") or "open"
        if status not in tasks.STATUSES:
            raise _BadArgument("status must be one of: " + ", ".join(tasks.STATUSES))
        wanted["status"] = status
        if (due := _number(args, "due_within", None, 0, 3660)) is not None:
            wanted["due_within"] = due
        include = args.get("include_hidden")
        if include not in (None, True, False):
            raise _BadArgument("include_hidden must be true or false")
        wanted["include_hidden"] = bool(include)
        limit, offset = _number(args, "limit", 50, 1, 200), _number(args, "offset", 0, 0, 10_000_000)
        return tasks.list_tasks(files(args), wanted, limit, offset)

    def overview(args):
        return tasks.overview(files(args))

    def handler(name, work):
        def handle(args: dict, **kwargs) -> str:
            try:
                result = work(args or {})
            except (_BadArgument, tasks.SettingsError, tasks.LookupFailed) as exc:
                result = {"error": str(exc)}
            except Exception as exc:
                logger.warning("%s failed: %s", name, exc)
                result = {"error": f"{name} failed: {exc}"}
            return json.dumps(result, ensure_ascii=False)
        return handle

    def available() -> bool:
        try:
            return bool(paths())
        except tasks.SettingsError:
            return False

    for name, schema, work, description in (
        ("todotxt_list", schemas.TODO_LIST, list_tasks, "List tasks in todo.txt files"),
        ("todotxt_overview", schemas.TODO_OVERVIEW, overview, "Overview of todo.txt projects and due dates"),
    ):
        ctx.register_tool(name=name, toolset=TOOLSET, schema=schema, handler=handler(name, work),
                          check_fn=available, description=description)
