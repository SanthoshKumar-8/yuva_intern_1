# Simplified To-Do List Manager (Python CLI)

A modular, self-contained command-line To-Do List Manager built with the Python standard library. It supports both an interactive menu-driven terminal interface and optional one-shot CLI subcommands, with atomic JSON persistence and comprehensive input validation.

---

## Features

- **Core Task Management**: Add, view (filter by status/priority and sort by ID, priority, or due date), mark as completed, reopen, edit, inspect details, remove, and clear completed tasks.
- **Interactive & Scriptable Modes**: Run `python main.py` for an interactive menu loop, or pass subcommands (`add`, `list`, `done`, `reopen`, `remove`, `detail`, `clear`) for quick terminal usage.
- **Persistent Storage**: Automatically saves tasks to `tasks.json` (or a custom path via `--file`) using atomic file replacement so interrupted writes never corrupt existing data.
- **Robust Error Handling**: Validates empty/oversized titles, priority values, `YYYY-MM-DD` due dates, non-numeric or missing IDs, corrupted JSON files, and `Ctrl+C` / `EOF` signals cleanly.
- **Zero External Dependencies**: Uses only the Python standard library (`dataclasses`, `enum`, `abc`, `json`, `argparse`, `pathlib`, `tempfile`, `unittest`).

---

## Project Architecture & Module Outline

The application follows a layered architecture separating presentation, business logic, domain models, and persistence:

```text
todo_cli_manager/
├── main.py                  # Entry point & argparse subcommand router
├── todo_app/
│   ├── __init__.py          # Package exports
│   ├── __main__.py          # Enables `python -m todo_app`
│   ├── exceptions.py        # Domain & storage exception hierarchy
│   ├── models.py            # Task dataclass, Priority enum, field validators
│   ├── storage.py           # TaskStorage ABC, JsonTaskStorage, InMemoryTaskStorage
│   ├── manager.py           # TaskManager service layer (CRUD, filtering, sorting)
│   └── cli.py               # TodoCLI interactive controller & table formatting
├── tests/
│   ├── __init__.py
│   ├── test_models.py       # Unit tests for Task & Priority validation
│   ├── test_storage.py      # Unit tests for JSON persistence & error recovery
│   ├── test_manager.py      # Unit tests for TaskManager business rules
│   └── test_cli.py          # Integration tests for interactive & one-shot CLI
└── README.md
```

### Key Classes & Responsibilities

| Module | Symbol | Responsibility |
| :--- | :--- | :--- |
| `todo_app/exceptions.py` | `TodoAppError`, `ValidationError`, `TaskNotFoundError`, `StorageError` | Structured error hierarchy decoupling domain errors from terminal printing. |
| `todo_app/models.py` | `Priority`, `Task` | Domain entity with `__post_init__` invariant enforcement, state transitions (`mark_completed`, `mark_pending`), and dict serialization. |
| `todo_app/storage.py` | `TaskStorage`, `JsonTaskStorage`, `InMemoryTaskStorage` | Abstract persistence contract (`load`, `save`), atomic JSON file writer (`os.replace`), and an in-memory backend for testing. |
| `todo_app/manager.py` | `TaskManager` | Application service managing monotonic task IDs, CRUD operations, filtering/sorting, summary metrics, and rollback-safe commits. |
| `todo_app/cli.py` | `TodoCLI`, `format_task_table`, `format_task_detail` | Menu loop, dispatch table, validated user prompts with cancellation support (`c`), and aligned ASCII table rendering. |
| `main.py` | `build_parser`, `main` | Parses CLI flags/subcommands, wires `JsonTaskStorage` -> `TaskManager` -> `TodoCLI`, and handles startup errors gracefully. |

---

## Application Logic: Flow Diagram & Pseudo-Code

### Flow Diagram

```mermaid
flowchart TD
    A["Start (main.py)"] --> B["Parse CLI args (--file, subcommand)"]
    B --> C["Initialize JsonTaskStorage & TaskManager.reload()"]
    C -->|StorageError| Z["Print Startup Error & Exit (1)"]
    C -->|OK| D{"Subcommand provided?"}
    D -->|Yes| E["Execute one-shot command (add/list/done/reopen/remove/clear/detail)"]
    E -->|TodoAppError| F["Print Error & Exit (1)"]
    E -->|OK| G["Print result & Exit (0)"]
    D -->|No| H["Start TodoCLI.run() loop"]
    H --> I["Print summary bar & numbered menu"]
    I --> J["Read user selection"]
    J -->|0 / quit / EOF / Ctrl+C| K["Print Goodbye & Exit (0)"]
    J -->|Unknown choice| L["Display valid range & loop"]
    L --> I
    J -->|1..8 or alias| M["Dispatch to handler (add/view/done/reopen/edit/remove/clear/detail)"]
    M --> N["Validate user input in loop ('c' cancels)"]
    N -->|OperationCancelled| O["Print 'Action cancelled'"]
    N -->|Valid input| P["Call TaskManager -> validate & persist atomically"]
    P -->|TodoAppError| Q["Print friendly error message"]
    P -->|Success| R["Print confirmation / formatted table"]
    O --> I
    Q --> I
    R --> I
```

### Pseudo-Code

```text
FUNCTION main(argv):
    args = parse_arguments(argv)
    storage = JsonTaskStorage(args.file)
    TRY:
        manager = TaskManager(storage)   // loads tasks & computes next monotonic ID
    CATCH TodoAppError as err:
        PRINT err TO stderr
        RETURN 1

    IF args.command IS NOT NONE:
        TRY:
            RETURN run_subcommand(args, manager)
        CATCH TodoAppError as err:
            PRINT err TO stderr
            RETURN 1

    cli = TodoCLI(manager)
    RETURN cli.run()

FUNCTION TodoCLI.run():
    PRINT welcome banner
    WHILE TRUE:
        summary = manager.get_summary()
        PRINT summary + menu options (1..8, 0 to exit)
        choice = READ input (on EOF or Ctrl+C -> PRINT "Goodbye!" and RETURN 0)

        IF choice IN {"0", "q", "quit", "exit"}:
            PRINT "Goodbye!"
            RETURN 0

        handler = actions_dispatch_table.get(choice)
        IF handler IS NONE:
            PRINT invalid selection message
            CONTINUE

        TRY:
            CALL handler()
                -> Prompt for fields/ID in validation loop (allow 'c' to cancel)
                -> Call TaskManager method (creates/updates candidate list, saves atomically, commits)
                -> Print formatted feedback or task table
        CATCH OperationCancelled:
            PRINT "Action cancelled."
        CATCH TodoAppError as err:
            PRINT "Error: " + err
```

---

## Design Decisions & Rationale

1. **Layered Separation of Concerns (`models` -> `storage` -> `manager` -> `cli`)**:
   Keeping `TaskManager` free of `input()`/`print()` calls and file-format details allows the same business logic to serve the interactive menu, one-shot `argparse` commands, and automated unit tests.
2. **Storage Abstraction (`TaskStorage` ABC) & Atomic Writes**:
   `TaskManager` depends on the `TaskStorage` interface rather than `json` directly (Dependency Inversion). `JsonTaskStorage.save()` writes to a temporary file in the same directory, flushes + `fsync`s it, and swaps it via `os.replace()` so a crash mid-write cannot corrupt `tasks.json`.
3. **Fail-Safe In-Memory Commits**:
   Before mutating `self._tasks`, `TaskManager` builds a validated candidate list and calls `storage.save(candidate)` first. If saving fails (`StorageError`), the in-memory list remains synchronized with disk.
4. **Monotonic Task IDs**:
   Deleting task `#1` when task `#2` exists does not renumber `#2` to `#1` or reuse `#1` immediately (`next_id = max_id + 1`). Stable IDs prevent users from accidentally completing or deleting the wrong task.
5. **Dataclass Validation at Construction (`__post_init__`)**:
   Every `Task` validates and normalizes its fields upon instantiation, ensuring invalid data cannot enter memory either from interactive input or from a manually edited JSON file.
6. **Injectable I/O Streams in `TodoCLI`**:
   Accepting `input_fn` and `output_stream` in `TodoCLI.__init__` enables deterministic end-to-end testing of interactive workflows without fragile subprocess pty wrappers.

---

## Requirements & How to Run

### Prerequisites

- **Python 3.10+** (verified on Python 3.14; no third-party packages required).

### 1. Interactive Mode (Recommended)

From the project root directory:

```bash
python main.py
```

Or run as a module:

```bash
python -m todo_app
```

To use a custom storage file:

```bash
python main.py --file my_tasks.json
```

### 2. One-Shot CLI Commands

You can also perform actions directly from the terminal:

```bash
# Add tasks
python main.py add "Prepare project report" -d "Include flow diagram" -p high --due 2026-12-20
python main.py add "Buy coffee beans" -p low

# List tasks (with optional filters and sorting)
python main.py list
python main.py list --status pending --sort priority

# Mark a task completed or reopen it
python main.py done 1
python main.py reopen 1

# View full task details
python main.py detail 1

# Remove a task or clear all completed tasks
python main.py remove 2
python main.py clear
```

---

## Testing Guide

### Automated Test Suite

Run all 30 unit and integration tests using Python's built-in `unittest` runner:

```bash
python -m unittest discover -s tests -v
```

### Manual Test Scenarios

Use the following scenarios to verify functionality and error handling manually:

1. **Core Happy Path (Add -> View -> Complete -> Persistence)**:
   - Run `python main.py`.
   - Choose `1` (`Add`), enter title `"Submit Week 1 Deliverable"`, description `"Zip archive + README"`, priority `high`, due date `2026-12-10`.
   - Choose `2` (`View`), filter `a` (all), sort `i` (id). Verify the task appears with `[ ] Todo`, `HIGH`, and `2026-12-10`.
   - Choose `3` (`Mark completed`), enter `1`. Verify confirmation message and summary count updates (`Pending: 0 | Completed: 1`).
   - Exit (`0`) and restart `python main.py`. Choose `2` (`View`) and confirm task `#1` is still `[x] Done` (persisted in `tasks.json`).

2. **Input Validation & Cancellation Recovery**:
   - Choose `1` (`Add`). Press Enter on Title (blank) -> verify error `"Task title cannot be empty."` and prompt repeats.
   - Enter `"Test invalid date"`, press Enter for description, enter `urgent` for priority -> verify error and re-prompt; enter `m` -> accepted.
   - Enter `31-12-2026` for due date -> verify error explaining `YYYY-MM-DD`; enter `c` -> verify `"Action cancelled."` returns cleanly to the main menu without adding a partial task.

3. **Invalid ID & Missing Task Handling**:
   - Choose `6` (`Remove`). Enter `abc` -> verify prompt asks for a positive whole number.
   - Enter `999` -> verify `"Error: No task found with ID 999."` returns safely to the menu.
   - Enter a valid ID and type `n` at `[y/N]` -> verify `"Deletion cancelled."` leaves the task intact.

4. **Corrupted Storage File Handling**:
   - Open `tasks.json` and temporarily replace its contents with `{broken json`.
   - Run `python main.py`. Verify the app exits cleanly with a clear `Startup Error` explaining the JSON parse issue instead of crashing with a traceback or overwriting the file.
   - Delete or restore `tasks.json` afterwards.
