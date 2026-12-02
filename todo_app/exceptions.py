"""Custom exception hierarchy for the To-Do List Manager.

Design Choice:
    Defining a dedicated exception hierarchy rooted in `TodoAppError` decouples
    domain and persistence errors from the CLI layer. Business-logic classes
    raise structured exceptions instead of printing directly to stdout, which
    makes the core modules reusable in tests, scripts, or future UIs.
"""


class TodoAppError(Exception):
    """Base exception for all application-specific errors."""


class ValidationError(TodoAppError):
    """Raised when user-supplied data violates task field constraints."""


class TaskNotFoundError(TodoAppError):
    """Raised when an operation targets a task ID that does not exist."""


class StorageError(TodoAppError):
    """Raised when reading from or writing to persistent storage fails."""
