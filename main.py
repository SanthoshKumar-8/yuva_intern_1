"""Entry point for the To-Do List Manager CLI application.

Design Choice:
    Running `python main.py` with no subcommand launches the interactive menu
    loop (`TodoCLI`). Providing optional `argparse` subcommands (`add`, `list`,
    `done`, `reopen`, `remove`, `clear`, `detail`) reuses the exact same
    `TaskManager` service layer, allowing both beginner-friendly interactive use
    and scriptable one-shot execution.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Sequence

from todo_app.cli import TodoCLI, format_task_detail, format_task_table
from todo_app.exceptions import TodoAppError
from todo_app.manager import TaskManager, VALID_SORT_KEYS, VALID_STATUS_FILTERS
from todo_app.storage import JsonTaskStorage

DEFAULT_STORAGE_FILE = Path(__file__).resolve().parent / "tasks.json"


def build_parser() -> argparse.ArgumentParser:
    """Construct the command-line argument parser."""
    parser = argparse.ArgumentParser(
        prog="todo",
        description="Simplified To-Do List Manager CLI.",
    )
    parser.add_argument(
        "--file",
        type=Path,
        default=DEFAULT_STORAGE_FILE,
        help=f"Path to the JSON tasks file (default: {DEFAULT_STORAGE_FILE.name}).",
    )

    subparsers = parser.add_subparsers(dest="command")

    add_parser = subparsers.add_parser("add", help="Add a new task.")
    add_parser.add_argument("title", help="Task title.")
    add_parser.add_argument(
        "-d", "--description", default="", help="Optional task description."
    )
    add_parser.add_argument(
        "-p",
        "--priority",
        default="medium",
        help="Priority level: low, medium, or high (default: medium).",
    )
    add_parser.add_argument(
        "--due",
        dest="due_date",
        default=None,
        help="Optional due date in YYYY-MM-DD format.",
    )

    list_parser = subparsers.add_parser("list", help="View tasks.")
    list_parser.add_argument(
        "-s",
        "--status",
        choices=VALID_STATUS_FILTERS,
        default="all",
        help="Filter tasks by status (default: all).",
    )
    list_parser.add_argument(
        "-p",
        "--priority",
        default=None,
        help="Optional priority filter: low, medium, or high.",
    )
    list_parser.add_argument(
        "--sort",
        choices=VALID_SORT_KEYS,
        default="id",
        help="Sort order (default: id).",
    )

    done_parser = subparsers.add_parser("done", help="Mark a task as completed.")
    done_parser.add_argument("id", type=int, help="Task ID to complete.")

    reopen_parser = subparsers.add_parser("reopen", help="Reopen a completed task.")
    reopen_parser.add_argument("id", type=int, help="Task ID to reopen.")

    remove_parser = subparsers.add_parser("remove", help="Remove a task by ID.")
    remove_parser.add_argument("id", type=int, help="Task ID to remove.")

    detail_parser = subparsers.add_parser("detail", help="Show full details of a task.")
    detail_parser.add_argument("id", type=int, help="Task ID to inspect.")

    subparsers.add_parser("clear", help="Remove all completed tasks.")

    return parser


def _run_subcommand(args: argparse.Namespace, manager: TaskManager) -> int:
    """Execute a single one-shot subcommand and return an exit status code."""
    if args.command == "add":
        task = manager.add_task(
            title=args.title,
            description=args.description,
            priority=args.priority,
            due_date=args.due_date,
        )
        print(f"Added task #{task.id}: '{task.title}' [{task.priority.value}].")
        return 0

    if args.command == "list":
        tasks = manager.list_tasks(
            status=args.status,
            priority=args.priority,
            sort_by=args.sort,
        )
        print(format_task_table(tasks))
        return 0

    if args.command == "done":
        task, changed = manager.complete_task(args.id)
        if changed:
            print(f"Task #{task.id} ('{task.title}') marked as completed.")
        else:
            print(f"Task #{task.id} ('{task.title}') was already completed.")
        return 0

    if args.command == "reopen":
        task, changed = manager.reopen_task(args.id)
        if changed:
            print(f"Task #{task.id} ('{task.title}') reopened as pending.")
        else:
            print(f"Task #{task.id} ('{task.title}') is already pending.")
        return 0

    if args.command == "remove":
        removed = manager.remove_task(args.id)
        print(f"Removed task #{removed.id}: '{removed.title}'.")
        return 0

    if args.command == "detail":
        task = manager.get_task(args.id)
        print(format_task_detail(task))
        return 0

    if args.command == "clear":
        count = manager.clear_completed()
        print(f"Cleared {count} completed task(s).")
        return 0

    return 1


def main(argv: Sequence[str] | None = None) -> int:
    """Parse arguments, initialize application layers, and run the CLI."""
    parser = build_parser()
    args = parser.parse_args(argv)

    storage = JsonTaskStorage(args.file)
    try:
        manager = TaskManager(storage)
    except TodoAppError as exc:
        print(f"Startup Error: {exc}", file=sys.stderr)
        return 1

    if args.command is None:
        cli = TodoCLI(manager)
        return cli.run()

    try:
        return _run_subcommand(args, manager)
    except TodoAppError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
