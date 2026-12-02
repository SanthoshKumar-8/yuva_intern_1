"""Interactive Command-Line Interface (CLI) for the To-Do List Manager.

Design Choice:
    `TodoCLI` isolates all terminal I/O, formatting, and user-prompt validation
    from `TaskManager`. Input/output streams are injected (`input_fn`,
    `output_stream`) so the entire interactive menu loop can be verified with
    deterministic automated tests without spawning subprocesses.
"""

from __future__ import annotations

import sys
from collections.abc import Callable
from typing import TextIO

from todo_app.exceptions import TodoAppError, ValidationError
from todo_app.manager import TaskManager
from todo_app.models import (
    Priority,
    Task,
    validate_description,
    validate_due_date,
    validate_title,
)

CANCEL_TOKENS = {"c", "cancel"}


class OperationCancelled(Exception):
    """Internal control-flow signal when a user cancels an interactive prompt."""


def format_task_table(tasks: list[Task]) -> str:
    """Render a list of tasks as a clean, dynamically sized ASCII table."""
    if not tasks:
        return "No tasks match the selected criteria."

    headers = ("ID", "Status", "Priority", "Due Date", "Title")
    rows: list[tuple[str, str, str, str, str]] = []
    for task in tasks:
        status_label = "[x] Done" if task.completed else "[ ] Todo"
        priority_label = task.priority.value.upper()
        due_label = task.due_date if task.due_date else "-"
        title_label = task.title
        if len(title_label) > 48:
            title_label = title_label[:45] + "..."
        rows.append(
            (str(task.id), status_label, priority_label, due_label, title_label)
        )

    widths = [
        max(len(headers[col]), *(len(row[col]) for row in rows))
        for col in range(len(headers))
    ]

    def _format_row(values: tuple[str, ...]) -> str:
        return " | ".join(
            values[i].ljust(widths[i]) for i in range(len(values))
        )

    separator = "-+-".join("-" * width for width in widths)
    lines = [_format_row(headers), separator]
    lines.extend(_format_row(row) for row in rows)
    return "\n".join(lines)


def format_task_detail(task: Task) -> str:
    """Render all fields of a single task for detailed inspection."""
    status = "Completed" if task.completed else "Pending"
    lines = [
        f"Task #{task.id}",
        f"  Title       : {task.title}",
        f"  Status      : {status}",
        f"  Priority    : {task.priority.value.capitalize()}",
        f"  Due Date    : {task.due_date or 'None'}",
        f"  Description : {task.description or 'None'}",
        f"  Created At  : {task.created_at}",
        f"  Completed At: {task.completed_at or 'N/A'}",
    ]
    return "\n".join(lines)


class TodoCLI:
    """Menu-driven interactive terminal controller."""

    def __init__(
        self,
        manager: TaskManager,
        input_fn: Callable[[str], str] = input,
        output_stream: TextIO | None = None,
    ) -> None:
        self._manager = manager
        self._input = input_fn
        self._out: TextIO = output_stream if output_stream is not None else sys.stdout

        # Dispatch table maps both numeric choices and text aliases cleanly
        # without a long chain of if/elif branches.
        self._actions: dict[str, Callable[[], None]] = {
            "1": self._handle_add,
            "add": self._handle_add,
            "2": self._handle_view,
            "view": self._handle_view,
            "list": self._handle_view,
            "3": self._handle_complete,
            "done": self._handle_complete,
            "complete": self._handle_complete,
            "4": self._handle_reopen,
            "reopen": self._handle_reopen,
            "undo": self._handle_reopen,
            "5": self._handle_edit,
            "edit": self._handle_edit,
            "6": self._handle_remove,
            "remove": self._handle_remove,
            "delete": self._handle_remove,
            "7": self._handle_clear_completed,
            "clear": self._handle_clear_completed,
            "8": self._handle_detail,
            "detail": self._handle_detail,
            "show": self._handle_detail,
        }

    def _println(self, message: str = "") -> None:
        self._out.write(f"{message}\n")
        self._out.flush()

    def _read_line(self, prompt: str) -> str:
        """Read input and convert Ctrl+C inside a sub-prompt into cancellation."""
        try:
            return self._input(prompt)
        except KeyboardInterrupt as exc:
            self._println()
            raise OperationCancelled() from exc

    def _print_menu(self) -> None:
        summary = self._manager.get_summary()
        self._println()
        self._println("=" * 56)
        self._println("               TO-DO LIST MANAGER")
        self._println(
            f"  Total: {summary['total']}  |  "
            f"Pending: {summary['pending']}  |  "
            f"Completed: {summary['completed']}  |  "
            f"High: {summary['high_priority_pending']}"
        )
        self._println("=" * 56)
        self._println("  1. Add a new task              (add)")
        self._println("  2. View tasks                  (view / list)")
        self._println("  3. Mark task as completed      (done)")
        self._println("  4. Reopen a completed task     (reopen)")
        self._println("  5. Edit a task                 (edit)")
        self._println("  6. Remove a task               (remove)")
        self._println("  7. Clear completed tasks       (clear)")
        self._println("  8. View task details           (detail)")
        self._println("  0. Exit                        (quit)")
        self._println("-" * 56)

    def _prompt_task_id(self, action_label: str) -> int:
        """Prompt repeatedly until the user provides a valid positive integer ID or cancels."""
        while True:
            raw = self._read_line(
                f"Enter task ID to {action_label} (or 'c' to cancel): "
            ).strip()
            if raw.lower() in CANCEL_TOKENS:
                raise OperationCancelled()
            try:
                task_id = int(raw)
                if task_id < 1:
                    raise ValueError
                return task_id
            except ValueError:
                self._println("Invalid input: please enter a positive whole number (e.g., 1).")

    def _prompt_title(self, default: str | None = None) -> str:
        """Prompt for a valid non-empty title, optionally keeping `default`."""
        while True:
            suffix = f" [{default}]" if default is not None else ""
            raw = self._read_line(f"Title{suffix} (or 'c' to cancel): ")
            if raw.strip().lower() in CANCEL_TOKENS:
                raise OperationCancelled()
            if default is not None and not raw.strip():
                return default
            try:
                return validate_title(raw)
            except ValidationError as exc:
                self._println(f"Error: {exc}")

    def _prompt_description(self, default: str = "") -> str:
        """Prompt for an optional description ('none' clears an existing value)."""
        while True:
            hint = f" [{default}]" if default else " [optional]"
            clear_note = " ('none' to clear)" if default else ""
            raw = self._read_line(f"Description{hint}{clear_note}: ")
            stripped = raw.strip()
            if stripped.lower() in CANCEL_TOKENS:
                raise OperationCancelled()
            if not stripped:
                return default
            if default and stripped.lower() == "none":
                return ""
            try:
                return validate_description(raw)
            except ValidationError as exc:
                self._println(f"Error: {exc}")

    def _prompt_priority(self, default: Priority = Priority.MEDIUM) -> Priority:
        """Prompt for priority with sensible default."""
        while True:
            raw = self._read_line(
                f"Priority (low/medium/high) [{default.value}]: "
            ).strip()
            if raw.lower() in CANCEL_TOKENS:
                raise OperationCancelled()
            if not raw:
                return default
            try:
                return Priority.from_str(raw)
            except ValidationError as exc:
                self._println(f"Error: {exc}")

    def _prompt_due_date(self, default: str | None = None) -> str | None:
        """Prompt for an optional YYYY-MM-DD due date ('none' clears an existing date)."""
        while True:
            hint = f" [{default}]" if default else " [YYYY-MM-DD, optional]"
            clear_note = " ('none' to clear)" if default else ""
            raw = self._read_line(f"Due date{hint}{clear_note}: ").strip()
            if raw.lower() in CANCEL_TOKENS:
                raise OperationCancelled()
            if not raw:
                return default
            if default and raw.lower() == "none":
                return None
            try:
                return validate_due_date(raw)
            except ValidationError as exc:
                self._println(f"Error: {exc}")

    def _prompt_confirm(self, message: str) -> bool:
        """Ask a yes/no confirmation question, defaulting to False on empty input."""
        while True:
            raw = self._read_line(f"{message} [y/N]: ").strip().lower()
            if raw in ("y", "yes"):
                return True
            if raw in ("", "n", "no"):
                return False
            self._println("Please enter 'y' for yes or 'n' for no.")

    def _handle_add(self) -> None:
        self._println("\n--- Add New Task ---")
        title = self._prompt_title()
        description = self._prompt_description()
        priority = self._prompt_priority(Priority.MEDIUM)
        due_date = self._prompt_due_date()

        task = self._manager.add_task(
            title=title,
            description=description,
            priority=priority,
            due_date=due_date,
        )
        self._println(f"Added task #{task.id}: '{task.title}' [{task.priority.value}].")

    def _handle_view(self) -> None:
        self._println("\n--- View Tasks ---")
        status_choice = self._read_line(
            "Filter by status - (a)ll, (p)ending, (c)ompleted [all]: "
        ).strip().lower()
        status_map = {
            "": "all",
            "a": "all",
            "all": "all",
            "p": "pending",
            "pending": "pending",
            "c": "completed",
            "completed": "completed",
        }
        status = status_map.get(status_choice)
        if status is None:
            self._println(
                f"Unknown filter '{status_choice}'. Showing all tasks."
            )
            status = "all"

        sort_choice = self._read_line(
            "Sort by - (i)d, (p)riority, (d)ue date [id]: "
        ).strip().lower()
        sort_map = {
            "": "id",
            "i": "id",
            "id": "id",
            "p": "priority",
            "priority": "priority",
            "d": "due_date",
            "due": "due_date",
            "due_date": "due_date",
        }
        sort_by = sort_map.get(sort_choice)
        if sort_by is None:
            self._println(
                f"Unknown sort option '{sort_choice}'. Sorting by ID."
            )
            sort_by = "id"

        tasks = self._manager.list_tasks(status=status, sort_by=sort_by)
        self._println()
        self._println(format_task_table(tasks))

    def _handle_complete(self) -> None:
        self._println("\n--- Mark Task Completed ---")
        pending = self._manager.list_tasks(status="pending")
        if not pending:
            self._println("All tasks are already completed (or no tasks exist).")
            return

        self._println(format_task_table(pending))
        self._println()
        task_id = self._prompt_task_id("mark as completed")
        task, changed = self._manager.complete_task(task_id)
        if changed:
            self._println(f"Task #{task.id} ('{task.title}') marked as completed.")
        else:
            self._println(f"Task #{task.id} ('{task.title}') was already completed.")

    def _handle_reopen(self) -> None:
        self._println("\n--- Reopen Completed Task ---")
        completed = self._manager.list_tasks(status="completed")
        if not completed:
            self._println("There are no completed tasks to reopen.")
            return

        self._println(format_task_table(completed))
        self._println()
        task_id = self._prompt_task_id("reopen")
        task, changed = self._manager.reopen_task(task_id)
        if changed:
            self._println(f"Task #{task.id} ('{task.title}') reopened as pending.")
        else:
            self._println(f"Task #{task.id} ('{task.title}') is already pending.")

    def _handle_edit(self) -> None:
        self._println("\n--- Edit Task ---")
        tasks = self._manager.list_tasks()
        if not tasks:
            self._println("No tasks available to edit.")
            return

        self._println(format_task_table(tasks))
        self._println()
        task_id = self._prompt_task_id("edit")
        existing = self._manager.get_task(task_id)

        self._println("Press Enter to keep the current value.")
        new_title = self._prompt_title(default=existing.title)
        new_desc = self._prompt_description(default=existing.description)
        new_priority = self._prompt_priority(default=existing.priority)
        new_due = self._prompt_due_date(default=existing.due_date)

        updated = self._manager.update_task(
            task_id,
            title=new_title,
            description=new_desc,
            priority=new_priority,
            due_date=new_due,
        )
        self._println(f"Updated task #{updated.id}: '{updated.title}'.")

    def _handle_remove(self) -> None:
        self._println("\n--- Remove Task ---")
        tasks = self._manager.list_tasks()
        if not tasks:
            self._println("No tasks available to remove.")
            return

        self._println(format_task_table(tasks))
        self._println()
        task_id = self._prompt_task_id("remove")
        target = self._manager.get_task(task_id)

        if self._prompt_confirm(f"Delete task #{target.id} ('{target.title}')?"):
            removed = self._manager.remove_task(task_id)
            self._println(f"Removed task #{removed.id}: '{removed.title}'.")
        else:
            self._println("Deletion cancelled.")

    def _handle_clear_completed(self) -> None:
        self._println("\n--- Clear Completed Tasks ---")
        completed = self._manager.list_tasks(status="completed")
        if not completed:
            self._println("No completed tasks to clear.")
            return

        if self._prompt_confirm(f"Delete {len(completed)} completed task(s)?"):
            count = self._manager.clear_completed()
            self._println(f"Cleared {count} completed task(s).")
        else:
            self._println("Operation cancelled.")

    def _handle_detail(self) -> None:
        self._println("\n--- Task Details ---")
        tasks = self._manager.list_tasks()
        if not tasks:
            self._println("No tasks available.")
            return
        task_id = self._prompt_task_id("inspect")
        task = self._manager.get_task(task_id)
        self._println()
        self._println(format_task_detail(task))

    def run(self) -> int:
        """Start the interactive menu loop and return a process exit code."""
        self._println("Welcome to the To-Do List Manager!")

        while True:
            self._print_menu()
            try:
                choice = self._input("Select an option: ").strip().lower()
            except (EOFError, KeyboardInterrupt):
                self._println("\nGoodbye!")
                return 0

            if choice in ("0", "q", "quit", "exit"):
                self._println("Goodbye!")
                return 0

            action = self._actions.get(choice)
            if action is None:
                self._println(
                    f"Invalid selection '{choice}'. Enter a number from 0 to 8."
                )
                continue

            try:
                action()
            except OperationCancelled:
                self._println("Action cancelled.")
            except EOFError:
                self._println("\nInput stream closed. Exiting.")
                return 0
            except TodoAppError as exc:
                self._println(f"Error: {exc}")
