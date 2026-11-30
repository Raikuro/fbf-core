"""Exception hierarchy for the persistence layer."""

class RepositoryError(Exception):
    """Base class for all persistence-related errors."""

class StudyNotFoundError(RepositoryError):
    """Raised when an experiment is not found."""

class PlanNotFoundError(RepositoryError):
    """Raised when a research plan is not found."""

class ResultsNotFoundError(RepositoryError):
    """Raised when execution results are not found."""

class DuplicateStudyError(RepositoryError):
    """Raised when an experiment name/revision already exists."""

class PersistenceError(RepositoryError):
    """Raised for general database constraint or operational failures."""

class ExecutionInProgressError(PersistenceError):
    """Raised when an execution attempt is already active for a plan."""

class StaleExecutionAttemptError(PersistenceError):
    """Raised when a writer presents an attempt token that is no longer current."""

class CorruptedDatabaseError(RepositoryError):
    """Raised when the database schema or data is structurally invalid."""

class ReconstructionContextError(RepositoryError):
    """Raised when context-based reconstruction fails."""

class UnsupportedSerializationError(RepositoryError):
    """Raised when a codec fails to serialize or deserialize."""


class PersistedPolicyNotExecutableError(RepositoryError):
    """Raised when execution is attempted with a data-only persisted policy."""
