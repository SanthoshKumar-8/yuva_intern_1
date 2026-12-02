"""Unit tests for domain models and validation rules."""

import unittest

from todo_app.exceptions import ValidationError
from todo_app.models import (
    MAX_DESCRIPTION_LENGTH,
    MAX_TITLE_LENGTH,
    Priority,
    Task,
)


class TestPriority(unittest.TestCase):
    def test_valid_shortcuts_and_case_insensitivity(self) -> None:
        self.assertEqual(Priority.from_str("low"), Priority.LOW)
        self.assertEqual(Priority.from_str("L"), Priority.LOW)
        self.assertEqual(Priority.from_str("medium"), Priority.MEDIUM)
        self.assertEqual(Priority.from_str("M"), Priority.MEDIUM)
        self.assertEqual(Priority.from_str("HIGH"), Priority.HIGH)
        self.assertEqual(Priority.from_str("h"), Priority.HIGH)

    def test_invalid_priority_raises_validation_error(self) -> None:
        with self.assertRaises(ValidationError):
            Priority.from_str("urgent")


class TestTaskModel(unittest.TestCase):
    def test_task_creation_normalizes_title_and_defaults(self) -> None:
        task = Task(id=1, title="  Buy   groceries  ")
        self.assertEqual(task.title, "Buy groceries")
        self.assertEqual(task.priority, Priority.MEDIUM)
        self.assertFalse(task.completed)
        self.assertIsNone(task.completed_at)

    def test_blank_title_raises_validation_error(self) -> None:
        with self.assertRaises(ValidationError):
            Task(id=1, title="   ")

    def test_title_exceeding_max_length_raises(self) -> None:
        with self.assertRaises(ValidationError):
            Task(id=1, title="x" * (MAX_TITLE_LENGTH + 1))

    def test_description_exceeding_max_length_raises(self) -> None:
        with self.assertRaises(ValidationError):
            Task(id=1, title="Valid", description="d" * (MAX_DESCRIPTION_LENGTH + 1))

    def test_invalid_id_raises_validation_error(self) -> None:
        for invalid_id in (0, -3, True):
            with self.subTest(invalid_id=invalid_id):
                with self.assertRaises(ValidationError):
                    Task(id=invalid_id, title="Valid")

    def test_due_date_validation(self) -> None:
        task = Task(id=1, title="Pay rent", due_date="2026-12-31")
        self.assertEqual(task.due_date, "2026-12-31")

        with self.assertRaises(ValidationError):
            Task(id=1, title="Pay rent", due_date="31-12-2026")

        with self.assertRaises(ValidationError):
            Task(id=1, title="Pay rent", due_date="2026-02-30")

    def test_mark_completed_and_pending_transitions(self) -> None:
        task = Task(id=1, title="Write tests")
        self.assertTrue(task.mark_completed())
        self.assertTrue(task.completed)
        first_timestamp = task.completed_at
        self.assertIsNotNone(first_timestamp)

        # Idempotent re-completion preserves the original timestamp.
        self.assertFalse(task.mark_completed())
        self.assertEqual(task.completed_at, first_timestamp)

        self.assertTrue(task.mark_pending())
        self.assertFalse(task.completed)
        self.assertIsNone(task.completed_at)
        self.assertFalse(task.mark_pending())

    def test_dict_round_trip(self) -> None:
        original = Task(
            id=4,
            title="Submit report",
            description="PDF + summary",
            priority=Priority.HIGH,
            due_date="2026-12-15",
            completed=True,
        )
        restored = Task.from_dict(original.to_dict())
        self.assertEqual(restored, original)

    def test_from_dict_missing_required_fields_raises(self) -> None:
        with self.assertRaises(ValidationError):
            Task.from_dict({"title": "Missing ID"})


if __name__ == "__main__":
    unittest.main()
