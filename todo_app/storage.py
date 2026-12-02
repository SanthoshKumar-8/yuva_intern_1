"""Persistence layer for saving and loading tasks.

Design Choice:
    Storage is abstracted behind the `TaskStorage` interface (Abstract Base Class).
    `TaskManager` depends only on this abstraction rather than directly on `json`
    file calls, adhering to the Dependency Inversion Principle. This makes it
    trivial to swap JSON storage for SQLite or an in-memory store in tests.
"""

from __future__ import annotations

import json
import os
import tempfile
from abc import ABC, abstractmethod
from pathlib import Path

from todo_app.exceptions import StorageError, ValidationError
from todo_app.models import Task

SCHEMA_VERSION = 1


class TaskStorage(ABC):
    """Abstract interface for task persistence backends."""

    @abstractmethod
    def load(self) -> list[Task]:
        """Load all persisted tasks."""

    @abstractmethod
    def save(self, tasks: list[Task]) -> None:
        """Persist the complete list of tasks."""


class InMemoryTaskStorage(TaskStorage):
    """Volatile in-memory storage backend, primarily useful for unit tests."""

    def __init__(self, initial_tasks: list[Task] | None = None) -> None:
        self._tasks: list[Task] = list(initial_tasks) if initial_tasks else []

    def load(self) -> list[Task]:
        # Return copies reconstructed via dict round-trip to avoid aliasing callers.
        return [Task.from_dict(task.to_dict()) for task in self._tasks]

    def save(self, tasks: list[Task]) -> None:
        self._tasks = [Task.from_dict(task.to_dict()) for task in tasks]


class JsonTaskStorage(TaskStorage):
    """JSON-file storage backend with atomic write protection.

    Design Choice:
        Writes are performed to a temporary file in the same directory and then
        moved into place with `os.replace()`. Because `os.replace()` is atomic on
        POSIX and Windows (when source and destination are on the same volume),
        an interrupted write will never leave a half-written, corrupted `tasks.json`.
    """

    def __init__(self, file_path: str | Path) -> None:
        self.file_path = Path(file_path)

    def load(self) -> list[Task]:
        if not self.file_path.exists():
            return []

        try:
            raw_text = self.file_path.read_text(encoding="utf-8")
        except OSError as exc:
            raise StorageError(
                f"Unable to read task file '{self.file_path}': {exc}"
            ) from exc

        if not raw_text.strip():
            return []

        try:
            payload = json.loads(raw_text)
        except json.JSONDecodeError as exc:
            raise StorageError(
                f"Task file '{self.file_path}' contains invalid JSON (line {exc.lineno}): "
                f"{exc.msg}. Fix or remove the file before continuing."
            ) from exc

        # Support both the versioned envelope {"version": 1, "tasks": [...]}
        # and a plain list [...] for backwards compatibility.
        if isinstance(payload, dict):
            raw_tasks = payload.get("tasks")
            if not isinstance(raw_tasks, list):
                raise StorageError(
                    f"Task file '{self.file_path}' has an invalid format: "
                    "'tasks' must be a JSON array."
                )
        elif isinstance(payload, list):
            raw_tasks = payload
        else:
            raise StorageError(
                f"Task file '{self.file_path}' must contain a JSON object or array."
            )

        tasks: list[Task] = []
        seen_ids: set[int] = set()
        for index, item in enumerate(raw_tasks):
            try:
                task = Task.from_dict(item)
            except ValidationError as exc:
                raise StorageError(
                    f"Invalid task entry at index {index} in '{self.file_path}': {exc}"
                ) from exc

            if task.id in seen_ids:
                raise StorageError(
                    f"Duplicate task ID {task.id} found in '{self.file_path}'."
                )
            seen_ids.add(task.id)
            tasks.append(task)

        return tasks

    def save(self, tasks: list[Task]) -> None:
        parent_dir = self.file_path.parent
        try:
            parent_dir.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            raise StorageError(
                f"Unable to create directory '{parent_dir}': {exc}"
            ) from exc

        envelope = {
            "version": SCHEMA_VERSION,
            "tasks": [task.to_dict() for task in tasks],
        }
        serialized = json.dumps(envelope, indent=2, ensure_ascii=False)

        temp_path: str | None = None
        try:
            with tempfile.NamedTemporaryFile(
                mode="w",
                encoding="utf-8",
                dir=parent_dir,
                prefix=f".{self.file_path.stem}_",
                suffix=".tmp",
                delete=False,
            ) as tmp_file:
                temp_path = tmp_file.name
                tmp_file.write(serialized)
                tmp_file.write("\n")
                tmp_file.flush()
                os.fsync(tmp_file.fileno())

            os.replace(temp_path, self.file_path)
            temp_path = None
        except OSError as exc:
            raise StorageError(
                f"Unable to save tasks to '{self.file_path}': {exc}"
            ) from exc
        finally:
            if temp_path and os.path.exists(temp_path):
                try:
                    os.remove(temp_path)
                except OSError:
                    pass
