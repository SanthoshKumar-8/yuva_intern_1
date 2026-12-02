"""Business-logic layer for managing To-Do tasks.

Design Choice:
    `TaskManager` acts as the single application service coordinating domain
    rules (monotonic ID allocation, filtering, sorting, state transitions) and
    persistence via `TaskStorage`. It contains zero `input()`/`print()` calls so
    it can be driven equally well by the interactive CLI, one-shot commands, or
    automated tests.
"""

from __future__ import annotations

from typing import Any

from todo_app.exceptions import TaskNotFoundError, ValidationError
from todo_app.models import (
    Priority,
    Task,
    validate_description,
    validate_due_date,
    validate_title,
)
from todo_app.storage import TaskStorage

# Sentinel object used in `update_task` to differentiate omitted parameters
# from an explicit `None` (e.g., clearing a task's due date).
_UNSET: Any = object()

VALID_STATUS_FILTERS = ("all", "pending", "completed")
VALID_SORT_KEYS = ("id", "priority", "due_date", "created_at")


class TaskManager:
    """Coordinates CRUD operations, queries, and persistence for tasks."""

    def __init__(self, storage: TaskStorage) -> None:
        self._storage = storage
        self._tasks: list[Task] = []
        self._next_id: int = 1
        self.reload()

    def reload(self) -> None:
        """Load tasks from the storage backend and recompute the next ID."""
        loaded = self._storage.load()
        self._tasks = sorted(loaded, key=lambda task: task.id)
        # Monotonic ID assignment: never reuse deleted IDs within a session's
        # active max so users do not accidentally delete the wrong task.
        self._next_id = max((task.id for task in self._tasks), default=0) + 1

    def _commit(self, candidate_tasks: list[Task]) -> None:
        """Persist `candidate_tasks` atomically and update in-memory state only on success."""
        self._storage.save(candidate_tasks)
        self._tasks = candidate_tasks

    def add_task(
        self,
        title: str,
        description: str = "",
        priority: Priority | str = Priority.MEDIUM,
        due_date: str | None = None,
    ) -> Task:
        """Create, validate, persist, and return a new task."""
        parsed_priority = (
            priority if isinstance(priority, Priority) else Priority.from_str(priority)
        )
        new_task = Task(
            id=self._next_id,
            title=title,
            description=description,
            priority=parsed_priority,
            due_date=due_date,
        )
        candidate = [*self._tasks, new_task]
        self._commit(candidate)
        self._next_id += 1
        return new_task

    def get_task(self, task_id: int) -> Task:
        """Return the task matching `task_id` or raise `TaskNotFoundError`."""
        if not isinstance(task_id, int) or isinstance(task_id, bool) or task_id < 1:
            raise ValidationError(f"Task ID must be a positive integer (got {task_id!r}).")

        for task in self._tasks:
            if task.id == task_id:
                return task
        raise TaskNotFoundError(f"No task found with ID {task_id}.")

    def list_tasks(
        self,
        status: str = "all",
        priority: Priority | str | None = None,
        sort_by: str = "id",
    ) -> list[Task]:
        """Return tasks filtered by status/priority and ordered by `sort_by`."""
        normalized_status = status.strip().lower()
        if normalized_status not in VALID_STATUS_FILTERS:
            raise ValidationError(
                f"Invalid status filter '{status}'. "
                f"Choose from: {', '.join(VALID_STATUS_FILTERS)}."
            )

        normalized_sort = sort_by.strip().lower()
        if normalized_sort not in VALID_SORT_KEYS:
            raise ValidationError(
                f"Invalid sort key '{sort_by}'. "
                f"Choose from: {', '.join(VALID_SORT_KEYS)}."
            )

        target_priority: Priority | None = None
        if priority is not None:
            target_priority = (
                priority
                if isinstance(priority, Priority)
                else Priority.from_str(priority)
            )

        filtered = self._tasks
        if normalized_status == "pending":
            filtered = [t for t in filtered if not t.completed]
        elif normalized_status == "completed":
            filtered = [t for t in filtered if t.completed]

        if target_priority is not None:
            filtered = [t for t in filtered if t.priority == target_priority]

        sort_key_fns = {
            "id": lambda t: (t.id,),
            "priority": lambda t: (t.completed, t.priority.sort_rank, t.id),
            # Tasks without a due date sort after tasks with an explicit due date.
            "due_date": lambda t: (t.due_date is None, t.due_date or "", t.id),
            "created_at": lambda t: (t.created_at, t.id),
        }
        return sorted(filtered, key=sort_key_fns[normalized_sort])

    def _set_completion(self, task_id: int, completed: bool) -> tuple[Task, bool]:
        """Transition a task's completion status without mutating state on save failure."""
        existing = self.get_task(task_id)
        if existing.completed == completed:
            return existing, False

        # Clone before mutating so in-memory state stays consistent if disk save fails.
        updated = Task.from_dict(existing.to_dict())
        if completed:
            updated.mark_completed()
        else:
            updated.mark_pending()

        candidate = [updated if t.id == task_id else t for t in self._tasks]
        self._commit(candidate)
        return updated, True

    def complete_task(self, task_id: int) -> tuple[Task, bool]:
        """Mark a task as completed and persist the change.

        Returns:
            Tuple of `(task, changed)` where `changed` is False if the task was
            already marked completed.
        """
        return self._set_completion(task_id, completed=True)

    def reopen_task(self, task_id: int) -> tuple[Task, bool]:
        """Reopen a completed task as pending and persist the change."""
        return self._set_completion(task_id, completed=False)

    def update_task(
        self,
        task_id: int,
        *,
        title: str = _UNSET,
        description: str = _UNSET,
        priority: Priority | str = _UNSET,
        due_date: str | None = _UNSET,
    ) -> Task:
        """Update selected fields on an existing task and persist."""
        existing = self.get_task(task_id)

        new_title = existing.title if title is _UNSET else validate_title(title)
        new_description = (
            existing.description
            if description is _UNSET
            else validate_description(description)
        )
        if priority is _UNSET:
            new_priority = existing.priority
        elif isinstance(priority, Priority):
            new_priority = priority
        else:
            new_priority = Priority.from_str(priority)

        new_due_date = (
            existing.due_date if due_date is _UNSET else validate_due_date(due_date)
        )

        # Build a validated copy before committing so validation errors never
        # mutate the existing in-memory task.
        updated = Task(
            id=existing.id,
            title=new_title,
            description=new_description,
            priority=new_priority,
            due_date=new_due_date,
            completed=existing.completed,
            created_at=existing.created_at,
            completed_at=existing.completed_at,
        )
        candidate = [updated if t.id == task_id else t for t in self._tasks]
        self._commit(candidate)
        return updated

    def remove_task(self, task_id: int) -> Task:
        """Delete the task matching `task_id` and return the removed task."""
        target = self.get_task(task_id)
        candidate = [t for t in self._tasks if t.id != task_id]
        self._commit(candidate)
        return target

    def clear_completed(self) -> int:
        """Remove all completed tasks and return the count deleted."""
        remaining = [t for t in self._tasks if not t.completed]
        removed_count = len(self._tasks) - len(remaining)
        if removed_count > 0:
            self._commit(remaining)
        return removed_count

    def get_summary(self) -> dict[str, int]:
        """Return aggregate counts of tasks for dashboard display."""
        total = len(self._tasks)
        completed = sum(1 for t in self._tasks if t.completed)
        pending = total - completed
        high_pending = sum(
            1 for t in self._tasks if not t.completed and t.priority == Priority.HIGH
        )
        return {
            "total": total,
            "pending": pending,
            "completed": completed,
            "high_priority_pending": high_pending,
        }
