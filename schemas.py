"""Tool schemas the model reads."""

from .tasks import STATUSES

_FILE = {"file": {"type": "string", "description": "Only this file, named as the results list it."}}

TODO_LIST = {
    "name": "todotxt_list",
    "description": (
        "List the tasks in the user's todo.txt files (the plain-text task list format of todo.sh, Simpletask, "
        "topydo, SwiftoDo, sleek and others): open tasks by priority, then due date; done tasks newest first. "
        "Each task has its file and line, priority, projects (+word), contexts (@word), creation, completion and "
        "due dates, and other key:value tags. All filters given must match. Read-only."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "text": {"type": "string",
                     "description": "Words that must all appear in the task; case and accents are ignored."},
            "project": {"type": "string", "description": "A project, such as +GarageSale or GarageSale."},
            "context": {"type": "string", "description": "A context, such as @phone or phone."},
            "priority": {"type": "string", "description": "A priority letter, or a range such as A-C."},
            "tag": {"type": "string", "description": "Only tasks with this key:value tag, such as rec or due."},
            "due_within": {"type": "integer", "minimum": 0, "maximum": 3660,
                           "description": "Only tasks due within this many days from today, overdue ones "
                                          "included; 0 is due today or overdue."},
            "status": {"type": "string", "enum": list(STATUSES), "description": "Default open."},
            "include_hidden": {"type": "boolean",
                               "description": "Also tasks hidden with h:1 or a threshold date (t:) still to come."},
            **_FILE,
            "limit": {"type": "integer", "minimum": 1, "maximum": 200, "description": "Default 50."},
            "offset": {"type": "integer", "minimum": 0, "description": "Pass next_offset back to read on."},
        },
    },
}

TODO_OVERVIEW = {
    "name": "todotxt_overview",
    "description": (
        "An overview of the user's todo.txt files: how many tasks are open and done, how many are overdue or due "
        "soon, open tasks by priority, every project with its open and done tasks and next due date, every context "
        "with its open tasks, and the oldest open task. Read-only."
    ),
    "parameters": {"type": "object", "properties": {**_FILE}},
}
