"""Unit tests for the TaskManager business-logic layer."""

import unittest

from todo_app.exceptions import StorageError, TaskNotFoundError, ValidationError
from todo_app.manager import TaskManager
from todo_app.models import Priority, Task
from todo_app.storage import InMemoryTaskStorage, TaskStorage


class FailingSaveStorage(TaskStorage):
    """Stub storage backend that succeeds on load but fails on save."""

    def __init__(self, initial: list[Task] | None = None) -> None:
        self._tasks = list(initial) if initial else []

    def load(self) -> list[Task]:
        return [Task.from_dict(t.to_dict()) for t in self._tasks]

    def save(self, tasks: list[Task]) -> None:
        raise StorageError("Simulated disk write failure.")


class TestTaskManager(unittest.TestCase):
    def setUp(self) -> None:
        self.storage = InMemoryTaskStorage()
        self.manager = TaskManager(self.storage)

    def test_add_and_monotonic_id_after_removal(self) -> None:
        t1 = self.manager.add_task("Task one")
        t2 = self.manager.add_task("Task two")
        self.assertEqual((t1.id, t2.id), (1, 2))

        self.manager.remove_task(1)
        t3 = self.manager.add_task("Task three")
        # ID 1 is not reused while ID 2 exists; next ID is 3.
        self.assertEqual(t3.id, 3)

    def test_get_nonexistent_task_raises(self) -> None:
        with self.assertRaises(TaskNotFoundError):
            self.manager.get_task(99)

    def test_filtering_and_sorting(self) -> None:
        self.manager.add_task("Low task", priority=Priority.LOW, due_date="2026-12-20")
        t_high = self.manager.add_task(
            "High task", priority=Priority.HIGH, due_date="2026-12-05"
        )
        t_med = self.manager.add_task("Medium task", priority=Priority.MEDIUM)
        self.manager.complete_task(t_med.id)

        pending = self.manager.list_tasks(status="pending", sort_by="priority")
        self.assertEqual([t.id for t in pending], [t_high.id, 1])

        completed = self.manager.list_tasks(status="completed")
        self.assertEqual([t.id for t in completed], [t_med.id])

        by_due = self.manager.list_tasks(sort_by="due_date")
        self.assertEqual([t.id for t in by_due], [t_high.id, 1, t_med.id])

    def test_invalid_filter_or_sort_raises(self) -> None:
        with self.assertRaises(ValidationError):
            self.manager.list_tasks(status="archived")
        with self.assertRaises(ValidationError):
            self.manager.list_tasks(sort_by="unknown")

    def test_complete_reopen_and_clear_completed(self) -> None:
        task = self.manager.add_task("Finish README")
        updated, changed = self.manager.complete_task(task.id)
        self.assertTrue(changed)
        self.assertTrue(updated.completed)

        _, changed_again = self.manager.complete_task(task.id)
        self.assertFalse(changed_again)

        reopened, changed_reopen = self.manager.reopen_task(task.id)
        self.assertTrue(changed_reopen)
        self.assertFalse(reopened.completed)

        self.manager.complete_task(task.id)
        self.assertEqual(self.manager.clear_completed(), 1)
        self.assertEqual(self.manager.list_tasks(), [])

    def test_update_task_fields_and_clear_due_date(self) -> None:
        task = self.manager.add_task(
            "Initial", priority="low", due_date="2026-12-30"
        )
        updated = self.manager.update_task(
            task.id,
            title="Updated title",
            priority="high",
            due_date=None,
        )
        self.assertEqual(updated.title, "Updated title")
        self.assertEqual(updated.priority, Priority.HIGH)
        self.assertIsNone(updated.due_date)

    def test_summary_counts(self) -> None:
        self.manager.add_task("A", priority=Priority.HIGH)
        t2 = self.manager.add_task("B", priority=Priority.HIGH)
        self.manager.add_task("C", priority=Priority.LOW)
        self.manager.complete_task(t2.id)

        self.assertEqual(
            self.manager.get_summary(),
            {
                "total": 3,
                "pending": 2,
                "completed": 1,
                "high_priority_pending": 1,
            },
        )

    def test_failed_save_preserves_in_memory_state(self) -> None:
        failing_storage = FailingSaveStorage([Task(id=1, title="Existing")])
        manager = TaskManager(failing_storage)

        with self.assertRaises(StorageError):
            manager.complete_task(1)
        self.assertFalse(manager.get_task(1).completed)

        with self.assertRaises(StorageError):
            manager.add_task("Should not persist")
        self.assertEqual(len(manager.list_tasks()), 1)


if __name__ == "__main__":
    unittest.main()
