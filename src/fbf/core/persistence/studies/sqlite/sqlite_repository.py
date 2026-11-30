"""SQLite repository implementation.

Implements the v0.4 SQLite persistence adapter.

Uses the ReconstructionContext pattern for safe reconstruction.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
import uuid
from collections import OrderedDict
from collections.abc import Iterator, Mapping, Sequence
from contextlib import contextmanager, suppress
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from enum import StrEnum
from typing import TYPE_CHECKING, Any, Protocol

from .errors import (
    CorruptedDatabaseError,
    DuplicateStudyError,
    ExecutionInProgressError,
    PersistenceError,
    PlanNotFoundError,
    ReconstructionContextError,
    ResultsNotFoundError,
    StaleExecutionAttemptError,
    StudyNotFoundError,
    UnsupportedSerializationError,
)
from .policy_data import (
    allocation_policy_from_parameters,
    withdrawal_policy_from_parameters,
)
from .schema import ALL_DDL, SCHEMA_VERSION

JSONScalar = None | bool | int | float | str
JSONValue = JSONScalar | Mapping[str, JSONScalar]


class PolicyKind(StrEnum):
    ALLOCATION = "allocation"
    WITHDRAWAL = "withdrawal"


def utc_now_iso() -> str:
    """Return UTC timestamp in ISO format with Z suffix."""
    return datetime.now(UTC).isoformat().replace("+00:00", "Z")


def generate_uuid() -> str:
    """Generate a deterministic UUID for entity IDs."""
    return str(uuid.uuid4())


def generate_hash(content: str) -> str:
    """Generate SHA-256 hash of content."""
    return hashlib.sha256(content.encode("utf-8")).hexdigest()


def serialize_decimal(value: Any) -> str:
    """Serialize Decimal to string preserving precision."""
    return str(value)


def deserialize_decimal(value: str) -> Any:
    """Deserialize string to Decimal."""
    from decimal import Decimal
    return Decimal(value)


def to_json_scalar(value: Any) -> str:
    """Convert value to JSONScalar string representation."""
    if value is None:
        return "null"
    elif isinstance(value, bool):
        return "true" if value else "false"
    elif isinstance(value, (int, float)):
        return str(value)
    elif isinstance(value, str):
        return json.dumps(value, ensure_ascii=False)
    else:
        raise TypeError(f"Value {value} cannot be serialized to JSONScalar")


def from_json_scalar(value: str) -> Any:
    """Convert JSONScalar string representation to Python value."""
    if value == "null":
        return None
    elif value == "true":
        return True
    elif value == "false":
        return False
    elif value.replace('.', '', 1).isdigit() or value.startswith('-'):
        try:
            if '.' in value or 'e' in value.lower():
                return float(value)
            else:
                return int(value)
        except ValueError:
            return value
    elif (value.startswith('"') and value.endswith('"')) or (
        value.startswith("'") and value.endswith("'")
    ):
        return value[1:-1]
    else:
        raise ValueError(f"Value {value} cannot be deserialized from JSONScalar")


def to_canonical_json(data: Mapping[str, Any]) -> str:
    """Convert dict to canonical JSON with sorted keys and compact separators."""
    return json.dumps(data, sort_keys=True, separators=(',', ':'))


def from_canonical_json(data: str) -> dict[str, Any]:
    """Parse canonical JSON string to dict with validation."""
    result = json.loads(data)
    assert isinstance(result, dict)
    return result


def _fallback_allocation_params(policy: Any) -> dict[str, Any]:
    """Encode an allocation policy when no registered codec is available.

    Mirrors ``AllocationPolicyCodec.dump``: explicit multi-asset policies
    serialize their ``allocations`` mapping, while legacy policies serialize
    the scalar ``equity_allocation``. This prevents an explicit policy (whose
    ``equity_allocation`` is ``None``) from being written as the string
    ``"None"``.
    """
    allocations = getattr(policy, "allocations", None)
    if allocations:
        items = allocations.items() if isinstance(allocations, Mapping) else allocations
        return {"allocations": {str(asset_id): str(weight) for asset_id, weight in items}}
    return {"equity_allocation": str(getattr(policy, "equity_allocation", "1.0"))}


def _serialize_policy(
    policy: Any,
    policy_kind: PolicyKind,
    context: PersistenceReconstructionContext,
) -> tuple[str, dict[str, Any]]:
    """Serialize a policy to ``(policy_type, params_dict)`` for storage.

    Mirrors the serialization logic used by ``SQLiteRepository._save_policy``:
    a registered codec is tried first, then the standard-policy fallback.
    """
    from fbf.core.domain.policies.allocation_policy import AllocationPolicy
    from fbf.core.domain.policies.withdrawal_policy import WithdrawalPolicy

    for (kind, _ptype), codec in context.policy_codecs.items():
        if kind == policy_kind.value:
            try:
                candidate = dict(codec.dump(policy))
                return codec.policy_type, candidate
            except (TypeError, ValueError):
                continue

    if policy_kind == PolicyKind.ALLOCATION:
        if isinstance(policy, AllocationPolicy):
            return "AllocationPolicy", _fallback_allocation_params(policy)
        raise UnsupportedSerializationError(
            f"Unsupported allocation policy type: {type(policy).__name__}"
        )
    if isinstance(policy, WithdrawalPolicy):
        return "WithdrawalPolicy", {
            "withdrawal_rate": str(getattr(policy, "withdrawal_rate", "0.04"))
        }
    raise UnsupportedSerializationError(
        f"Unsupported withdrawal policy type: {type(policy).__name__}"
    )


# Fields that determine the actual simulation and therefore MUST match for a
# logically deleted experiment to be considered semantically equivalent. These
# are explicitly enumerable so that no field is silently ignored.
_DETERMINISTIC_EXPERIMENT_FIELDS = (
    "name",
    "revision",
    "description",
    "horizon_months",
    "initial_wealth",
    "initial_wealth_currency",
    "allocation_policies",
    "withdrawal_policies",
    "cohort_start_dates",
)

# Non-deterministic / execution-specific fields that are deliberately EXCLUDED
# from the equivalence comparison, and why:
#   - experiment_id / plan_id / result_id : storage-generated UUIDs, unrelated to
#     the simulation's content.
#   - created_at / updated_at / deleted_at / executed_at : wall-clock provenance,
#     never part of a deterministic definition.
#   - duration_seconds / execution_time_seconds : measurement noise.
#   - simulation_results / monthly data : outputs, not configuration.
_NON_DETERMINISTIC_FIELDS_DOC = (
    "experiment_id, plan_id, result_id (storage UUIDs); "
    "created_at, updated_at, deleted_at, executed_at (wall-clock provenance); "
    "duration_seconds, execution_time_seconds (measurement noise); "
    "simulation results and per-month timelines (outputs, not configuration)."
)


def _experiment_snapshot_from_object(
    identity: ExperimentIdentity,
    experiment: ExperimentDefinition,
    context: PersistenceReconstructionContext,
) -> dict[str, Any]:
    """Build a deterministic canonical snapshot of an in-memory experiment."""
    allocation_policies = tuple(
        (ptype, to_canonical_json(params))
        for ptype, params in (
            _serialize_policy(p, PolicyKind.ALLOCATION, context)
            for p in experiment.allocation_policies
        )
    )
    withdrawal_policies = tuple(
        (ptype, to_canonical_json(params))
        for ptype, params in (
            _serialize_policy(p, PolicyKind.WITHDRAWAL, context)
            for p in experiment.withdrawal_policies
        )
    )
    return {
        "name": identity.name,
        "revision": identity.revision,
        "description": experiment.description,
        "horizon_months": experiment.horizon_months,
        "initial_wealth": serialize_decimal(experiment.initial_wealth.amount),
        "initial_wealth_currency": experiment.initial_wealth.currency.value,
        "allocation_policies": allocation_policies,
        "withdrawal_policies": withdrawal_policies,
        "cohort_start_dates": tuple(
            sorted(c.start_date.isoformat() for c in experiment.cohorts)
        ),
    }


def _experiment_snapshot_from_rows(
    identity: ExperimentIdentity,
    row: Sequence[Any],
    allocation_policies: Sequence[tuple[str, str]],
    withdrawal_policies: Sequence[tuple[str, str]],
    cohort_start_dates: Sequence[str],
) -> dict[str, Any]:
    """Build a deterministic canonical snapshot from stored experiment rows."""
    (
        experiment_id,
        name,
        revision,
        description,
        dataset_identifier,
        horizon_months,
        initial_wealth,
        initial_wealth_currency,
    ) = row
    return {
        "name": identity.name,
        "revision": identity.revision,
        "description": description,
        "horizon_months": horizon_months,
        "initial_wealth": initial_wealth,
        "initial_wealth_currency": initial_wealth_currency,
        "allocation_policies": tuple(allocation_policies),
        "withdrawal_policies": tuple(withdrawal_policies),
        "cohort_start_dates": tuple(sorted(cohort_start_dates)),
    }


def experiments_semantically_equivalent(
    identity_a: ExperimentIdentity,
    experiment_a: ExperimentDefinition,
    identity_b: ExperimentIdentity,
    experiment_b: ExperimentDefinition,
    context: PersistenceReconstructionContext,
) -> bool:
    """Return True if two experiments are deterministically semantically equivalent.

    Compares every field that determines the actual simulation — natural
    identity ``(name, revision)``, description, dataset identifier, horizon,
    initial wealth, serialized allocation/withdrawal policies in index order,
    and cohort start dates. Timestamps, storage UUIDs, and execution outputs
    are intentionally excluded (see ``_NON_DETERMINISTIC_FIELDS_DOC``).

    Parameters
    ----------
    identity_a / identity_b:
        Natural identities ``(name, revision)`` of the two experiments.
    experiment_a / experiment_b:
        The experiment definitions being compared.
    context:
        Persistence reconstruction context providing policy codecs.

    Returns
    -------
    bool
        True if the two experiments are equivalent except for explicitly
        identified non-deterministic fields.
    """
    snapshot_a = _experiment_snapshot_from_object(identity_a, experiment_a, context)
    snapshot_b = _experiment_snapshot_from_object(identity_b, experiment_b, context)
    return snapshot_a == snapshot_b


if TYPE_CHECKING:
    from fbf.core.domain.model.asset import AssetClass
    from fbf.core.domain.model.dataset import Dataset
    from fbf.core.execution.pipeline.simulation import SimulationResult
    from fbf.core.execution.result import ResearchExecutionResult
    from fbf.core.study.internal.experiment.definition import ExperimentDefinition
    from fbf.core.study.plan import ResearchPlan


@dataclass(frozen=True)
class ExperimentIdentity:
    """Identity for experiment persistence."""
    name: str
    revision: str


@dataclass(frozen=True)
class ExecutionAttempt:
    """Snapshot of one incremental execution attempt."""
    result_id: str
    plan_id: str
    attempt_id: str
    status: str
    expected_units: int
    completed_units: int
    success_count: int
    failure_count: int
    executed_at: str
    updated_at: str
    error: str | None


class DatasetLoader(Protocol):
    """Protocol for loading the canonical dataset."""
    def load(self) -> Dataset: ...


class PolicyCodec(Protocol):
    """Protocol for encoding/decoding policy parameters."""
    policy_type: str
    policy_kind: PolicyKind

    def dump(self, policy: Any) -> Mapping[str, JSONValue]: ...
    def load(self, parameters: Mapping[str, JSONValue]) -> Any: ...


@dataclass(frozen=True)
class SerializedSimulationResult:
    """Carrier for serialized simulation result components."""
    statistics_payload_json: str
    monthly_payloads_json: tuple[str, ...]


class SimulationResultCodec(Protocol):
    """Protocol for encoding/decoding simulation results."""

    def dump(self, result: SimulationResult) -> SerializedSimulationResult: ...

    def load(
        self, statistics_payload_json: str, monthly_payloads_json: Sequence[str]
    ) -> SimulationResult: ...


@dataclass(frozen=True)
class PersistenceReconstructionContext:
    """Context providing reconstruction capabilities for persistence."""
    dataset_loader: DatasetLoader
    policy_codecs: Mapping[tuple[str, str], PolicyCodec]
    simulation_result_codec: SimulationResultCodec


def validate_context(context: PersistenceReconstructionContext) -> None:
    """Validate context has all required reconstruction capabilities."""
    if not context.dataset_loader:
        raise ReconstructionContextError("Dataset loader is required")

    if not context.policy_codecs:
        raise ReconstructionContextError("Policy codecs are required")

    if not context.simulation_result_codec:
        raise ReconstructionContextError("Simulation result codec is required")


def _compute_portfolio_value(monthly_payload: Mapping[str, Any]) -> str:
    """Value holdings at their month's market index levels.

    Portfolio value is the sum of ``units * index_levels[asset_class_id]``.
    Decimal arithmetic is used end to end; the result is formatted without
    exponent notation.
    """
    holdings = monthly_payload.get("portfolio_holdings", [])
    index_levels = monthly_payload.get("market_snapshot", {}).get(
        "index_levels", {}
    )
    total = Decimal("0")
    for holding in holdings:
        asset_class_id = holding["asset_class_id"]
        if asset_class_id not in index_levels:
            raise PersistenceError(
                f"Missing index level for asset class {asset_class_id!r}"
            )
        total += Decimal(str(holding["units"])) * Decimal(
            str(index_levels[asset_class_id])
        )
    return format(total, "f")


def _compute_withdrawal_amount(monthly_payload: Mapping[str, Any]) -> str:
    """Return the nominal withdrawal amount from a monthly payload.

    The persisted WithdrawalDecision stores its nominal amount as a string
    to preserve Decimal precision. ``0`` is returned when no decision exists.
    """
    decision = monthly_payload.get("withdrawal_decision")
    if decision is None:
        return "0"
    if not isinstance(decision, Mapping):
        raise PersistenceError(
            "Malformed withdrawal_decision payload: expected a mapping"
        )
    nominal = decision.get("nominal_amount")
    if not isinstance(nominal, Mapping) or "amount" not in nominal:
        raise PersistenceError(
            "Malformed withdrawal_decision payload: missing nominal amount"
        )
    return str(nominal["amount"])


def _compute_linear_percentile(sorted_values: list[float], p: float) -> float:
    """Compute percentile using linear interpolation (numpy 'linear' default).

    Given a sorted list of values and a percentile p in [0, 100],
    computes the interpolated value at rank = (p / 100) * (n - 1).

    For p=0 returns the minimum; for p=100 returns the maximum.
    """
    n = len(sorted_values)
    if n == 0:
        return 0.0
    if n == 1:
        return sorted_values[0]
    rank = (p / 100.0) * (n - 1)
    lower = int(rank)
    if lower >= n - 1:
        return sorted_values[-1]
    fraction = rank - lower
    return sorted_values[lower] + fraction * (sorted_values[lower + 1] - sorted_values[lower])


class SQLiteRepository:
    """SQLite persistence adapter implementing v0.4 specifications.

    Exposes the public API defined in Section 12.3 and implements
    all requirements from the Infrastructure SQLite Persistence v0.4 spec.
    """

    def __init__(self, db_path: str) -> None:
        self.db_path = db_path
        self._initialize_schema()

    def _open_connection(self, timeout: int = 5) -> sqlite3.Connection:
        """Open a SQLite connection with the required pragmas."""
        try:
            conn = sqlite3.connect(self.db_path, timeout=timeout)
        except sqlite3.Error as exc:
            raise PersistenceError(f"Database connection failed: {exc}") from exc
        try:
            conn.execute("PRAGMA foreign_keys = ON")
            conn.execute("PRAGMA journal_mode = WAL")
            conn.execute("PRAGMA synchronous = NORMAL")
        except BaseException:
            with suppress(BaseException):
                conn.close()
            raise
        return conn

    @contextmanager
    def _connect(self, timeout: int = 5) -> Iterator[sqlite3.Connection]:
        """Open a repository-owned connection and close it on every path."""
        conn = self._open_connection(timeout)
        try:
            yield conn
            conn.commit()
        except BaseException:
            conn.rollback()
            raise
        finally:
            conn.close()

    @contextmanager
    def _connect_immediate(self) -> Iterator[sqlite3.Connection]:
        """Open a repository-owned ``BEGIN IMMEDIATE`` write transaction."""
        conn = self._open_connection()
        conn.isolation_level = None
        try:
            conn.execute("BEGIN IMMEDIATE")
            yield conn
            conn.commit()
        except BaseException:
            conn.rollback()
            raise
        finally:
            conn.close()

    def _initialize_schema(self) -> None:
        """Initialize database schema and reject incompatible databases."""
        from .schema import INDEX_DDL

        with self._connect() as conn:
            existing_tables = {
                str(row[0])
                for row in conn.execute(
                    "SELECT name FROM sqlite_master "
                    "WHERE type = 'table' AND name NOT LIKE 'sqlite_%'"
                ).fetchall()
            }
            if existing_tables:
                self._assert_compatible_schema(conn, existing_tables)

            for statement in ALL_DDL:
                conn.execute(statement)
            for statement in INDEX_DDL:
                conn.execute(statement)

            if not existing_tables:
                conn.execute(
                    "INSERT INTO schema_version (version, applied_at) VALUES (?, ?)",
                    (SCHEMA_VERSION, utc_now_iso()),
                )

    @staticmethod
    def _assert_compatible_schema(
        conn: sqlite3.Connection, existing_tables: set[str]
    ) -> None:
        """Reject databases that were not created by the current schema version."""
        if "schema_version" not in existing_tables:
            raise CorruptedDatabaseError(
                "Unsupported SQLite schema: missing schema_version table. "
                f"Expected schema version {SCHEMA_VERSION}; persist studies again."
            )
        row = conn.execute("SELECT version FROM schema_version").fetchone()
        if row is None or int(row[0]) != SCHEMA_VERSION:
            found = "none" if row is None else str(row[0])
            raise CorruptedDatabaseError(
                f"Unsupported SQLite schema version {found}; "
                f"expected {SCHEMA_VERSION}. Persisted studies must be regenerated."
            )

    def save_experiment(
        self,
        identity: ExperimentIdentity,
        experiment: ExperimentDefinition,
        context: PersistenceReconstructionContext,
    ) -> str:
        """Persist experiment definition with all associated entities.

        Implements Section 12.3: save_experiment(identity, definition, context).
        All writes occur in a single ``BEGIN IMMEDIATE`` transaction.

        Idempotent logical-deletion restore rule: when an experiment with the
        same natural identity ``(name, revision)`` exists but has been logically
        deleted, the deleted row is restored **if and only if** the incoming
        experiment is deterministically semantically equivalent to the stored
        one (see ``experiments_semantically_equivalent``). If they differ in any
        deterministic configuration field the restore is refused with
        ``DuplicateStudyError``. An active (non-deleted) duplicate always raises
        ``DuplicateStudyError`` as before.
        """
        validate_context(context)

        # Verify experiment identity is unique (Section 12.2: identity check)
        with self._connect() as conn:
            row = conn.execute(
                "SELECT experiment_id, deleted_at FROM experiments "
                "WHERE name = ? AND revision = ?",
                (identity.name, identity.revision),
            ).fetchone()
            if row:
                existing_id: str = str(row[0])
                deleted_at = row[1]
                if deleted_at is None:
                    raise DuplicateStudyError(
                        "Experiment already exists with name "
                        f"'{identity.name}' and revision '{identity.revision}'"
                    )
                self._restore_if_semantically_equivalent(
                    identity, experiment, existing_id, context
                )
                return existing_id

        experiment_id = generate_uuid()

        def _do_save() -> str:
            with self._connect_immediate() as conn:
                conn.execute(
                    """
                    INSERT INTO experiments (
                        experiment_id, name, revision, description, dataset_identifier,
                        horizon_months, initial_wealth, initial_wealth_currency,
                        created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        experiment_id,
                        identity.name,
                        identity.revision,
                        experiment.description,
                        None,
                        experiment.horizon_months,
                        serialize_decimal(experiment.initial_wealth.amount),
                        experiment.initial_wealth.currency.value,
                        utc_now_iso(),
                        utc_now_iso(),
                    ),
                )

                for i, policy in enumerate(experiment.allocation_policies):
                    self._save_policy(
                        conn, policy, PolicyKind.ALLOCATION, experiment_id, i, context
                    )

                for i, wpolicy in enumerate(experiment.withdrawal_policies):
                    self._save_policy(
                        conn, wpolicy, PolicyKind.WITHDRAWAL, experiment_id, i, context
                    )

                for cohort in experiment.cohorts:
                    self._save_cohort(conn, experiment_id, cohort)
            return experiment_id

        result_str = self._retry_on_lock(_do_save)
        assert isinstance(result_str, str)
        return result_str

    def _stored_experiment_snapshot(
        self,
        identity: ExperimentIdentity,
        experiment_id: str,
        context: PersistenceReconstructionContext,
    ) -> dict[str, Any]:
        """Build a deterministic snapshot of a stored experiment from its rows."""
        with self._connect() as conn:
            row = conn.execute(
                """
                SELECT experiment_id, name, revision, description, dataset_identifier,
                       horizon_months, initial_wealth, initial_wealth_currency
                FROM experiments WHERE experiment_id = ?
                """,
                (experiment_id,),
            ).fetchone()
            if not row:
                raise StudyNotFoundError(f"Experiment not found: {experiment_id}")

            allocation_policies = self._load_stored_policy_snapshot(
                conn, experiment_id, PolicyKind.ALLOCATION
            )
            withdrawal_policies = self._load_stored_policy_snapshot(
                conn, experiment_id, PolicyKind.WITHDRAWAL
            )
            cohort_dates = tuple(
                r[0]
                for r in conn.execute(
                    "SELECT start_date FROM cohorts "
                    "WHERE experiment_id = ? ORDER BY start_date",
                    (experiment_id,),
                ).fetchall()
            )
        return _experiment_snapshot_from_rows(
            identity,
            row,
            allocation_policies,
            withdrawal_policies,
            cohort_dates,
        )

    @staticmethod
    def _load_stored_policy_snapshot(
        conn: sqlite3.Connection,
        experiment_id: str,
        policy_kind: PolicyKind,
    ) -> tuple[tuple[str, str], ...]:
        """Load stored policies as ``(policy_type, canonical_params_json)`` tuples."""
        rows = conn.execute(
            """
            SELECT p.policy_type, p.params_json
            FROM policies p
            JOIN experiment_policies ep ON p.policy_id = ep.policy_id
            WHERE ep.experiment_id = ? AND ep.policy_kind = ?
            ORDER BY ep.policy_index
            """,
            (experiment_id, policy_kind.value),
        ).fetchall()
        return tuple((str(r[0]), str(r[1])) for r in rows)

    def _restore_if_semantically_equivalent(
        self,
        identity: ExperimentIdentity,
        experiment: ExperimentDefinition,
        experiment_id: str,
        context: PersistenceReconstructionContext,
    ) -> None:
        """Restore a logically deleted experiment iff it is semantically equivalent.

        Raises ``DuplicateStudyError`` (refusing to restore) when the incoming
        experiment differs from the stored, logically deleted entry in any
        deterministic field. Restores by clearing ``deleted_at`` and reusing the
        existing ``experiment_id`` otherwise.
        """
        incoming_snapshot = _experiment_snapshot_from_object(identity, experiment, context)
        stored_snapshot = self._stored_experiment_snapshot(identity, experiment_id, context)
        if incoming_snapshot != stored_snapshot:
            raise DuplicateStudyError(
                f"A logically deleted experiment exists with name '{identity.name}' and "
                f"revision '{identity.revision}' but its deterministic configuration "
                "differs from the entry being persisted. Refusing to restore: the ID alone "
                "is not evidence of identity. Delete the stale entry or use a new identity."
            )

        with self._connect_immediate() as conn:
            conn.execute(
                "UPDATE experiments SET deleted_at = NULL, updated_at = ? "
                "WHERE experiment_id = ?",
                (utc_now_iso(), experiment_id),
            )

    def logical_delete_experiment(self, identity: ExperimentIdentity) -> None:
        """Logically delete an experiment and its research plans.

        Sets ``deleted_at`` on the matching ``(name, revision)`` row and on every
        of its research plans so they are hidden from all query APIs. The rows are
        retained so that a semantically equivalent re-save can restore them
        (see ``save_experiment``). Does nothing if no matching row exists.
        """
        with self._connect_immediate() as conn:
            row = conn.execute(
                "SELECT experiment_id FROM experiments "
                "WHERE name = ? AND revision = ?",
                (identity.name, identity.revision),
            ).fetchone()
            if not row:
                raise StudyNotFoundError(
                    f"Experiment not found: '{identity.name}' revision '{identity.revision}'"
                )
            experiment_id = row[0]
            now = utc_now_iso()
            conn.execute(
                "UPDATE experiments SET deleted_at = ?, updated_at = ? "
                "WHERE experiment_id = ?",
                (now, now, experiment_id),
            )
            conn.execute(
                "UPDATE research_plans SET deleted_at = ? WHERE experiment_id = ?",
                (now, experiment_id),
            )

    def load_experiment(
        self, identity_or_id: str | ExperimentIdentity, context: PersistenceReconstructionContext
    ) -> ExperimentDefinition:
        """Load experiment definition with all dependent entities.

        Implements Section 12.3: load_experiment(identity_or_id, context).
        Requires complete context for safe reconstruction.

        Logically deleted experiments are treated as not found by the public
        query API (restore happens through ``save_experiment``).
        """
        validate_context(context)

        with self._connect() as conn:
            if isinstance(identity_or_id, ExperimentIdentity):
                row = conn.execute(
                    """
                    SELECT experiment_id, name, revision, description, dataset_identifier,
                           horizon_months, initial_wealth, initial_wealth_currency
                    FROM experiments
                    WHERE name = ? AND revision = ? AND deleted_at IS NULL
                    """,
                    (identity_or_id.name, identity_or_id.revision),
                ).fetchone()
            else:
                row = conn.execute(
                    """
                    SELECT e.experiment_id, e.name, e.revision, e.description, e.dataset_identifier,
                           e.horizon_months, e.initial_wealth, e.initial_wealth_currency
                    FROM experiments e
                    WHERE e.experiment_id = ? AND e.deleted_at IS NULL
                    """,
                    (identity_or_id,),
                ).fetchone()

            if not row:
                raise StudyNotFoundError(f"Experiment not found: {identity_or_id}")

            (
                experiment_id,
                name,
                revision,
                description,
                _dataset_identifier,
                horizon_months,
                initial_wealth,
                initial_wealth_currency,
            ) = row

            dataset = context.dataset_loader.load()

            allocation_policies = self._load_policies(
                conn, experiment_id, PolicyKind.ALLOCATION, context
            )
            withdrawal_policies = self._load_policies(
                conn, experiment_id, PolicyKind.WITHDRAWAL, context
            )

            from fbf.core.domain.model.money import Currency, Money
            from fbf.core.study.internal.experiment.definition import ExperimentDefinition

            return ExperimentDefinition(
                name=name,
                description=description,
                dataset=dataset,
                horizon_months=horizon_months,
                initial_wealth=Money(
                    amount=deserialize_decimal(initial_wealth),
                    currency=Currency(initial_wealth_currency),
                ),
                cohorts=self._load_cohorts(conn, experiment_id),
                allocation_policies=allocation_policies,
                withdrawal_policies=withdrawal_policies,
            )

    def save_plan(
        self,
        plan: ResearchPlan,
        experiment_id: str,
        context: PersistenceReconstructionContext,
    ) -> str:
        """Persist research plan with all associated units and configurations.

        Section 12.3: save_plan(plan, experiment_id, context).
        Verifies plan belongs to the experiment and is exactly reconstructed.
        """
        validate_context(context)

        if any(
            unit.external_cash_flow_schedule is not None for unit in plan.units
        ):
            raise UnsupportedSerializationError(
                "Research plans with external cash-flow schedules cannot be "
                "persisted; the plan schema does not represent them."
            )

        # Verify experiment exists
        self.load_experiment(experiment_id, context)

        plan_id = generate_uuid()

        def _do_save() -> str:
            with self._connect_immediate() as conn:
                conn.execute(
                    """
                    INSERT INTO research_plans (
                        plan_id, experiment_id, created_at, unit_count, status
                    )
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (
                        plan_id,
                        experiment_id,
                        utc_now_iso(),
                        len(plan.units),
                        "planned",
                    ),
                )

                for i, unit in enumerate(plan.units):
                    self._save_unit(conn, plan_id, i, unit, experiment_id, context)
            return plan_id

        result_str = self._retry_on_lock(_do_save)
        assert isinstance(result_str, str)
        return result_str

    def load_plan(self, plan_id: str, context: PersistenceReconstructionContext) -> ResearchPlan:
        """Load research plan with all units, policies, and cohorts.

        Implements Section 12.3: load_plan(plan_id, context).
        Returns complete plan with all dependent entities reconstructed.
        """
        validate_context(context)

        with self._connect() as conn:
            row = conn.execute(
                """
                SELECT experiment_id, created_at, unit_count, status
                FROM research_plans
                WHERE plan_id = ?
                """,
                (plan_id,),
            ).fetchone()

            if not row:
                raise StudyNotFoundError(f"Plan not found: {plan_id}")

            experiment_id, created_at, unit_count, status = row

            # Load the parent experiment definition first so its full dataset
            # is available for per-cohort slicing when units are reconstructed.
            experiment = self.load_experiment(experiment_id, context)

            units = self._load_units(conn, plan_id, context, experiment)

            from fbf.core.study.plan import ResearchPlan

            return ResearchPlan(
                experiment_definition=experiment,
                units=tuple(units),
            )

    @contextmanager
    def _immediate_transaction(self) -> Iterator[sqlite3.Connection]:
        """Open one explicit ``BEGIN IMMEDIATE`` write transaction."""
        with self._connect_immediate() as conn:
            yield conn

    _ATTEMPT_COLUMNS = (
        "result_id, plan_id, attempt_id, status, total_units, "
        "completed_units, success_count, failure_count, executed_at, "
        "updated_at, error"
    )

    @staticmethod
    def _attempt_from_row(row: Sequence[Any]) -> ExecutionAttempt:
        return ExecutionAttempt(
            result_id=str(row[0]),
            plan_id=str(row[1]),
            attempt_id=str(row[2] or ""),
            status=str(row[3]),
            expected_units=int(row[4]),
            completed_units=int(row[5]),
            success_count=int(row[6]),
            failure_count=int(row[7]),
            executed_at=str(row[8]),
            updated_at=str(row[9] or row[8]),
            error=None if row[10] is None else str(row[10]),
        )

    def _load_attempt_row(
        self, conn: sqlite3.Connection, result_id: str
    ) -> ExecutionAttempt | None:
        row = conn.execute(
            f"SELECT {self._ATTEMPT_COLUMNS} FROM execution_results "
            "WHERE result_id = ?",
            (result_id,),
        ).fetchone()
        return self._attempt_from_row(row) if row else None

    def get_execution_attempt(self, result_id: str) -> ExecutionAttempt | None:
        """Return the current attempt snapshot for ``result_id``.

        Unlike ``load_execution_result`` this exposes incomplete attempts so
        operators can inspect and explicitly recover them.
        """
        with self._connect() as conn:
            return self._load_attempt_row(conn, result_id)

    def list_incomplete_executions(self) -> list[ExecutionAttempt]:
        """List attempts still marked ``executing``.

        This is a diagnostic/recovery API.  It never changes state based on
        elapsed time; callers must explicitly abandon or retry an attempt.
        """
        with self._connect() as conn:
            rows = conn.execute(
                f"SELECT {self._ATTEMPT_COLUMNS} FROM execution_results "
                "WHERE status = 'executing' ORDER BY updated_at, executed_at"
            ).fetchall()
        return [self._attempt_from_row(row) for row in rows]

    def begin_execution(
        self,
        plan_id: str,
        expected_units: int,
        context: PersistenceReconstructionContext,
    ) -> ExecutionAttempt:
        """Start (or retry) an incremental execution for ``plan_id``.

        A failed attempt is reset in place with a fresh ``attempt_id`` and its
        partial result rows are deleted.  An attempt already marked
        ``executing`` raises ``ExecutionInProgressError``; it is never
        abandoned automatically.
        """
        validate_context(context)
        if expected_units <= 0:
            raise ValueError("expected_units must be positive")

        def _do_begin() -> ExecutionAttempt:
            with self._immediate_transaction() as conn:
                plan = conn.execute(
                    "SELECT status, unit_count FROM research_plans "
                    "WHERE plan_id = ?",
                    (plan_id,),
                ).fetchone()
                if not plan:
                    raise PlanNotFoundError(f"Plan not found: {plan_id}")
                plan_status = str(plan[0])
                unit_count = int(plan[1])
                if unit_count != expected_units:
                    raise PersistenceError(
                        "expected_units does not match plan unit_count: "
                        f"{expected_units} != {unit_count}"
                    )
                if plan_status == "completed":
                    raise PersistenceError(
                        f"Cannot start execution for completed plan: {plan_id}"
                    )

                existing = conn.execute(
                    "SELECT result_id, status FROM execution_results "
                    "WHERE plan_id = ?",
                    (plan_id,),
                ).fetchone()
                now = utc_now_iso()

                if existing:
                    existing_id = str(existing[0])
                    existing_status = str(existing[1])
                    if existing_status == "completed":
                        raise PersistenceError(
                            f"Execution already completed for plan: {plan_id}"
                        )
                    if existing_status == "executing":
                        raise ExecutionInProgressError(
                            "Execution already in progress for plan "
                            f"{plan_id}; resolve it explicitly before retrying"
                        )
                    attempt_id = generate_uuid()
                    conn.execute(
                        "DELETE FROM simulation_results "
                        "WHERE execution_result_id = ?",
                        (existing_id,),
                    )
                    conn.execute(
                        """
                        UPDATE execution_results
                        SET attempt_id = ?, status = 'executing',
                            executed_at = ?, updated_at = ?, completed_at = NULL,
                            duration_seconds = 0, success_count = 0,
                            failure_count = 0, completed_units = 0,
                            total_units = ?, error = NULL
                        WHERE result_id = ?
                        """,
                        (
                            attempt_id,
                            now,
                            now,
                            expected_units,
                            existing_id,
                        ),
                    )
                    result_id = existing_id
                else:
                    if plan_status == "executing":
                        raise PersistenceError(
                            "Plan is marked executing but has no execution "
                            f"attempt: {plan_id}"
                        )
                    result_id = generate_uuid()
                    attempt_id = generate_uuid()
                    conn.execute(
                        """
                        INSERT INTO execution_results (
                            result_id, plan_id, attempt_id, status, executed_at,
                            updated_at, completed_at, duration_seconds,
                            success_count, failure_count, completed_units,
                            total_units, error
                        ) VALUES (?, ?, ?, 'executing', ?, ?, NULL, 0, 0, 0, 0, ?, NULL)
                        """,
                        (
                            result_id,
                            plan_id,
                            attempt_id,
                            now,
                            now,
                            expected_units,
                        ),
                    )

                conn.execute(
                    "UPDATE research_plans SET status = 'executing' "
                    "WHERE plan_id = ?",
                    (plan_id,),
                )
                return ExecutionAttempt(
                    result_id=result_id,
                    plan_id=plan_id,
                    attempt_id=attempt_id,
                    status="executing",
                    expected_units=expected_units,
                    completed_units=0,
                    success_count=0,
                    failure_count=0,
                    executed_at=now,
                    updated_at=now,
                    error=None,
                )

        result = self._retry_on_lock(_do_begin)
        assert isinstance(result, ExecutionAttempt)
        return result

    def append_execution_slice(
        self,
        result_id: str,
        attempt_id: str,
        start_index: int,
        simulation_results: Sequence[Any],
        context: PersistenceReconstructionContext,
    ) -> ExecutionAttempt:
        """Persist one contiguous slice and update counters atomically.

        The write is idempotent for an already-persisted range in the current
        attempt.  Slices must be appended in unit-index order; a gap or overlap
        is rejected.
        """
        validate_context(context)
        if start_index < 0:
            raise ValueError("start_index must be non-negative")
        results = tuple(simulation_results)
        if not results:
            raise ValueError("simulation_results must not be empty")

        def _do_append() -> ExecutionAttempt:
            with self._immediate_transaction() as conn:
                attempt = self._load_attempt_row(conn, result_id)
                if attempt is None:
                    raise ResultsNotFoundError(
                        f"Execution result not found: {result_id}"
                    )
                if attempt.attempt_id != attempt_id:
                    raise StaleExecutionAttemptError(
                        "Attempt token does not match the current execution"
                    )
                if attempt.status != "executing":
                    raise PersistenceError(
                        f"Execution {result_id} is not executing "
                        f"(status={attempt.status})"
                    )

                end_index = start_index + len(results)
                if end_index > attempt.expected_units:
                    raise PersistenceError(
                        f"Slice end {end_index} exceeds expected units "
                        f"{attempt.expected_units}"
                    )
                if start_index < attempt.completed_units:
                    if end_index <= attempt.completed_units:
                        return attempt
                    raise PersistenceError(
                        "Slice overlaps already-persisted units: "
                        f"start={start_index}, end={end_index}, "
                        f"completed={attempt.completed_units}"
                    )
                if start_index != attempt.completed_units:
                    raise PersistenceError(
                        "Slices must be appended contiguously: expected start "
                        f"{attempt.completed_units}, got {start_index}"
                    )

                for offset, unit_result in enumerate(results):
                    self._save_simulation_result(
                        conn,
                        result_id,
                        start_index + offset,
                        unit_result,
                        context,
                    )

                added_success = sum(
                    1 for item in results if item.statistics.success
                )
                added_failure = len(results) - added_success
                now = utc_now_iso()
                conn.execute(
                    """
                    UPDATE execution_results
                    SET success_count = success_count + ?,
                        failure_count = failure_count + ?,
                        completed_units = ?, updated_at = ?
                    WHERE result_id = ?
                    """,
                    (
                        added_success,
                        added_failure,
                        end_index,
                        now,
                        result_id,
                    ),
                )
                return ExecutionAttempt(
                    result_id=result_id,
                    plan_id=attempt.plan_id,
                    attempt_id=attempt.attempt_id,
                    status="executing",
                    expected_units=attempt.expected_units,
                    completed_units=end_index,
                    success_count=attempt.success_count + added_success,
                    failure_count=attempt.failure_count + added_failure,
                    executed_at=attempt.executed_at,
                    updated_at=now,
                    error=None,
                )

        result = self._retry_on_lock(_do_append)
        assert isinstance(result, ExecutionAttempt)
        return result

    def complete_execution(
        self,
        result_id: str,
        attempt_id: str,
        duration_seconds: float,
    ) -> ExecutionAttempt:
        """Finalize an attempt after verifying all expected unit rows exist."""
        if duration_seconds < 0:
            raise ValueError("duration_seconds must be non-negative")

        def _do_complete() -> ExecutionAttempt:
            with self._immediate_transaction() as conn:
                attempt = self._load_attempt_row(conn, result_id)
                if attempt is None:
                    raise ResultsNotFoundError(
                        f"Execution result not found: {result_id}"
                    )
                if attempt.attempt_id != attempt_id:
                    raise StaleExecutionAttemptError(
                        "Attempt token does not match the current execution"
                    )
                if attempt.status != "executing":
                    raise PersistenceError(
                        f"Execution {result_id} is not executing "
                        f"(status={attempt.status})"
                    )
                if attempt.completed_units != attempt.expected_units:
                    raise PersistenceError(
                        "Cannot complete execution before all units are "
                        f"persisted: {attempt.completed_units}/"
                        f"{attempt.expected_units}"
                    )
                if (
                    attempt.success_count + attempt.failure_count
                    != attempt.expected_units
                ):
                    raise PersistenceError(
                        "Execution counters are inconsistent: "
                        f"success={attempt.success_count}, "
                        f"failure={attempt.failure_count}, "
                        f"expected={attempt.expected_units}"
                    )

                row = conn.execute(
                    """
                    SELECT COUNT(*), COUNT(DISTINCT unit_index),
                           MIN(unit_index), MAX(unit_index)
                    FROM simulation_results
                    WHERE execution_result_id = ? AND final_month = 1
                    """,
                    (result_id,),
                ).fetchone()
                assert row is not None
                final_rows = int(row[0])
                distinct_units = int(row[1])
                min_unit = row[2]
                max_unit = row[3]
                if (
                    final_rows != attempt.expected_units
                    or distinct_units != attempt.expected_units
                    or min_unit != 0
                    or max_unit != attempt.expected_units - 1
                ):
                    raise PersistenceError(
                        "Persisted results are incomplete or inconsistent: "
                        f"final_rows={final_rows}, "
                        f"distinct_units={distinct_units}, "
                        f"min_unit={min_unit}, max_unit={max_unit}, "
                        f"expected={attempt.expected_units}"
                    )

                now = utc_now_iso()
                conn.execute(
                    """
                    UPDATE execution_results
                    SET status = 'completed', completed_at = ?,
                        updated_at = ?, duration_seconds = ?
                    WHERE result_id = ?
                    """,
                    (now, now, duration_seconds, result_id),
                )
                conn.execute(
                    "UPDATE research_plans SET status = 'completed' "
                    "WHERE plan_id = ?",
                    (attempt.plan_id,),
                )
                return ExecutionAttempt(
                    result_id=attempt.result_id,
                    plan_id=attempt.plan_id,
                    attempt_id=attempt.attempt_id,
                    status="completed",
                    expected_units=attempt.expected_units,
                    completed_units=attempt.completed_units,
                    success_count=attempt.success_count,
                    failure_count=attempt.failure_count,
                    executed_at=attempt.executed_at,
                    updated_at=now,
                    error=None,
                )

        result = self._retry_on_lock(_do_complete)
        assert isinstance(result, ExecutionAttempt)
        return result

    def fail_execution(
        self,
        result_id: str,
        attempt_id: str,
        error: str,
        duration_seconds: float = 0.0,
    ) -> ExecutionAttempt:
        """Mark the current attempt failed, retaining partial rows for diagnosis."""
        if duration_seconds < 0:
            raise ValueError("duration_seconds must be non-negative")

        def _do_fail() -> ExecutionAttempt:
            with self._immediate_transaction() as conn:
                attempt = self._load_attempt_row(conn, result_id)
                if attempt is None:
                    raise ResultsNotFoundError(
                        f"Execution result not found: {result_id}"
                    )
                if attempt.attempt_id != attempt_id:
                    raise StaleExecutionAttemptError(
                        "Attempt token does not match the current execution"
                    )
                if attempt.status == "completed":
                    raise PersistenceError(
                        f"Cannot fail completed execution: {result_id}"
                    )
                if attempt.status == "failed":
                    return attempt

                now = utc_now_iso()
                conn.execute(
                    """
                    UPDATE execution_results
                    SET status = 'failed', error = ?, completed_at = ?,
                        updated_at = ?, duration_seconds = ?
                    WHERE result_id = ?
                    """,
                    (error, now, now, duration_seconds, result_id),
                )
                conn.execute(
                    "UPDATE research_plans SET status = 'failed' "
                    "WHERE plan_id = ?",
                    (attempt.plan_id,),
                )
                return ExecutionAttempt(
                    result_id=attempt.result_id,
                    plan_id=attempt.plan_id,
                    attempt_id=attempt.attempt_id,
                    status="failed",
                    expected_units=attempt.expected_units,
                    completed_units=attempt.completed_units,
                    success_count=attempt.success_count,
                    failure_count=attempt.failure_count,
                    executed_at=attempt.executed_at,
                    updated_at=now,
                    error=error,
                )

        result = self._retry_on_lock(_do_fail)
        assert isinstance(result, ExecutionAttempt)
        return result

    def abandon_execution(
        self,
        result_id: str,
        attempt_id: str,
        reason: str = "abandoned by operator",
    ) -> ExecutionAttempt:
        """Explicitly abandon an interrupted attempt.

        Recovery is operator-driven: no attempt is failed solely because its
        timestamp is old.  The caller must hold (or have established) the
        current ``attempt_id``.
        """
        return self.fail_execution(
            result_id,
            attempt_id,
            f"abandoned: {reason}",
        )

    def save_execution_result(
        self,
        plan_id: str,
        result: ResearchExecutionResult,
        context: PersistenceReconstructionContext,
        duration_seconds: float,
    ) -> str:
        """Persist execution result with simulation statistics and timeline.

        Section 12.3: save_execution_result(plan_id, result, context, duration).
        Atomic transaction with plan verification and status transition.
        """
        validate_context(context)

        simulation_results = result.experiment_result.simulation_results
        success_count = sum(1 for r in simulation_results if r.statistics.success)
        failure_count = sum(1 for r in simulation_results if not r.statistics.success)
        total_units = len(simulation_results)

        # Verify plan exists and check status (Section 12.3: status transitions)
        with self._connect() as conn:
            row = conn.execute(
                "SELECT status FROM research_plans WHERE plan_id = ?", (plan_id,)
            ).fetchone()
            if not row:
                raise PlanNotFoundError(f"Plan not found: {plan_id}")
            current_status = row[0]
            if current_status == "completed":
                raise PersistenceError("Cannot save result for completed plan")

        result_id = generate_uuid()

        def _do_save() -> str:
            with self._connect_immediate() as conn:
                existing = conn.execute(
                    "SELECT result_id, status FROM execution_results "
                    "WHERE plan_id = ?",
                    (plan_id,),
                ).fetchone()
                if existing:
                    raise PersistenceError(
                        "An execution attempt already exists for this plan; "
                        "use the streaming execution API to finalize it"
                    )

                now = utc_now_iso()
                conn.execute(
                    "UPDATE research_plans SET status = ? WHERE plan_id = ?",
                    ("completed", plan_id),
                )

                conn.execute(
                    """
                    INSERT INTO execution_results (
                        result_id, plan_id, attempt_id, status, executed_at,
                        updated_at, completed_at, duration_seconds,
                        success_count, failure_count, completed_units,
                        total_units, error
                    ) VALUES (?, ?, ?, 'completed', ?, ?, ?, ?, ?, ?, ?, ?, NULL)
                    """,
                    (
                        result_id,
                        plan_id,
                        result_id,
                        now,
                        now,
                        now,
                        duration_seconds,
                        success_count,
                        failure_count,
                        total_units,
                        total_units,
                    ),
                )

                self._save_simulation_results(conn, result_id, simulation_results, context)
            return result_id

        result_str = self._retry_on_lock(_do_save)
        assert isinstance(result_str, str)
        return result_str

    def load_execution_result(
        self, plan_id_or_result_id: str, context: PersistenceReconstructionContext
    ) -> ResearchExecutionResult:
        """Load execution result by plan ID or result ID.

        Implements Section 12.3: load_execution_result(plan_id_or_result_id, context).
        Returns complete result with plan and simulation data.
        """
        validate_context(context)

        with self._connect() as conn:
            # IDs are opaque UUIDs; try result first, then plan.  This keeps
            # the documented dual lookup working even though both are UUIDs.
            row = conn.execute(
                """
                SELECT result_id, plan_id, executed_at, duration_seconds,
                       success_count, failure_count, total_units, status
                FROM execution_results WHERE result_id = ?
                """,
                (plan_id_or_result_id,),
            ).fetchone()
            if not row:
                row = conn.execute(
                    """
                    SELECT result_id, plan_id, executed_at, duration_seconds,
                           success_count, failure_count, total_units, status
                    FROM execution_results WHERE plan_id = ?
                    """,
                    (plan_id_or_result_id,),
                ).fetchone()
            if not row:
                if "-" in plan_id_or_result_id:
                    raise ResultsNotFoundError(
                        f"Execution result not found: {plan_id_or_result_id}"
                    )
                else:
                    raise StudyNotFoundError(
                        f"Results for plan not found: {plan_id_or_result_id}"
                    )

            if row[7] != "completed":
                raise ResultsNotFoundError(
                    "Execution result is not completed: "
                    f"{plan_id_or_result_id} (status={row[7]})"
                )

            (
                result_id,
                plan_id,
                executed_at,
                duration_seconds,
                success_count,
                failure_count,
                total_units,
                _status,
            ) = row

            # Load simulation results via context codec
            loaded_sim_results = self._load_simulation_results(conn, result_id, context)

            from fbf.core.execution.pipeline.simulation import (
                ExperimentDefinition as EngineExperimentDefinition,
                ExperimentRun,
            )
            from fbf.core.execution.pipeline.simulation_context import SimulationContext
            from fbf.core.execution.result import ResearchExecutionResult

            # Load the associated plan
            plan = self.load_plan(plan_id, context)

            # Reconstruct ExperimentDefinition with proper simulation contexts
            exp_def = plan.experiment_definition
            sim_contexts = tuple(
                SimulationContext(
                    experiment_name=exp_def.name,
                    cohort=unit.cohort.start_date.isoformat(),
                    start_date=unit.cohort.start_date,
                    horizon_months=exp_def.horizon_months,
                    initial_wealth=exp_def.initial_wealth,
                    initial_portfolio=unit.initial_portfolio,
                    dataset=exp_def.dataset,
                    allocation_policy=unit.allocation_policy,
                    withdrawal_policy=unit.withdrawal_policy,
                    withdrawal_base=unit.withdrawal_base,
                    loan_draw_rate=unit.loan_draw_rate,
                    interest_rate=unit.interest_rate,
                    ltv_limit=unit.ltv_limit,
                    ltv_enforcement=unit.ltv_enforcement,
                )
                for unit in plan.units
            )
            engine_def = EngineExperimentDefinition(
                name=exp_def.name,
                description=exp_def.description,
                simulation_contexts=sim_contexts,
            )

            # Create the experiment run object
            experiment_run = ExperimentRun(
                definition=engine_def,
                simulation_results=tuple(loaded_sim_results),
            )

            return ResearchExecutionResult(
                plan=plan,
                experiment_result=experiment_run,
            )

    def find_experiment_by_name(self, name: str) -> str | None:
        """Find experiment ID by name and latest revision.

        Query API for infrastructure layer.
        """
        with self._connect() as conn:
            row = conn.execute(
                "SELECT experiment_id FROM experiments "
                "WHERE name = ? AND deleted_at IS NULL "
                "ORDER BY revision DESC LIMIT 1",
                (name,)
            ).fetchone()
            return row[0] if row else None

    def list_experiments(self) -> list[Mapping[str, Any]]:
        """List all experiments with metadata.

        Query API for infrastructure layer.
        """
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT experiment_id, name, revision, dataset_identifier, horizon_months,
                       initial_wealth, initial_wealth_currency, created_at, updated_at
                FROM experiments WHERE deleted_at IS NULL
                ORDER BY name, revision
                """
            ).fetchall()

            experiments: list[Mapping[str, Any]] = []
            for row in rows:
                experiments.append(
                    {
                        "experiment_id": row[0],
                        "name": row[1],
                        "revision": row[2],
                        "dataset_identifier": row[3],
                        "horizon_months": row[4],
                        "initial_wealth": row[5],
                        "initial_wealth_currency": row[6],
                        "created_at": row[7],
                        "updated_at": row[8],
                    }
                )

            return experiments

    def list_experiments_with_plans(self) -> list[Mapping[str, Any]]:
        """List all experiments joined with their latest plan metadata.

        Returns experiment metadata plus the status and unit_count from each
        experiment's most recent non-deleted plan (any status).  Experiments
        without plans have ``status=None`` and ``unit_count=None``.
        """
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT
                    e.experiment_id,
                    e.name,
                    e.revision,
                    e.dataset_identifier,
                    e.horizon_months,
                    e.initial_wealth,
                    e.initial_wealth_currency,
                    e.created_at,
                    e.updated_at,
                    rp.status,
                    rp.unit_count
                FROM experiments e
                LEFT JOIN (
                    SELECT experiment_id, status, unit_count, created_at,
                           ROW_NUMBER() OVER (
                               PARTITION BY experiment_id ORDER BY created_at DESC
                           ) AS rn
                    FROM research_plans
                    WHERE deleted_at IS NULL
                ) rp ON e.experiment_id = rp.experiment_id AND rp.rn = 1
                WHERE e.deleted_at IS NULL
                ORDER BY e.name, e.revision
                """
            ).fetchall()

            experiments: list[Mapping[str, Any]] = []
            for row in rows:
                experiments.append(
                    {
                        "experiment_id": row[0],
                        "name": row[1],
                        "revision": row[2],
                        "dataset_identifier": row[3],
                        "horizon_months": row[4],
                        "initial_wealth": row[5],
                        "initial_wealth_currency": row[6],
                        "created_at": row[7],
                        "updated_at": row[8],
                        "status": row[9],
                        "unit_count": row[10],
                    }
                )

            return experiments

    def list_plans_for_experiment(self, experiment_id: str) -> list[Mapping[str, Any]]:
        """List all non-deleted plans for an experiment.

        Returns lightweight plan metadata without reconstructing
        ``ResearchPlan``.  Ordered by ``created_at DESC``.
        """
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT plan_id, created_at, unit_count, status
                FROM research_plans
                WHERE experiment_id = ? AND deleted_at IS NULL
                ORDER BY created_at DESC
                """,
                (experiment_id,),
            ).fetchall()

            return [
                {
                    "plan_id": row[0],
                    "created_at": row[1],
                    "unit_count": row[2],
                    "status": row[3],
                }
                for row in rows
            ]

    def get_experiment_metadata(self, experiment_id: str) -> Mapping[str, Any] | None:
        """Return lightweight experiment metadata without full reconstruction.

        Does not require a ``PersistenceReconstructionContext``.  Returns
        ``None`` when the experiment is missing or soft-deleted.
        """
        with self._connect() as conn:
            row = conn.execute(
                """
                SELECT experiment_id, name, revision, description,
                       dataset_identifier, horizon_months, initial_wealth,
                       initial_wealth_currency, created_at, updated_at
                FROM experiments
                WHERE experiment_id = ? AND deleted_at IS NULL
                """,
                (experiment_id,),
            ).fetchone()

            if not row:
                return None

            return {
                "experiment_id": row[0],
                "name": row[1],
                "revision": row[2],
                "description": row[3],
                "dataset_identifier": row[4],
                "horizon_months": row[5],
                "initial_wealth": row[6],
                "initial_wealth_currency": row[7],
                "created_at": row[8],
                "updated_at": row[9],
            }

    def find_result_by_plan(self, plan_id: str) -> str | None:
        """Find result ID for a completed plan.

        Query API for infrastructure layer.
        """
        with self._connect() as conn:
            row = conn.execute(
                "SELECT result_id FROM execution_results "
                "WHERE plan_id = ? AND status = 'completed'", (plan_id,)
            ).fetchone()
            return row[0] if row else None

    def find_plan_by_result(self, result_id: str) -> str | None:
        """Find plan ID for an execution result.

        Inverse of ``find_result_by_plan``. Query API for infrastructure layer.
        """
        with self._connect() as conn:
            row = conn.execute(
                "SELECT plan_id FROM execution_results "
                "WHERE result_id = ? AND status = 'completed'",
                (result_id,),
            ).fetchone()
            return row[0] if row else None

    def get_execution_result_metadata(
        self, plan_id: str
    ) -> Mapping[str, Any] | None:
        """Return lightweight execution result summary for a plan.

        Queries only the ``execution_results`` table without loading
        simulation timelines or requiring a ``PersistenceReconstructionContext``.
        Returns ``None`` when no result exists for the plan.
        """
        with self._connect() as conn:
            row = conn.execute(
                """
                SELECT result_id, plan_id, executed_at, duration_seconds,
                       success_count, failure_count, total_units
                FROM execution_results
                WHERE plan_id = ? AND status = 'completed'
                """,
                (plan_id,),
            ).fetchone()

            if not row:
                return None

            total = row[6]
            success_rate = round(row[4] / total, 4) if total > 0 else 0.0
            return {
                "result_id": row[0],
                "plan_id": row[1],
                "executed_at": row[2],
                "duration_seconds": row[3],
                "success_count": row[4],
                "failure_count": row[5],
                "total_units": total,
                "success_rate": success_rate,
            }

    def find_plan_by_experiment(self, experiment_id: str) -> str | None:
        """Find the latest completed plan for an experiment."""
        with self._connect() as conn:
            row = conn.execute(
                """
                SELECT plan_id FROM research_plans
                WHERE experiment_id = ? AND status = 'completed' AND deleted_at IS NULL
                ORDER BY created_at DESC LIMIT 1
                """,
                (experiment_id,),
            ).fetchone()
            return row[0] if row else None

    def get_export_data(self, experiment_id: str) -> dict[str, Any] | None:
        """Return flat export dict with metadata + rows, or None.

        Joins across experiments, research_plans, planned_units, cohorts,
        parameter_configurations, execution_results, and simulation_results
        to produce flat rows. Each row's ``portfolio_value`` is computed from
        holdings and the month's market index levels, and ``withdrawal`` is
        the nominal amount of the persisted WithdrawalDecision. Does NOT use
        PersistenceReconstructionContext.
        """
        with self._connect() as conn:
            exp_row = conn.execute(
                """
                SELECT name, revision, created_at
                FROM experiments WHERE experiment_id = ? AND deleted_at IS NULL
                """,
                (experiment_id,),
            ).fetchone()
            if not exp_row:
                return None
            name, revision, created_at = exp_row

            plan_id = self.find_plan_by_experiment(experiment_id)
            if not plan_id:
                return None

            result_row = conn.execute(
                """
                SELECT result_id, executed_at, duration_seconds,
                       success_count, failure_count, total_units
                FROM execution_results
                WHERE plan_id = ? AND status = 'completed'
                """,
                (plan_id,),
            ).fetchone()
            if not result_row:
                return None
            (
                result_id,
                executed_at,
                duration_seconds,
                success_count,
                failure_count,
                total_units,
            ) = result_row

            unit_rows = conn.execute(
                """
                SELECT pu.unit_index, c.start_date AS cohort_start_date, pc.params_json
                FROM planned_units pu
                JOIN cohorts c ON pu.cohort_id = c.cohort_id
                JOIN parameter_configurations pc ON pu.param_config_id = pc.param_config_id
                WHERE pu.plan_id = ?
                ORDER BY pu.unit_index
                """,
                (plan_id,),
            ).fetchall()

            param_keys_set: set[str] = set()
            unit_info: dict[int, dict[str, Any]] = {}
            for unit_index, cohort_start_date, params_json in unit_rows:
                params = json.loads(params_json)
                param_keys_set.update(params.keys())
                unit_info[unit_index] = {
                    "cohort_start_date": cohort_start_date,
                    "params": params,
                }

            sim_rows = conn.execute(
                """
                SELECT unit_index, month_index, monthly_payload_json,
                       statistics_payload_json, final_month
                FROM simulation_results
                WHERE execution_result_id = ?
                ORDER BY unit_index, month_index
                """,
                (result_id,),
            ).fetchall()

            unit_success: dict[int, bool] = {}
            for (
                unit_index,
                _month_index,
                _monthly_payload_json,
                statistics_payload_json,
                final_month,
            ) in sim_rows:
                if final_month and statistics_payload_json:
                    stats = json.loads(statistics_payload_json)
                    unit_success[unit_index] = bool(stats.get("success", False))

            rows: list[dict[str, Any]] = []
            for (
                unit_index,
                month_index,
                monthly_payload_json,
                _statistics_payload_json,
                _final_month,
            ) in sim_rows:
                info = unit_info.get(unit_index, {})
                cohort_start_date = info.get("cohort_start_date", "")
                params = info.get("params", {})

                monthly = json.loads(monthly_payload_json)
                row: dict[str, Any] = {
                    "cohort_start_date": cohort_start_date,
                    "month_index": month_index,
                    "portfolio_value": _compute_portfolio_value(monthly),
                    "withdrawal": _compute_withdrawal_amount(monthly),
                    "success": 1 if unit_success.get(unit_index, False) else 0,
                }
                row.update(params)
                rows.append(row)

            if not rows:
                return {
                    "study_id": experiment_id,
                    "name": name,
                    "revision": revision,
                    "created_at": created_at,
                    "executed_at": executed_at,
                    "duration_seconds": duration_seconds,
                    "success_rate": (
                        round(success_count / total_units, 4) if total_units > 0 else 0.0
                    ),
                    "total_units": total_units,
                    "success_count": success_count,
                    "failure_count": failure_count,
                    "parameter_keys": sorted(param_keys_set),
                }

            return {
                "study_id": experiment_id,
                "name": name,
                "revision": revision,
                "created_at": created_at,
                "executed_at": executed_at,
                "duration_seconds": duration_seconds,
                "success_rate": round(success_count / total_units, 4) if total_units > 0 else 0.0,
                "total_units": total_units,
                "success_count": success_count,
                "failure_count": failure_count,
                "parameter_keys": sorted(param_keys_set),
                "rows": rows,
            }

    # --- P10 Visualization Query Methods ---

    def get_result_statistics(self, result_id: str) -> dict[str, Any] | None:
        """Aggregate per-unit statistics from final_month simulation rows.

        Reads only the ``final_month`` rows (one per unit) from
        ``simulation_results`` and computes summary statistics. Does NOT
        require a ``PersistenceReconstructionContext``.

        Returns ``None`` when the result_id does not exist.

        Returned dict keys:
            - result_id, total_units, success_count, failure_count
            - terminal_wealth: {min, max, mean, median, p10, p25, p75, p90}
              (all as str for Decimal-compatible precision)
            - failure_months: {histogram: [{month, count}], ...}
            - max_drawdown: {min, max, mean}
        """
        with self._connect() as conn:
            erow = conn.execute(
                "SELECT result_id, total_units, success_count, failure_count "
                "FROM execution_results "
                "WHERE result_id = ? AND status = 'completed'",
                (result_id,),
            ).fetchone()
            if not erow:
                return None

            exec_result_id, total_units, success_count, failure_count = erow

            stats_rows = conn.execute(
                "SELECT statistics_payload_json FROM simulation_results "
                "WHERE execution_result_id = ? AND final_month = 1 "
                "ORDER BY unit_index",
                (exec_result_id,),
            ).fetchall()

            wealth_values: list[float] = []
            drawdown_values: list[float] = []
            failure_month_counts: dict[int, int] = {}

            for (stats_json,) in stats_rows:
                if not stats_json:
                    continue
                stats = json.loads(stats_json)
                wealth = float(stats.get("final_wealth_amount", "0"))
                wealth_values.append(wealth)
                dd = stats.get("max_drawdown")
                if dd is not None:
                    drawdown_values.append(float(dd))
                fm = stats.get("failure_month")
                if fm is not None:
                    fm_int = int(fm)
                    failure_month_counts[fm_int] = failure_month_counts.get(fm_int, 0) + 1

            wealth_sorted = sorted(wealth_values)
            dd_sorted = sorted(drawdown_values)

            def _aggregate(values: list[float]) -> dict[str, float | None]:
                if not values:
                    return {"min": 0.0, "max": 0.0, "mean": 0.0, "median": 0.0}
                n = len(values)
                return {
                    "min": values[0],
                    "max": values[-1],
                    "mean": sum(values) / n,
                    "median": _compute_linear_percentile(values, 50.0),
                }

            wealth_agg = _aggregate(wealth_sorted)
            dd_agg = (
                _aggregate(dd_sorted)
                if dd_sorted
                else {"min": None, "max": None, "mean": None, "median": None}
            )

            return {
                "result_id": exec_result_id,
                "total_units": total_units,
                "success_count": success_count,
                "failure_count": failure_count,
                "terminal_wealth": {
                    **wealth_agg,
                    "p10": _compute_linear_percentile(wealth_sorted, 10.0),
                    "p25": _compute_linear_percentile(wealth_sorted, 25.0),
                    "p75": _compute_linear_percentile(wealth_sorted, 75.0),
                    "p90": _compute_linear_percentile(wealth_sorted, 90.0),
                },
                "failure_months": {
                    "histogram": [
                        {"month": m, "count": c}
                        for m, c in sorted(failure_month_counts.items())
                    ],
                },
                "max_drawdown": dd_agg,
            }

    def get_result_trajectory_percentiles(
        self,
        result_id: str,
        percentiles: Sequence[float] = (10.0, 25.0, 50.0, 75.0, 90.0),
    ) -> dict[str, Any] | None:
        """Compute percentile bands of portfolio value across all units per month.

        Reads all ``simulation_results`` rows for the given result, extracts
        the portfolio value (sum of
        ``portfolio_holdings[].units * market_snapshot.index_levels[asset_class_id]``)
        from each monthly payload, and computes percentile bands at each
        month_index.

        Does NOT require a ``PersistenceReconstructionContext``.

        Returns ``None`` when the result_id does not exist.

        Returned dict keys:
            - result_id, total_units, month_count
            - months: list[int] — sorted month indices
            - percentiles: list[float] — the requested percentile values
            - series: dict[str, list[float]] — key = "p{percentile}",
              value = portfolio value at each month (NaN where insufficient data)
        """
        with self._connect() as conn:
            erow = conn.execute(
                "SELECT result_id FROM execution_results "
                "WHERE result_id = ? AND status = 'completed'",
                (result_id,),
            ).fetchone()
            if not erow:
                return None

            exec_result_id = erow[0]

            sim_rows = conn.execute(
                "SELECT unit_index, month_index, monthly_payload_json "
                "FROM simulation_results "
                "WHERE execution_result_id = ? "
                "ORDER BY month_index, unit_index",
                (exec_result_id,),
            ).fetchall()

            if not sim_rows:
                return {"result_id": exec_result_id, "total_units": 0,
                        "month_count": 0, "months": [], "percentiles": list(percentiles),
                        "series": {}}

            # Group by month_index -> list of portfolio values
            from collections import defaultdict
            month_values: dict[int, list[float]] = defaultdict(list)
            seen_units: set[int] = set()

            for unit_index, month_index, monthly_json in sim_rows:
                seen_units.add(unit_index)
                if not monthly_json:
                    continue
                payload = json.loads(monthly_json)
                # Skip dummy rows inserted for empty timelines
                if not payload.get("date"):
                    continue
                pv = _compute_portfolio_value(payload)
                month_values[month_index].append(float(pv))

            months = sorted(month_values.keys())
            series: dict[str, list[float]] = {}
            for p in percentiles:
                key = f"p{p:g}"
                band: list[float] = []
                for m in months:
                    values = sorted(month_values[m])
                    band.append(_compute_linear_percentile(values, p))
                series[key] = band

            return {
                "result_id": exec_result_id,
                "total_units": len(seen_units),
                "month_count": len(months),
                "months": months,
                "percentiles": list(percentiles),
                "series": series,
            }

    # --- Private Implementation Methods ---

    def _save_policy(
        self, conn: sqlite3.Connection, policy: Any, policy_kind: PolicyKind,
        experiment_id: str, policy_index: int, context: PersistenceReconstructionContext
    ) -> str:
        """Save a single policy with its typed parameters.

        Implements Section 12.1-12.2: Uses registered PolicyCodecs for serialization.
        If no matching codec is found, falls back to direct serialization for
        standard allocation/withdrawal policies.
        """
        from fbf.core.domain.policies.allocation_policy import AllocationPolicy
        from fbf.core.domain.policies.withdrawal_policy import WithdrawalPolicy

        codec_params = None
        policy_type = None

        # Try to find a matching codec in context
        for (kind, _ptype), codec in context.policy_codecs.items():
            if kind == policy_kind.value:
                try:
                    candidate = codec.dump(policy)
                    codec_params = dict(candidate)
                    policy_type = codec.policy_type
                    break
                except (TypeError, ValueError):
                    continue

        # Fallback for standard policies if no codec matched
        if codec_params is None:
            if policy_kind == PolicyKind.ALLOCATION:
                if isinstance(policy, AllocationPolicy):
                    codec_params = _fallback_allocation_params(policy)
                    policy_type = "AllocationPolicy"
                else:
                    raise UnsupportedSerializationError(
                        f"Unsupported allocation policy type: {type(policy).__name__}"
                    )
            else:
                if isinstance(policy, WithdrawalPolicy):
                    rate = str(getattr(policy, 'withdrawal_rate', '0.04'))
                    codec_params = {"withdrawal_rate": rate}
                    policy_type = "WithdrawalPolicy"
                else:
                    raise UnsupportedSerializationError(
                        f"Unsupported withdrawal policy type: {type(policy).__name__}"
                    )

        params_json = to_canonical_json(codec_params)
        params_hash = generate_hash(params_json)

        # Check if policy already exists (Section 12.2: uniqueness by type + hash)
        existing = conn.execute(
            "SELECT policy_id FROM policies WHERE policy_type = ? AND params_hash = ?",
            (policy_type, params_hash),
        ).fetchone()

        if existing:
            policy_id: str = existing[0]
        else:
            policy_id = generate_uuid()

            # Save policy metadata (Section 12.2: canonical JSON encoding)
            conn.execute(
                """
                INSERT INTO policies (policy_id, policy_type, params_json, params_hash, created_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (
                    policy_id,
                    policy_type,
                    params_json,
                    params_hash,
                    utc_now_iso(),
                ),
            )

        # Save ordered policy association. This must run for every experiment
        # even when the policy row itself is reused (same type + hash), otherwise
        # an experiment whose policies match an already-stored policy would lose
        # its experiment_policies link and fail to reconstruct on load.
        conn.execute(
            """
            INSERT OR IGNORE INTO experiment_policies
                (experiment_id, policy_id, policy_kind, policy_index)
            VALUES (?, ?, ?, ?)
            """,
            (
                experiment_id,
                policy_id,
                policy_kind.value,
                policy_index,
            ),
        )

        return policy_id

    def _load_policies(
        self, conn: sqlite3.Connection, experiment_id: str, policy_kind: PolicyKind,
        context: PersistenceReconstructionContext
    ) -> tuple[Any, ...]:
        """Load policies for an experiment in correct order.

        Implements Section 12.1-12.2: Uses registered PolicyCodecs for reconstruction.
        Falls back to data-only persisted policy carriers for standard policy
        types when no codec is registered.
        """
        policies = []
        rows = conn.execute(
            """
            SELECT p.policy_type, p.params_json
            FROM policies p
            JOIN experiment_policies ep ON p.policy_id = ep.policy_id
            WHERE ep.experiment_id = ? AND ep.policy_kind = ?
            ORDER BY ep.policy_index
            """,
            (experiment_id, policy_kind.value),
        ).fetchall()

        for policy_type, params_json in rows:
            params = from_canonical_json(params_json)

            # Check for a registered codec first
            codec = context.policy_codecs.get((policy_kind.value, policy_type))
            if codec is not None:
                policy = codec.load(params)
            else:
                policy = self._persisted_policy_fallback(policy_type, params)

            policies.append(policy)

        return tuple(policies)

    @staticmethod
    def _persisted_policy_fallback(
        policy_type: str, params: Mapping[str, Any]
    ) -> Any:
        """Reconstruct a standard policy as a data-only carrier."""
        if policy_type == "AllocationPolicy":
            return allocation_policy_from_parameters(params)
        if policy_type == "WithdrawalPolicy":
            return withdrawal_policy_from_parameters(params)
        raise ReconstructionContextError(
            f"No codec registered for policy type '{policy_type}'"
        )

    def _save_asset_class(self, conn: sqlite3.Connection, asset: AssetClass) -> None:
        """Persist AssetClass metadata, rejecting conflicting definitions."""
        row = conn.execute(
            "SELECT name, description FROM asset_classes WHERE asset_class_id = ?",
            (asset.id,),
        ).fetchone()
        metadata = (asset.name, asset.description)
        if row is None:
            conn.execute(
                "INSERT INTO asset_classes (asset_class_id, name, description) "
                "VALUES (?, ?, ?)",
                (asset.id, asset.name, asset.description),
            )
        elif (str(row[0]), str(row[1])) != metadata:
            raise PersistenceError(
                "Conflicting AssetClass metadata for id "
                f"{asset.id!r}: stored {(row[0], row[1])!r}, "
                f"incoming {metadata!r}"
            )

    def _load_asset_class(self, conn: sqlite3.Connection, asset_class_id: str) -> AssetClass:
        """Load canonical AssetClass metadata by id."""
        from fbf.core.domain.model.asset import AssetClass

        row = conn.execute(
            "SELECT name, description FROM asset_classes WHERE asset_class_id = ?",
            (asset_class_id,),
        ).fetchone()
        if row is None:
            raise CorruptedDatabaseError(
                f"Missing AssetClass metadata for id {asset_class_id!r}"
            )
        return AssetClass(
            id=asset_class_id,
            name=str(row[0]),
            description=str(row[1]),
        )

    def _save_cohort(self, conn: sqlite3.Connection, experiment_id: str, cohort: Any) -> str:
        """Save a cohort specification with persistent identifier."""
        cohort_id = generate_uuid()

        conn.execute(
            """
            INSERT INTO cohorts (cohort_id, experiment_id, start_date, cohort_ref, created_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (
                cohort_id,
                experiment_id,
                cohort.start_date.isoformat(),
                cohort.id,
                utc_now_iso(),
            ),
        )

        return cohort_id

    def _load_cohorts(self, conn: sqlite3.Connection, experiment_id: str) -> tuple[Any, ...]:
        """Load all cohorts for an experiment, ordered by start date."""
        from datetime import date

        from fbf.core.study.internal.cohort.specification import CohortSpecification
        cohorts = []
        rows = conn.execute(
            "SELECT start_date, cohort_ref FROM cohorts "
            "WHERE experiment_id = ? ORDER BY start_date",
            (experiment_id,),
        ).fetchall()

        for start_date, cohort_ref in rows:
            cohorts.append(
                CohortSpecification(
                    start_date=date.fromisoformat(start_date),
                    id=cohort_ref,
                )
            )

        return tuple(cohorts)

    def _save_unit(
        self,
        conn: sqlite3.Connection,
        plan_id: str,
        unit_index: int,
        unit: Any,
        experiment_id: str,
        context: PersistenceReconstructionContext,
    ) -> str:
        """Save a simulation unit with all dependencies."""
        unit_id = generate_uuid()

        # Resolve cohort ID
        cohort_id = self._get_or_create_cohort_id(conn, experiment_id, unit.cohort)

        # Save unit metadata
        fvt = unit.final_value_target
        final_value_target_str = serialize_decimal(fvt) if fvt is not None else None
        withdrawal_base = unit.withdrawal_base
        withdrawal_base_json = (
            to_canonical_json(
                {
                    "amount": serialize_decimal(withdrawal_base.amount),
                    "currency": withdrawal_base.currency.value,
                }
            )
            if withdrawal_base is not None
            else None
        )
        dataset_start_date = unit.dataset.start_date.isoformat()
        horizon_months = (
            unit.horizon_months
            if unit.horizon_months is not None
            else len(unit.dataset)
        )
        for holding in unit.initial_portfolio.holdings:
            self._save_asset_class(conn, holding.asset_class)
        conn.execute(
            """
            INSERT INTO planned_units (
                unit_id, plan_id, unit_index, cohort_id, param_config_id,
                allocation_policy_id, withdrawal_policy_id, initial_portfolio_json,
                final_value_target, withdrawal_base_json, dataset_start_date,
                horizon_months
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                unit_id,
                plan_id,
                unit_index,
                cohort_id,
                self._save_parameter_config(conn, unit.parameter_config),
                self._save_allocation_policy(conn, unit.allocation_policy, experiment_id, context),
                self._save_withdrawal_policy(conn, unit.withdrawal_policy, experiment_id, context),
                to_canonical_json(
                    {
                        "holdings": [
                            {
                                "asset_class_id": h.asset_class.id,
                                "units": serialize_decimal(h.units)
                            }
                            for h in unit.initial_portfolio.holdings
                        ]
                    }
                ),
                final_value_target_str,
                withdrawal_base_json,
                dataset_start_date,
                horizon_months,
            ),
        )

        return unit_id

    def _get_or_create_cohort_id(
        self, conn: sqlite3.Connection, experiment_id: str, cohort: Any
    ) -> str:
        """Get existing cohort ID or create new one."""
        row = conn.execute(
            "SELECT cohort_id FROM cohorts WHERE experiment_id = ? AND start_date = ?",
            (experiment_id, cohort.start_date.isoformat()),
        ).fetchone()

        if row:
            cohort_id: str = row[0]
            return cohort_id

        return self._save_cohort(conn, experiment_id, cohort)

    def _save_parameter_config(self, conn: sqlite3.Connection, config: Any) -> str:
        """Save parameter configuration with hash for uniqueness."""
        params_json = to_canonical_json(dict(config.values))
        params_hash = generate_hash(params_json)

        # Check if config already exists (Section 12.2: uniqueness by hash)
        existing = conn.execute(
            "SELECT param_config_id FROM parameter_configurations WHERE params_hash = ?",
            (params_hash,),
        ).fetchone()
        if existing:
            existing_id: str = existing[0]
            return existing_id

        param_config_id = generate_uuid()

        conn.execute(
            """
            INSERT INTO parameter_configurations (
                param_config_id, params_json, params_hash, created_at
            ) VALUES (?, ?, ?, ?)
            """,
            (
                param_config_id,
                params_json,
                params_hash,
                utc_now_iso(),
            ),
        )

        return param_config_id

    def _save_allocation_policy(
        self,
        conn: sqlite3.Connection,
        policy: Any,
        experiment_id: str,
        context: PersistenceReconstructionContext,
    ) -> str:
        """Save allocation policy with experiment association."""
        return self._save_policy(conn, policy, PolicyKind.ALLOCATION, experiment_id, 0, context)

    def _save_withdrawal_policy(
        self,
        conn: sqlite3.Connection,
        policy: Any,
        experiment_id: str,
        context: PersistenceReconstructionContext,
    ) -> str:
        """Save withdrawal policy with experiment association."""
        return self._save_policy(conn, policy, PolicyKind.WITHDRAWAL, experiment_id, 0, context)

    def _load_units(
        self,
        conn: sqlite3.Connection,
        plan_id: str,
        context: PersistenceReconstructionContext,
        experiment: Any,
    ) -> list[Any]:
        """Load all units for a plan in correct order.

        Each unit's dataset is reconstructed from its persisted dataset start
        and effective horizon.  The local cache is keyed by that pair to avoid
        duplicate slices while preserving distinct retirement windows.
        """
        from datetime import date as _date

        rows = conn.execute(
            """
            SELECT unit_index, cohort_id, param_config_id, allocation_policy_id,
                   withdrawal_policy_id, initial_portfolio_json, final_value_target,
                   withdrawal_base_json, dataset_start_date, horizon_months
            FROM planned_units
            WHERE plan_id = ?
            ORDER BY unit_index
            """,
            (plan_id,),
        ).fetchall()

        dataset_cache: dict[tuple[_date, int], Dataset] = {}
        units = []
        for (
            _unit_index,
            cohort_id,
            param_config_id,
            allocation_policy_id,
            withdrawal_policy_id,
            initial_portfolio_json,
            final_value_target_raw,
            withdrawal_base_raw,
            dataset_start_raw,
            horizon_months_raw,
        ) in rows:
            from decimal import Decimal

            from fbf.core.domain.model.money import Currency, Money
            from fbf.core.study.plan import PlannedSimulationUnit

            cohort = self._load_cohort_by_id(conn, cohort_id)
            param_config = self._load_parameter_config(conn, param_config_id)
            allocation_policy = self._load_allocation_policy(conn, allocation_policy_id, context)
            withdrawal_policy = self._load_withdrawal_policy(conn, withdrawal_policy_id, context)
            portfolio = self._load_portfolio(conn, initial_portfolio_json)
            final_value_target = Decimal(final_value_target_raw) if final_value_target_raw else None
            withdrawal_base = None
            if withdrawal_base_raw:
                raw = from_canonical_json(withdrawal_base_raw)
                withdrawal_base = Money(
                    deserialize_decimal(raw["amount"]),
                    Currency(raw["currency"]),
                )

            dataset_start = _date.fromisoformat(str(dataset_start_raw))
            horizon_months = int(horizon_months_raw)
            dataset_key = (dataset_start, horizon_months)
            if dataset_key not in dataset_cache:
                dataset_cache[dataset_key] = experiment.dataset.slice(
                    dataset_start, horizon_months
                )
            unit_dataset = dataset_cache[dataset_key]

            units.append(
                PlannedSimulationUnit(
                    cohort=cohort,
                    parameter_config=param_config,
                    allocation_policy=allocation_policy,
                    withdrawal_policy=withdrawal_policy,
                    initial_portfolio=portfolio,
                    dataset=unit_dataset,
                    horizon_months=horizon_months,
                    final_value_target=final_value_target,
                    withdrawal_base=withdrawal_base,
                )
            )

        return units

    def _load_cohort_by_id(self, conn: sqlite3.Connection, cohort_id: str) -> Any:
        """Load cohort specification by persistent ID."""
        row = conn.execute(
            "SELECT start_date, cohort_ref FROM cohorts WHERE cohort_id = ?", (cohort_id,)
        ).fetchone()

        if not row:
            raise Exception(f"Cohort not found: {cohort_id}")

        from datetime import date

        from fbf.core.study.internal.cohort.specification import CohortSpecification

        return CohortSpecification(
            start_date=date.fromisoformat(row[0]),
            id=row[1],
        )

    def _load_parameter_config(self, conn: sqlite3.Connection, param_config_id: str) -> Any:
        """Load parameter configuration by ID."""
        row = conn.execute(
            "SELECT params_json FROM parameter_configurations WHERE param_config_id = ?",
            (param_config_id,),
        ).fetchone()

        if not row:
            raise Exception(f"Parameter config not found: {param_config_id}")

        from fbf.core.study.internal.parameter.configuration import ParameterConfiguration
        return ParameterConfiguration(values=json.loads(row[0]))

    def _load_allocation_policy(
        self, conn: sqlite3.Connection, policy_id: str, context: PersistenceReconstructionContext
    ) -> Any:
        """Load allocation policy by ID."""
        return self._load_policy(conn, policy_id, context)

    def _load_withdrawal_policy(
        self, conn: sqlite3.Connection, policy_id: str, context: PersistenceReconstructionContext
    ) -> Any:
        """Load withdrawal policy by ID."""
        return self._load_policy(conn, policy_id, context)

    def _load_policy(
        self, conn: sqlite3.Connection, policy_id: str, context: PersistenceReconstructionContext
    ) -> Any:
        """Load policy by ID from policies table.

        Uses context.codecs for reconstruction when a registered codec exists.
        """
        row = conn.execute(
            "SELECT policy_type, params_json FROM policies WHERE policy_id = ?",
            (policy_id,),
        ).fetchone()

        if not row:
            raise Exception(f"Policy not found: {policy_id}")

        policy_type, params_json = row
        params = from_canonical_json(params_json)

        # Determine policy kind from stored type
        kind = "allocation" if policy_type == "AllocationPolicy" else "withdrawal"

        # Check for a registered codec
        codec = context.policy_codecs.get((kind, policy_type))
        if codec is not None:
            return codec.load(params)

        return self._persisted_policy_fallback(policy_type, params)

    def _load_portfolio(self, conn: sqlite3.Connection, initial_portfolio_json: str) -> Any:
        """Load portfolio from serialized holdings."""
        data = json.loads(initial_portfolio_json)

        holdings = []
        for h in data["holdings"]:
            from fbf.core.domain.model.portfolio import AssetHolding
            holdings.append(
                AssetHolding(
                    asset_class=self._load_asset_class(conn, h["asset_class_id"]),
                    units=deserialize_decimal(h["units"]),
                )
            )

        from fbf.core.domain.model.portfolio import Portfolio
        return Portfolio(holdings=tuple(holdings))

    def _get_experiment_id_by_policy(self, policy_id: str, conn: sqlite3.Connection) -> str:
        """Get experiment ID for a policy (required for experiment_policies)."""
        row = conn.execute(
            "SELECT experiment_id FROM experiment_policies WHERE policy_id = ?", (policy_id,)
        ).fetchone()

        if not row:
            raise Exception(f"Policy not associated with experiment: {policy_id}")

        exp_id: str = row[0]
        return exp_id

    def _save_simulation_results(
        self,
        conn: sqlite3.Connection,
        result_id: str,
        simulation_results: tuple[Any, ...],
        context: PersistenceReconstructionContext,
    ) -> None:
        """Save all simulation results for a result ID.

        Uses context.simulation_result_codec for serialization.
        """
        for unit_index, unit_result in enumerate(simulation_results):
            self._save_simulation_result(conn, result_id, unit_index, unit_result, context)

    def _save_simulation_result(
        self,
        conn: sqlite3.Connection,
        result_id: str,
        unit_index: int,
        unit_result: Any,
        context: PersistenceReconstructionContext,
    ) -> None:
        """Save a single simulation result with timeline and statistics.

        Section 12.1: Uses registered SimulationResultCodec for serialization.
        """
        self._save_result_asset_classes(conn, unit_result)

        # Use context codec for serialization
        serialized = context.simulation_result_codec.dump(unit_result)

        # serialized provides statistics_payload_json and monthly_payloads_json
        # Each monthly_payload goes in its own row; the final row carries statistics
        monthly_payloads = list(serialized.monthly_payloads_json)
        statistics_payload = serialized.statistics_payload_json

        # Ensure at least one row per unit (empty timeline still needs a result marker)
        if not monthly_payloads:
            monthly_payloads.append(json.dumps({"dummy": True}))

        for month_idx, monthly_payload in enumerate(monthly_payloads):
            is_final = 1 if month_idx == len(monthly_payloads) - 1 else 0
            stats_json = statistics_payload if is_final else None

            conn.execute(
                """
                INSERT INTO simulation_results (
                    execution_result_id, unit_index, month_index, monthly_payload_json,
                    statistics_payload_json, final_month
                ) VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    result_id,
                    unit_index,
                    month_idx,
                    monthly_payload,
                    stats_json,
                    is_final,
                ),
            )

    def _save_result_asset_classes(
        self, conn: sqlite3.Connection, unit_result: SimulationResult
    ) -> None:
        """Persist every AssetClass referenced by a simulation result."""
        for monthly in unit_result.timeline.monthly_results:
            for asset in monthly.market_snapshot.index_levels:
                self._save_asset_class(conn, asset)
            for holding in monthly.portfolio.holdings:
                self._save_asset_class(conn, holding.asset_class)
            if monthly.allocation is not None:
                for asset in monthly.allocation.weights:
                    self._save_asset_class(conn, asset)
            if monthly.allocation_target is not None:
                for asset in monthly.allocation_target.weights:
                    self._save_asset_class(conn, asset)

    def _load_simulation_results(
        self, conn: sqlite3.Connection, result_id: str, context: PersistenceReconstructionContext
    ) -> Any:
        """Load simulation results ordered by unit and month.

        Section 12.1-12.2: Uses registered SimulationResultCodec for reconstruction.
        Groups monthly rows per unit, then calls codec.load() once per unit.
        """
        rows = conn.execute(
            """
            SELECT unit_index, month_index, monthly_payload_json,
                   statistics_payload_json, final_month
            FROM simulation_results
            WHERE execution_result_id = ?
            ORDER BY unit_index, month_index
            """,
            (result_id,),
        ).fetchall()

        # Group rows by unit_index
        units_data: OrderedDict[int, dict[str, Any]] = OrderedDict()
        for (
            unit_index,
            _month_index,
            monthly_payload_json,
            statistics_payload_json,
            final_month,
        ) in rows:
            if unit_index not in units_data:
                units_data[unit_index] = {"monthly_payloads": [], "statistics_payload": None}
            units_data[unit_index]["monthly_payloads"].append(monthly_payload_json)
            if final_month:
                units_data[unit_index]["statistics_payload"] = statistics_payload_json

        simulation_results = []
        for unit_index, data in units_data.items():
            # Use context codec to reconstruct the SimulationResult
            if data["statistics_payload"] is None:
                raise PersistenceError(f"Missing statistics payload for unit {unit_index}")
            result = context.simulation_result_codec.load(
                statistics_payload_json=data["statistics_payload"],
                monthly_payloads_json=data["monthly_payloads"],
            )
            simulation_results.append(result)

        return simulation_results

    def get_available_parameters(self, result_id: str) -> list[dict[str, Any]] | None:
        """Return unique parameter selectors for an execution result.

        Returns ``None`` when the result_id does not exist.
        Returns a list of dicts, each with:
            - equity_allocation: float
            - withdrawal_rate: float
        Ordered by equity_allocation, withdrawal_rate.

        The selector is ``(equity_allocation, withdrawal_rate)``.
        ``horizon_years`` is NOT included — it is derived from matching
        configurations when the grid is requested.

        Explicit multi-asset configurations (which carry no ``equity_allocation``
        axis) are filtered out by the query, so they never yield a NULL selector.
        When the result has only explicit configurations the returned list is
        empty; ``None`` is reserved for a missing result_id.
        """
        with self._connect() as conn:
            erow = conn.execute(
                "SELECT result_id FROM execution_results "
                "WHERE result_id = ? AND status = 'completed'",
                (result_id,),
            ).fetchone()
            if not erow:
                return None

            rows = conn.execute(
                """
                SELECT DISTINCT
                    json_extract(pc.params_json, '$.equity_allocation') AS equity_allocation,
                    json_extract(pc.params_json, '$.withdrawal_rate')  AS withdrawal_rate
                FROM planned_units pu
                JOIN parameter_configurations pc ON pu.param_config_id = pc.param_config_id
                JOIN execution_results er ON er.plan_id = pu.plan_id
                WHERE er.result_id = ? AND er.status = 'completed'
                  AND json_extract(pc.params_json, '$.equity_allocation') IS NOT NULL
                ORDER BY equity_allocation, withdrawal_rate
                """,
                (result_id,),
            ).fetchall()

            return [
                {"equity_allocation": float(r[0]), "withdrawal_rate": float(r[1])}
                for r in rows
            ]

    def get_cohort_horizon_grid(
        self,
        result_id: str,
        equity_allocation: float,
        withdrawal_rate: float,
    ) -> dict[str, Any] | None:
        """Return the cohort × horizon success/failure grid for a parameter set.

        Returns ``None`` when:
          - result_id does not exist
          - No units match the parameter filter

        The query resolves matching param_config_ids via SQL ``json_extract``
        filtering on the parameter_configurations table, then reads only the
        matching simulation results. No full-scan of simulation_results occurs.

        Explicit multi-asset configurations (no ``equity_allocation`` axis) do
        not match the ``equity_allocation`` equality filter, so they are
        excluded; a result containing only such configurations therefore has no
        matching units and returns ``None``.

        Returned dict keys:
            - result_id: str
            - cohorts: list[str] — sorted unique cohort start dates
            - horizons: list[int] — sorted unique horizon years
            - parameters: dict — {"equity_allocation": float, "withdrawal_rate": float}
            - grid: dict with success, failure_month, terminal_wealth (list[list[...]])
            - total_units: int — units matching the filter
            - success_count: int
            - failure_count: int
        """
        with self._connect() as conn:
            erow = conn.execute(
                "SELECT result_id FROM execution_results "
                "WHERE result_id = ? AND status = 'completed'",
                (result_id,),
            ).fetchone()
            if not erow:
                return None

            stats_rows = conn.execute(
                """
                SELECT
                    c.start_date AS cohort_start_date,
                    json_extract(pc.params_json, '$.horizon_years') AS horizon_years,
                    sr.statistics_payload_json
                FROM simulation_results sr
                JOIN execution_results er ON sr.execution_result_id = er.result_id
                JOIN planned_units pu ON pu.plan_id = er.plan_id
                    AND pu.unit_index = sr.unit_index
                JOIN cohorts c ON pu.cohort_id = c.cohort_id
                JOIN parameter_configurations pc ON pu.param_config_id = pc.param_config_id
                WHERE sr.execution_result_id = ?
                  AND sr.final_month = 1
                  AND json_extract(pc.params_json, '$.equity_allocation') = ?
                  AND json_extract(pc.params_json, '$.withdrawal_rate') = ?
                ORDER BY c.start_date, horizon_years
                """,
                (result_id, equity_allocation, withdrawal_rate),
            ).fetchall()

            if not stats_rows:
                return None

            cohorts_set: set[str] = set()
            horizons_set: set[int] = set()
            grid_data: list[dict[str, Any]] = []
            success_count = 0
            failure_count = 0

            for cohort_start_date, horizon_years, stats_json in stats_rows:
                cohorts_set.add(cohort_start_date)
                horizon_int = int(horizon_years)
                horizons_set.add(horizon_int)

                stats: dict[str, Any] = {}
                if stats_json:
                    stats = json.loads(stats_json)

                success = bool(stats.get("success", False))
                if success:
                    success_count += 1
                else:
                    failure_count += 1

                fw_raw = stats.get("final_wealth_amount", "0")
                terminal_wealth = float(fw_raw) if isinstance(fw_raw, (int, float, str)) else 0.0

                grid_data.append({
                    "cohort": cohort_start_date,
                    "horizon": horizon_int,
                    "success": success,
                    "failure_month": stats.get("failure_month"),
                    "terminal_wealth": terminal_wealth,
                })

            cohorts = sorted(cohorts_set)
            horizons = sorted(horizons_set)

            cohort_idx = {c: i for i, c in enumerate(cohorts)}
            horizon_idx = {h: i for i, h in enumerate(horizons)}

            n_cohorts = len(cohorts)
            n_horizons = len(horizons)

            success_grid: list[list[bool]] = [
                [False] * n_horizons for _ in range(n_cohorts)
            ]
            failure_month_grid: list[list[int | None]] = [
                [None] * n_horizons for _ in range(n_cohorts)
            ]
            terminal_wealth_grid: list[list[float]] = [
                [0.0] * n_horizons for _ in range(n_cohorts)
            ]

            for d in grid_data:
                ci = cohort_idx[d["cohort"]]
                hi = horizon_idx[d["horizon"]]
                success_grid[ci][hi] = d["success"]
                failure_month_grid[ci][hi] = d["failure_month"]
                terminal_wealth_grid[ci][hi] = d["terminal_wealth"]

            return {
                "result_id": result_id,
                "cohorts": cohorts,
                "horizons": horizons,
                "parameters": {
                    "equity_allocation": equity_allocation,
                    "withdrawal_rate": withdrawal_rate,
                },
                "grid": {
                    "success": success_grid,
                    "failure_month": failure_month_grid,
                    "terminal_wealth": terminal_wealth_grid,
                },
                "total_units": len(grid_data),
                "success_count": success_count,
                "failure_count": failure_count,
            }

    def _retry_on_lock(self, operation: Any, *args: Any, **kwargs: Any) -> Any:
        """Retry the operation with exponential backoff on SQLite lock errors."""
        max_retries = 5
        retry_delays = [50, 100, 200, 400, 400]
        last_error = None

        for i in range(max_retries):
            try:
                return operation(*args, **kwargs)
            except sqlite3.OperationalError as e:
                last_error = e
                if "database is locked" in str(e).lower() and i < len(retry_delays):
                    import time
                    time.sleep(retry_delays[i] / 1000.0)
                    continue
        if last_error:
            raise last_error
        raise PersistenceError("Maximum retries exceeded")
        raise last_error

SQLiteStudyRepository = SQLiteRepository
