# hermes-todotxt-tasks

A [Hermes Agent](https://github.com/NousResearch/hermes-agent) plugin for **todo.txt task lists**: the
plain-text format of [todo.txt](https://github.com/todotxt/todo.txt), used by todo.sh, Simpletask, topydo,
SwiftoDo, sleek and many other apps. The agent can list your tasks by priority and due date, filter them by
project or context, and give an overview of what is open, overdue or due soon.

Everything is read on your machine, read-only, with Python's standard library. This plugin is not affiliated
with the todo.txt project or any of the apps named here.

## Tools

| Tool | What it does |
|---|---|
| `todotxt_list` | Tasks by words, project (`+GarageSale`), context (`@phone`), priority or range of priorities (`A-C`), tag, and due date (due within so many days, overdue included); open, done or all. Open tasks come by priority, then due date; done tasks newest first. Each task has its file and line, priority, projects, contexts, creation, completion and due dates, days until or past due, and its other `key:value` tags. |
| `todotxt_overview` | How many tasks are open and done, done in the last 7 days, overdue, due today and due in the next 7 days; open tasks by priority; every project with its open and done tasks and next due date; every context with its open tasks; the oldest open task. |

Questions they answer: "What's on my list today?", "What's overdue?", "What are my phone calls?", "What is
left for +GarageSale?", "What did I finish this week?"

They are offered to the model only while at least one path is configured.

## Install

```bash
hermes plugins install todotxt-tasks --enable
```

## Configure

```yaml
plugins:
  entries:
    todotxt-tasks:
      settings:
        paths:                  # todo.txt files, or folders to look in
          - ~/Dropbox/todo
          - ~/notes/work-tasks.txt
```

A file named in `paths` is read whatever its name. In a folder and its subfolders, the files read are
`todo.txt`, `done.txt` and lists named like `someday.todo.txt`. Hidden folders, hidden files and symbolic
links are skipped, and a file reached by two paths is read once. When two files share a name, the second is
shown with its folder, as in `home/todo.txt`.

## How it reads todo.txt

By the [format's rules](https://github.com/todotxt/todo.txt#todotxt-format-rules):

- One line is one task. A task starting with a lowercase `x` and a space is done; it may then have its
  completion date, then its creation date.
- An open task may start with a priority, `(A) ` to `(Z) `, then its creation date. `(b)`, `(A)->` and a
  priority later in the line are not priorities. A done task keeps a priority written as `x (A) ...` or
  `pri:A`, as many apps write it.
- `+project` and `@context` are words starting with `+` or `@`, anywhere after the priority and date. Filters
  match them regardless of case, with or without the sign.
- `key:value` words are tags: `due:2026-12-24` is the due date. A web address (`https://...`) and a time
  (`12:30`) are not tags.
- As in Simpletask and topydo, a task with `h:1`, or with a threshold date `t:` still to come, is hidden
  unless asked for; the results say how many were left out.
- Files are read as UTF-8, or as Windows-1252 when they are not valid UTF-8 (the result says so). UTF-16 with
  a byte-order mark works too. Lines end in LF, CRLF or CR.

## Limits

Each call reads at most 200 files, 64 MB per file and 256 MB in all, for at most 60 seconds, and answers with
at most about 120,000 characters; anything left out is reported. A line is read up to 10,000 characters. An
overview lists at most 200 projects and 200 contexts and says how many more there are. Nothing is kept
between calls.

## Tests

```bash
python -m pytest -c tests/pytest.ini tests
```

Set `TODOTXT_TASKS_REAL` to todo.txt files or folders to also read real files and compare every task with the
[`topydo`](https://pypi.org/project/topydo/) package. On topydo's test files, the todo files in todo.txt-cli's
test scripts and the examples of the format's description (833 tasks), done state, priority, creation and
completion dates, projects, contexts and tags all agree. The comparison sets aside two ways topydo reads
differently: it keeps a project or context only up to its last letter or digit (`+Project,` is `Project`), and
it reads web addresses as tags.
One done task with a priority (`x (A) ...`) is set aside, because topydo leaves its priority in the text.

## License

MIT
