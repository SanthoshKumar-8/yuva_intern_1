"""Domain models and field validators for the To-Do List Manager.

Design Choice:
    The `Task` entity is modeled as a `@dataclass` with validation inside
    `__post_init__`. Enforcing invariants at construction time guarantees that
    an invalid `Task` (e.g., blank title or malformed due date) can never exist
    in memory, whether created by the CLI or loaded from disk.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from enum import Enum
from typing import Any

from todo_app.exceptions import ValidationError

MAX_TITLE_LENGTH = 120
MAX_DESCRIPTION_LENGTH = 500


def _utc_now_iso() -> str:
    """Return the current UTC timestamp in ISO-8601 format (seconds precision)."""
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class Priority(str, Enum):
    """Task urgency level.

    Design Choice:
        Inheriting from `(str, Enum)` preserves enum type-safety in Python while
        allowing straightforward JSON serialization and human-readable display.
    """

    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"

    @classmethod
    def from_str(cls, raw_value: str) -> "Priority":
        """Parse a priority string (full name or single-letter shortcut)."""
        if not isinstance(raw_value, str):
            raise ValidationError("Priority must be a text value (low, medium, or high).")

        normalized = raw_value.strip().lower()
        shortcuts = {
            "l": cls.LOW,
            "low": cls.LOW,
            "1": cls.LOW,
            "m": cls.MEDIUM,
            "med": cls.MEDIUM,
            "medium": cls.MEDIUM,
            "2": cls.MEDIUM,
            "h": cls.HIGH,
            "high": cls.HIGH,
            "3": cls.HIGH,
        }
        if normalized not in shortcuts:
            raise ValidationError(
                f"Invalid priority '{raw_value}'. Choose from: low, medium, high."
            )
        return shortcuts[normalized]

    @property
    def sort_rank(self) -> int:
        """Numeric weight for sorting tasks from highest to lowest priority."""
        ranks = {Priority.HIGH: 0, Priority.MEDIUM: 1, Priority.LOW: 2}
        return ranks[self]


def validate_title(title: str) -> str:
    """Normalize and validate a task title."""
    if not isinstance(title, str):
        raise ValidationError("Task title must be a string.")
    cleaned = " ".join(title.strip().split())
    if not cleaned:
        raise ValidationError("Task title cannot be empty.")
    if len(cleaned) > MAX_TITLE_LENGTH:
        raise ValidationError(
            f"Task title cannot exceed {MAX_TITLE_LENGTH} characters "
            f"(got {len(cleaned)})."
        )
    return cleaned


def validate_description(description: str | None) -> str:
    """Normalize and validate an optional task description."""
    if description is None:
        return ""
    if not isinstance(description, str):
        raise ValidationError("Task description must be a string.")
    cleaned = description.strip()
    if len(cleaned) > MAX_DESCRIPTION_LENGTH:
        raise ValidationError(
            f"Task description cannot exceed {MAX_DESCRIPTION_LENGTH} characters "
            f"(got {len(cleaned)})."
        )
    return cleaned


def validate_due_date(due_date: str | None) -> str | None:
    """Validate an optional ISO due date (`YYYY-MM-DD`)."""
    if due_date is None:
        return None
    if not isinstance(due_date, str):
        raise ValidationError("Due date must be formatted as YYYY-MM-DD.")
    cleaned = due_date.strip()
    if not cleaned:
        return None
    try:
        parsed = date.fromisoformat(cleaned)
    except ValueError as exc:
        raise ValidationError(
            f"Invalid due date '{due_date}'. Expected format YYYY-MM-DD (e.g., 2026-12-31)."
        ) from exc
    return parsed.isoformat()


@dataclass
class Task:
    """Represents a single to-do item in the application."""

    id: int
    title: str
    description: str = ""
    priority: Priority = Priority.MEDIUM
    due_date: str | None = None
    completed: bool = False
    created_at: str = field(default_factory=_utc_now_iso)
    completed_at: str | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.id, int) or isinstance(self.id, bool) or self.id < 1:
            raise ValidationError(f"Task ID must be a positive integer (got {self.id!r}).")

        self.title = validate_title(self.title)
        self.description = validate_description(self.description)

        if not isinstance(self.priority, Priority):
            self.priority = Priority.from_str(str(self.priority))

        self.due_date = validate_due_date(self.due_date)

        if not isinstance(self.completed, bool):
            raise ValidationError("Task 'completed' flag must be a boolean.")

        # Keep completion timestamp consistent with completion state.
        if self.completed and not self.completed_at:
            self.completed_at = _utc_now_iso()
        elif not self.completed:
            self.completed_at = None

    def mark_completed(self) -> bool:
        """Mark the task as completed.

        Returns:
            True if the status changed from pending to completed, False if it was
            already completed (preserving the original completion timestamp).
        """
        if self.completed:
            return False
        self.completed = True
        self.completed_at = _utc_now_iso()
        return True

    def mark_pending(self) -> bool:
        """Reopen a completed task as pending.

        Returns:
            True if the status changed from completed to pending, False otherwise.
        """
        if not self.completed:
            return False
        self.completed = False
        self.completed_at = None
        return True

    def to_dict(self) -> dict[str, Any]:
        """Serialize the task into a JSON-compatible dictionary."""
        return {
            "id": self.id,
            "title": self.title,
            "description": self.description,
            "priority": self.priority.value,
            "due_date": self.due_date,
            "completed": self.completed,
            "created_at": self.created_at,
            "completed_at": self.completed_at,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Task":
        """Reconstruct and validate a `Task` instance from a dictionary."""
        if not isinstance(data, dict):
            raise ValidationError("Serialized task entry must be a JSON object.")

        missing = [key for key in ("id", "title") if key not in data]
        if missing:
            raise ValidationError(
                f"Serialized task is missing required field(s): {', '.join(missing)}."
            )

        return cls(
            id=data["id"],
            title=data["title"],
            description=data.get("description", ""),
            priority=Priority.from_str(str(data.get("priority", Priority.MEDIUM.value))),
            due_date=data.get("due_date"),
            completed=bool(data.get("completed", False)),
            created_at=str(data.get("created_at") or _utc_now_iso()),
            completed_at=data.get("completed_at"),
        )
