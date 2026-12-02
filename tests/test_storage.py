"""Unit tests for JSON persistence and error recovery."""

import json
import tempfile
import unittest
from pathlib import Path

from todo_app.exceptions import StorageError
from todo_app.models import Priority, Task
from todo_app.storage import JsonTaskStorage


class TestJsonTaskStorage(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.storage_path = Path(self.temp_dir.name) / "tasks.json"
        self.storage = JsonTaskStorage(self.storage_path)

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    def test_load_missing_or_empty_file_returns_empty_list(self) -> None:
        self.assertEqual(self.storage.load(), [])
        self.storage_path.write_text("   \n", encoding="utf-8")
        self.assertEqual(self.storage.load(), [])

    def test_save_and_load_round_trip(self) -> None:
        tasks = [
            Task(id=1, title="First", priority=Priority.HIGH, due_date="2026-12-10"),
            Task(id=2, title="Second", completed=True),
        ]
        self.storage.save(tasks)
        loaded = self.storage.load()
        self.assertEqual(loaded, tasks)

    def test_load_supports_plain_json_array(self) -> None:
        raw = [{"id": 1, "title": "Legacy format", "priority": "low"}]
        self.storage_path.write_text(json.dumps(raw), encoding="utf-8")
        loaded = self.storage.load()
        self.assertEqual(len(loaded), 1)
        self.assertEqual(loaded[0].title, "Legacy format")
        self.assertEqual(loaded[0].priority, Priority.LOW)

    def test_corrupted_json_raises_storage_error(self) -> None:
        self.storage_path.write_text("{not valid json", encoding="utf-8")
        with self.assertRaises(StorageError):
            self.storage.load()

    def test_duplicate_ids_raise_storage_error(self) -> None:
        payload = {
            "version": 1,
            "tasks": [
                {"id": 1, "title": "Task A"},
                {"id": 1, "title": "Task B"},
            ],
        }
        self.storage_path.write_text(json.dumps(payload), encoding="utf-8")
        with self.assertRaises(StorageError):
            self.storage.load()

    def test_invalid_task_entry_raises_storage_error(self) -> None:
        payload = {"version": 1, "tasks": [{"id": 1, "title": ""}]}
        self.storage_path.write_text(json.dumps(payload), encoding="utf-8")
        with self.assertRaises(StorageError):
            self.storage.load()


if __name__ == "__main__":
    unittest.main()
