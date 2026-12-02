"""Integration tests for the interactive CLI and argparse subcommands."""

import io
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

import main
from todo_app.cli import TodoCLI
from todo_app.manager import TaskManager
from todo_app.storage import InMemoryTaskStorage


def _run_interactive_session(inputs: list[str]) -> tuple[int, str, TaskManager]:
    """Drive `TodoCLI` with scripted input lines and capture its output."""
    iterator = iter(inputs)

    def fake_input(_prompt: str) -> str:
        try:
            return next(iterator)
        except StopIteration as exc:
            raise EOFError from exc

    buffer = io.StringIO()
    manager = TaskManager(InMemoryTaskStorage())
    cli = TodoCLI(manager, input_fn=fake_input, output_stream=buffer)
    exit_code = cli.run()
    return exit_code, buffer.getvalue(), manager


class TestTodoCLI(unittest.TestCase):
    def test_add_view_complete_and_remove_workflow(self) -> None:
        inputs = [
            "1",            # Add task
            "",             # Invalid blank title -> triggers validation message
            "Study Python", # Valid title
            "Chapter 5",    # Description
            "h",            # Priority high
            "2026-12-25",   # Due date
            "2",            # View tasks
            "a",            # Filter all
            "i",            # Sort by ID
            "3",            # Mark completed
            "abc",          # Invalid non-integer ID -> prompts again
            "999",          # Non-existent ID -> error message, returns to menu
            "6",            # Remove task
            "1",            # Task ID 1
            "y",            # Confirm deletion
            "0",            # Exit
        ]
        exit_code, output, manager = _run_interactive_session(inputs)
        self.assertEqual(exit_code, 0)
        self.assertIn("Added task #1: 'Study Python' [high].", output)
        self.assertIn("Study Python", output)
        self.assertIn("Invalid input: please enter a positive whole number", output)
        self.assertIn("Error: No task found with ID 999.", output)
        self.assertIn("Removed task #1: 'Study Python'.", output)
        self.assertEqual(manager.list_tasks(), [])

    def test_cancel_operation_returns_to_menu(self) -> None:
        inputs = [
            "1",   # Add task
            "c",   # Cancel immediately
            "0",   # Exit
        ]
        exit_code, output, manager = _run_interactive_session(inputs)
        self.assertEqual(exit_code, 0)
        self.assertIn("Action cancelled.", output)
        self.assertEqual(manager.list_tasks(), [])

    def test_invalid_menu_choice_and_eof_exit(self) -> None:
        inputs = ["99"]  # Next read hits EOFError cleanly
        exit_code, output, _ = _run_interactive_session(inputs)
        self.assertEqual(exit_code, 0)
        self.assertIn("Invalid selection '99'", output)
        self.assertIn("Goodbye!", output)

    def test_keyboard_interrupt_inside_prompt_cancels_action(self) -> None:
        calls = 0

        def interrupting_input(_prompt: str) -> str:
            nonlocal calls
            calls += 1
            if calls == 1:
                return "1"
            if calls == 2:
                raise KeyboardInterrupt
            return "0"

        buffer = io.StringIO()
        manager = TaskManager(InMemoryTaskStorage())
        cli = TodoCLI(manager, input_fn=interrupting_input, output_stream=buffer)
        exit_code = cli.run()
        self.assertEqual(exit_code, 0)
        self.assertIn("Action cancelled.", buffer.getvalue())


class TestMainSubcommands(unittest.TestCase):
    def test_one_shot_cli_lifecycle(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            db_path = Path(tmp_dir) / "cli_tasks.json"
            stdout = io.StringIO()
            with redirect_stdout(stdout):
                self.assertEqual(
                    main.main(["--file", str(db_path), "add", "Deploy app", "-p", "high"]),
                    0,
                )
                self.assertEqual(
                    main.main(["--file", str(db_path), "done", "1"]),
                    0,
                )
                self.assertEqual(
                    main.main(["--file", str(db_path), "list", "--status", "completed"]),
                    0,
                )
                self.assertEqual(
                    main.main(["--file", str(db_path), "remove", "1"]),
                    0,
                )

            text = stdout.getvalue()
            self.assertIn("Added task #1: 'Deploy app' [high].", text)
            self.assertIn("marked as completed", text)
            self.assertIn("[x] Done", text)
            self.assertIn("Removed task #1", text)


if __name__ == "__main__":
    unittest.main()
