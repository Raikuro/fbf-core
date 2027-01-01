"""HTTP routes of the service, and the errors that they answer. No route contains SQL."""

from __future__ import annotations

import json
import logging
import re
import threading
from collections.abc import AsyncIterator, Generator, Iterator
from contextlib import asynccontextmanager, contextmanager
from decimal import Decimal
from functools import partial
from itertools import chain
from typing import Annotated, Any
from uuid import UUID

import psycopg
from fastapi import Depends, FastAPI, Path as PathParameter, Query, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, StreamingResponse
from psycopg_pool import PoolClosed, PoolTimeout
from pydantic import BaseModel, ConfigDict, Field
from starlette.concurrency import run_in_threadpool
from starlette.exceptions import HTTPException
from starlette.types import Receive, Scope, Send

from fbf.api import __version__
from fbf.api.answers import (
    DefinitionAnswer,
    EstimateAnswer,
    FileAnswer,
    HealthAnswer,
    HighestRatesAnswer,
    OutcomePageAnswer,
    ResultsAnswer,
    RunAnswer,
    RunPageAnswer,
    RunStudyAnswer,
    TrajectoriesAnswer,
    error_answer,
    highest_rates_answer,
    outcome_answer,
    results_answer,
    run_answer,
    trajectories_answer,
)
from fbf.api.database import (
    SchemaError,
    create_pool,
    is_supervisor_running,
    prepare_schema,
    redact,
    snapshot,
)
from fbf.api.definitions import SearchWithExperiments, definition_text, study_mapping
from fbf.api.exports import (
    ConfigurationNotFound,
    ExportsBusy,
    outcomes_csv,
    summary_csv,
)
from fbf.api.files import FileNotStored, get_file, get_study_files, store_file
from fbf.api.middleware import LocalOnlyMiddleware
from fbf.api.runs import (
    RunIncomplete,
    RunNotFound,
    RunState,
    RunStateError,
    RunStudyChanged,
    StartStatesMissing,
    cancel_run,
    create_run,
    delete_run,
    find_highest_rates,
    get_cohorts,
    get_configurations,
    get_currency,
    get_definition_text,
    get_run,
    list_outcomes,
    list_runs,
    pause_run,
    resume_run,
    store_summary,
    summarize_results,
)
from fbf.api.settings import Settings
from fbf.api.start_states import MalformedCondition, NoCohortMatches, parse_conditions
from fbf.api.trajectories import (
    TrajectoriesBusy,
    TrajectoryOutcomeChanged,
    TrajectoryOutOfRange,
    TrajectoryUnavailable,
    calculate_trajectories,
)
from fbf.core import (
    CoreError,
    OpenStudy,
    StudyDefinition,
    __version__ as core_version,
    check_data_file,
    count_configurations,
    estimate_memory,
    open_study,
    plan_workers,
    split_cohorts,
)

_DATABASE_ERRORS = (psycopg.OperationalError, psycopg.InterfaceError, PoolTimeout, PoolClosed)
# What Core raises for a definition that it cannot read, or that it can read but cannot run.
_DEFINITION_ERRORS = (ValueError, TypeError, ArithmeticError, LookupError, RecursionError)
_STUDY_ERRORS = (ValueError, ArithmeticError, LookupError, CoreError)
# The integers of the database have nine digits and more, and a run never has that many.
_AFTER = re.compile(r"([0-9]{1,9}),([0-9]{1,9})")
_RETRY_AFTER_SECONDS = 5

_DEFINITION_BODY: dict[str, Any] = {
    "requestBody": {
        "required": True,
        "content": {
            "application/json": {
                "schema": {
                    "type": "object",
                    "description": "The text of Core's StudyDefinition.to_text(), as it is",
                }
            }
        },
    }
}

_FILE_BODY: dict[str, Any] = {
    "requestBody": {
        "required": True,
        "content": {
            "text/csv": {
                "schema": {
                    "type": "string",
                    "format": "binary",
                    "description": "A canonical date,value CSV data file",
                }
            }
        },
    }
}

_Start = Annotated[
    list[str] | None,
    Query(
        description="A condition on the market at the start, such as `cape>20`, `cape=none`, or "
        "`drawdown<=0.1`, a fraction of the highest level. Repeated, all must hold."
    ),
]

_CSV = "text/csv; charset=utf-8"
_CSV_ANSWER: dict[int | str, dict[str, Any]] = {200: {"content": {"text/csv": {}}}}

_log = logging.getLogger("fbf.api.app")


class _GeneratorResponse(StreamingResponse):
    """Send what was already read of a generator and then the rest, and close it at the end.

    Closing it gives back its database connection at once, also when the client goes away. A
    generator that fails leaves the body without its end, so the client sees that it is cut.
    """

    def __init__(self, first: bytes, rest: Generator[bytes], media_type: str) -> None:
        super().__init__(chain((first,), rest), media_type=media_type)
        self._generator = rest

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        try:
            await super().__call__(scope, receive, send)
        finally:
            await run_in_threadpool(self._generator.close)


class DefinitionRequest(BaseModel):
    """The body of ``POST /definitions``."""

    model_config = ConfigDict(extra="forbid", strict=True)

    study: dict[str, Any] = Field(description="The content of a study file, with ISO dates")
    initial_wealth: str = Field(default="1000000", description="Starting capital, in EUR")
    search_rates: bool = Field(
        default=False, description="Replace the withdrawal rates by 0 to 10 % in steps of 0.001"
    )


class ApiError(Exception):
    """An error with a status, a code, and a message for the JSON envelope."""

    def __init__(
        self,
        status: int,
        code: str,
        message: str,
        headers: dict[str, str] | None = None,
    ) -> None:
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message
        self.headers = headers


def _error_code(status: int) -> str:
    return {
        400: "bad_request",
        404: "not_found",
        405: "method_not_allowed",
    }.get(status, "error")


def _error_response(
    status: int, code: str, message: str, headers: dict[str, str] | None = None
) -> JSONResponse:
    return JSONResponse(
        status_code=status, content=error_answer(code, message), headers=headers
    )


@contextmanager
def _database(request: Request) -> Iterator[psycopg.Connection]:
    app = request.app
    try:
        with app.state.pool.connection() as connection:
            if not app.state.schema_ready:
                with app.state.schema_lock:
                    if not app.state.schema_ready:
                        prepare_schema(connection)
                        app.state.schema_ready = True
            yield connection
    except SchemaError as error:
        raise ApiError(503, "wrong_schema", str(error)) from error
    except _DATABASE_ERRORS as error:
        # An error that the server reports, such as a query that takes too long. Failures to
        # connect have no code, and the pool reports them.
        if isinstance(error, psycopg.Error) and error.sqlstate is not None:
            url = app.state.settings.database_url
            _log.warning("database error: %s", redact(str(error), url))
        raise ApiError(503, "database_unavailable", "the database does not answer") from error


async def _body(request: Request) -> bytes:
    return await request.body()


async def _definition_text(request: Request) -> str:
    data = await request.body()
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError as error:
        raise ApiError(400, "invalid_definition", "the body is not UTF-8 text") from error


def _parse_definition(text: str) -> StudyDefinition:
    try:
        definition = StudyDefinition.from_text(text)
        # A lone surrogate, in any string, could be stored but never written in an answer.
        json.dumps(json.loads(definition.to_text()), ensure_ascii=False).encode()
    except _DEFINITION_ERRORS as error:
        raise ApiError(400, "invalid_definition", str(error)) from error
    if "\x00" in definition.config.name:
        raise ApiError(400, "invalid_definition", "the study name contains a NUL character")
    return definition


@contextmanager
def _running_study() -> Iterator[None]:
    """Answer the errors of Core while it loads the data of a study or plans its run."""
    try:
        yield
    except OSError as error:
        # The message has the path of the file, so it goes only to the log.
        _log.warning("cannot read the data: %s", error)
        raise ApiError(
            503, "data_unavailable", "the data files of the service cannot be read"
        ) from error
    except _STUDY_ERRORS as error:
        raise ApiError(422, "definition_cannot_run", str(error)) from error


def _open_definition(text: str, request: Request, settings: Settings) -> OpenStudy:
    definition = _parse_definition(text)
    configurations = count_configurations(definition.config)
    if configurations > settings.max_configurations:
        raise ApiError(
            422,
            "too_many_configurations",
            f"the study has {configurations:,} configurations, and the limit is "
            f"{settings.max_configurations:,}. The limit is max_configurations, in the "
            "configuration file of the service",
        )
    files = None
    if definition.config.data_files is not None:
        # Loading the data takes long, so the connection is given back first.
        with _database(request) as connection:
            files = get_study_files(connection, definition)
    with _running_study():
        return open_study(definition, str(settings.data_dir), files=files)


def _parse_after(value: str | None) -> tuple[int, int] | None:
    if value is None:
        return None
    match = _AFTER.fullmatch(value)
    if match is None:
        raise ApiError(422, "validation_error", "after must be configuration_index,cohort_index")
    return int(match[1]), int(match[2])


@asynccontextmanager
async def _lifespan(app: FastAPI) -> AsyncIterator[None]:
    # The pool logs every attempt to connect. The reason is logged once, by database.py.
    logging.getLogger("psycopg.pool").disabled = True
    pool = create_pool(app.state.settings)
    app.state.pool = pool
    app.state.schema_ready = False
    app.state.schema_lock = threading.Lock()
    pool.open(wait=False)
    try:
        yield
    finally:
        pool.close()


def create_app(settings: Settings) -> FastAPI:
    """Build the application with its routes and lifespan."""
    app = FastAPI(title="fbf-api", version=__version__, lifespan=_lifespan)
    app.state.settings = settings
    app.add_middleware(LocalOnlyMiddleware, database_url=settings.database_url)

    @app.exception_handler(ApiError)
    async def api_error(_: Request, error: ApiError) -> JSONResponse:
        return _error_response(error.status, error.code, error.message, error.headers)

    @app.exception_handler(RunNotFound)
    async def run_not_found(_: Request, error: RunNotFound) -> JSONResponse:
        return _error_response(404, "run_not_found", str(error))

    @app.exception_handler(RunStateError)
    async def run_state_error(_: Request, error: RunStateError) -> JSONResponse:
        return _error_response(409, "run_state", str(error))

    @app.exception_handler(RunStudyChanged)
    async def run_study_changed(_: Request, error: RunStudyChanged) -> JSONResponse:
        return _error_response(409, "trajectories_changed", str(error))

    @app.exception_handler(RunIncomplete)
    async def run_incomplete(_: Request, error: RunIncomplete) -> JSONResponse:
        return _error_response(409, "run_incomplete", str(error))

    @app.exception_handler(MalformedCondition)
    async def malformed_condition(_: Request, error: MalformedCondition) -> JSONResponse:
        return _error_response(422, "validation_error", str(error))

    @app.exception_handler(NoCohortMatches)
    async def no_cohort_matches(_: Request, error: NoCohortMatches) -> JSONResponse:
        return _error_response(422, "no_matching_cohorts", str(error))

    @app.exception_handler(StartStatesMissing)
    async def start_states_missing(_: Request, error: StartStatesMissing) -> JSONResponse:
        return _error_response(409, "no_start_states", str(error))

    @app.exception_handler(TrajectoryUnavailable)
    async def trajectory_unavailable(_: Request, error: TrajectoryUnavailable) -> JSONResponse:
        return _error_response(409, "trajectories_not_available", str(error))

    @app.exception_handler(TrajectoryOutcomeChanged)
    async def trajectory_outcome_changed(
        _: Request, error: TrajectoryOutcomeChanged
    ) -> JSONResponse:
        return _error_response(409, "trajectories_changed", str(error))

    @app.exception_handler(TrajectoryOutOfRange)
    async def trajectory_out_of_range(_: Request, error: TrajectoryOutOfRange) -> JSONResponse:
        return _error_response(422, "validation_error", str(error))

    @app.exception_handler(ConfigurationNotFound)
    async def configuration_not_found(_: Request, error: ConfigurationNotFound) -> JSONResponse:
        return _error_response(422, "validation_error", str(error))

    @app.exception_handler(ExportsBusy)
    @app.exception_handler(TrajectoriesBusy)
    async def busy(_: Request, error: Exception) -> JSONResponse:
        headers = {"Retry-After": str(_RETRY_AFTER_SECONDS)}
        return _error_response(503, "busy", str(error), headers)

    @app.exception_handler(RequestValidationError)
    async def validation_error(_: Request, error: RequestValidationError) -> JSONResponse:
        details = []
        for item in error.errors():
            location = ".".join(str(part) for part in item.get("loc", ()))
            details.append(f"{location}: {item.get('msg', 'invalid value')}")
        return _error_response(422, "validation_error", "; ".join(details))

    @app.exception_handler(HTTPException)
    async def http_error(_: Request, error: HTTPException) -> JSONResponse:
        message = error.detail if isinstance(error.detail, str) else "request failed"
        return _error_response(error.status_code, _error_code(error.status_code), message)

    @app.get("/health")
    def health(request: Request) -> HealthAnswer:
        """Versions, and whether a supervisor is running. Without one, no study advances."""
        with _database(request) as connection:
            supervisor_running = is_supervisor_running(connection)
        return {
            "version": __version__,
            "core_version": core_version,
            "supervisor_running": supervisor_running,
        }

    @app.post("/files", openapi_extra=_FILE_BODY)
    def store_file_route(
        request: Request,
        content: Annotated[bytes, Depends(_body)],
    ) -> FileAnswer:
        """Store a canonical CSV data file by its SHA-256.

        The same content is stored once, and the answer gives the hash that a study names in
        `dataset.files`.
        """
        try:
            check_data_file(content)
        except ValueError as error:
            raise ApiError(400, "invalid_file", str(error)) from error
        with _database(request) as connection:
            return {"sha256": store_file(connection, content)}

    @app.get(
        "/files/{sha256}",
        response_class=Response,
        responses={200: {"content": {"text/csv": {}}}},
    )
    def get_file_route(
        request: Request, sha256: Annotated[str, PathParameter(pattern="^[0-9a-f]{64}$")]
    ) -> Response:
        """Return a stored data file by its SHA-256."""
        with _database(request) as connection:
            try:
                content = get_file(connection, sha256)
            except FileNotStored as error:
                raise ApiError(404, "file_not_found", str(error)) from error
        return Response(content, media_type=_CSV)

    @app.post("/definitions")
    def create_definition_route(body: DefinitionRequest) -> DefinitionAnswer:
        """Read a study, and give its definition and what Core understood of it.

        It needs neither the database nor the data files, and the limit of configurations is
        checked only when the definition is sent to `/estimates` or `/runs`.
        """
        try:
            text = definition_text(body.study, body.initial_wealth, body.search_rates)
        except SearchWithExperiments as error:
            raise ApiError(400, "search_with_experiments", str(error)) from error
        except _DEFINITION_ERRORS as error:
            # The message can quote a text of the study that has no UTF-8 form.
            message = str(error).encode(errors="backslashreplace").decode()
            raise ApiError(400, "invalid_definition", message) from error
        definition = _parse_definition(text)
        return {
            "definition": text,
            "definition_hash": definition.definition_hash,
            "study_name": definition.config.name,
            "configurations": count_configurations(definition.config),
            "study": study_mapping(definition),
        }

    @app.post("/estimates", openapi_extra=_DEFINITION_BODY)
    def estimate(
        request: Request,
        text: Annotated[str, Depends(_definition_text)],
    ) -> EstimateAnswer:
        study = _open_definition(text, request, settings)
        with _running_study():
            plan = plan_workers(study, memory_limit_bytes=settings.memory_limit_bytes)
            estimate_value = estimate_memory(study, max_units=plan.max_units)
            batches = split_cohorts(study, max_units=plan.max_units)
        return {
            "study_name": study.definition.config.name,
            "simulations": estimate_value.units,
            "run_bytes": estimate_value.run_bytes,
            "batch_units": estimate_value.batch_units,
            "batch_bytes": estimate_value.batch_bytes,
            "batches": len(batches),
            "workers": min(plan.workers, settings.max_workers),
        }

    @app.post("/runs", status_code=202, openapi_extra=_DEFINITION_BODY)
    def create_run_route(
        request: Request,
        response: Response,
        text: Annotated[str, Depends(_definition_text)],
    ) -> RunAnswer:
        study = _open_definition(text, request, settings)
        with _running_study(), _database(request) as connection:
            run = create_run(connection, study, settings)
        response.headers["Location"] = f"/runs/{run.uuid}"
        return run_answer(run, settings.max_workers)

    @app.get("/runs")
    def list_runs_route(
        request: Request,
        state: RunState | None = None,
        limit: Annotated[int, Query(ge=1, le=200)] = 50,
        before: UUID | None = None,
    ) -> RunPageAnswer:
        with _database(request) as connection:
            rows = list_runs(connection, state, limit=limit + 1, before=before)
        next_value: str | None = None
        if len(rows) > limit:
            rows = rows[:limit]
            next_value = str(rows[-1].uuid)
        return {
            "runs": [run_answer(run, settings.max_workers) for run in rows],
            "next": next_value,
        }

    @app.get("/runs/{uuid}")
    def get_run_route(request: Request, uuid: UUID) -> RunAnswer:
        with _database(request) as connection:
            return run_answer(get_run(connection, uuid), settings.max_workers)

    @app.post("/runs/{uuid}/pause")
    def pause_run_route(request: Request, uuid: UUID) -> RunAnswer:
        with _database(request) as connection:
            return run_answer(pause_run(connection, uuid), settings.max_workers)

    @app.post("/runs/{uuid}/resume")
    def resume_run_route(request: Request, uuid: UUID) -> RunAnswer:
        with _database(request) as connection:
            return run_answer(resume_run(connection, uuid), settings.max_workers)

    @app.post("/runs/{uuid}/cancel")
    def cancel_run_route(request: Request, uuid: UUID) -> RunAnswer:
        with _database(request) as connection:
            return run_answer(cancel_run(connection, uuid), settings.max_workers)

    @app.delete("/runs/{uuid}", status_code=204)
    def delete_run_route(request: Request, uuid: UUID) -> None:
        """Delete a completed, failed, or cancelled run and its results. It cannot be undone."""
        with _database(request) as connection:
            delete_run(connection, uuid)

    @app.get(
        "/runs/{uuid}/definition",
        response_class=Response,
        responses={200: _DEFINITION_BODY["requestBody"]},
    )
    def get_definition_route(request: Request, uuid: UUID) -> Response:
        with _database(request) as connection:
            text = get_definition_text(connection, uuid)
        return Response(content=text, media_type="application/json")

    @app.get("/runs/{uuid}/study")
    def get_study_route(request: Request, uuid: UUID) -> RunStudyAnswer:
        """The study and the capital of a run, as `POST /definitions` takes them."""
        with _database(request) as connection:
            text = get_definition_text(connection, uuid)
        try:
            definition = StudyDefinition.from_text(text)
            study = study_mapping(definition)
        except _DEFINITION_ERRORS as error:
            raise ApiError(
                409,
                "study_unreadable",
                f"the installed fbf-core cannot read the study of this run: {error}",
            ) from error
        return {
            "study": study,
            "initial_wealth": format(definition.initial_wealth.amount, "f"),
        }

    @app.get("/runs/{uuid}/results")
    def get_results_route(
        request: Request, uuid: UUID, start: _Start = None
    ) -> ResultsAnswer:
        """The figures of each configuration, over all the cohorts or those that meet `start`."""
        conditions = parse_conditions(start or ())
        with _database(request) as connection:
            if not conditions:
                store_summary(connection, uuid)
            with snapshot(connection):
                summary = summarize_results(connection, uuid, conditions)
                configurations = get_configurations(connection, uuid)
                currency = get_currency(connection, uuid)
        return results_answer(summary, configurations, currency)

    @app.get("/runs/{uuid}/highest-rates")
    def get_highest_rates_route(
        request: Request,
        uuid: UUID,
        target: Annotated[Decimal, Query(gt=0, le=1, max_digits=7, decimal_places=6)],
        start: _Start = None,
    ) -> HighestRatesAnswer:
        """Highest withdrawal rate of a completed run that a share of the cohorts survives.

        There is one for each combination of the other parameters: the highest of the rates in the
        study for which it and every lower one reach `target`, such as 0.95. It is null if not even
        the lowest does. `next_rate` is the lowest that does not, and is null if all do. With
        `start`, the share is that of the cohorts that meet it.
        """
        conditions = parse_conditions(start or ())
        with _database(request) as connection:
            if not conditions:
                store_summary(connection, uuid)
            with snapshot(connection):
                rates, successes, cohorts = find_highest_rates(
                    connection, uuid, target, conditions
                )
        return highest_rates_answer(target, rates, successes, cohorts)

    @app.get("/runs/{uuid}/outcomes")
    def get_outcomes_route(
        request: Request,
        uuid: UUID,
        configuration_index: Annotated[int | None, Query(ge=0, lt=2**31)] = None,
        after: str | None = None,
        limit: Annotated[int, Query(ge=1, le=10_000)] = 1000,
    ) -> OutcomePageAnswer:
        """Saved simulations, by configuration and cohort, one page at a time.

        Pass `next` as `after` to read the following page. While a run is unfinished, more
        simulations can be saved before the place that a page has reached. So a listing is whole
        only if its first page said `complete: true`.
        """
        parsed_after = _parse_after(after)
        with _database(request) as connection, snapshot(connection):
            complete = get_run(connection, uuid).state == "completed"
            cohorts = get_cohorts(connection, uuid)
            outcomes = list_outcomes(
                connection,
                uuid,
                configuration_index=configuration_index,
                after=parsed_after,
                limit=limit + 1,
            )
        next_value: str | None = None
        if len(outcomes) > limit:
            outcomes = outcomes[:limit]
            last = outcomes[-1]
            next_value = f"{last.configuration_index},{last.cohort_index}"
        return {
            "complete": complete,
            "outcomes": [
                outcome_answer(outcome, cohorts[outcome.cohort_index]) for outcome in outcomes
            ],
            "next": next_value,
        }

    @app.get("/runs/{uuid}/summary.csv", response_class=Response, responses=_CSV_ANSWER)
    def get_summary_csv_route(
        request: Request,
        uuid: UUID,
        configuration_index: Annotated[int | None, Query(ge=0, lt=2**31)] = None,
    ) -> Response:
        """The figures of each configuration of a completed run, one line for each."""
        with _database(request) as connection:
            content = summary_csv(connection, uuid, configuration_index)
        return Response(content, media_type=_CSV)

    @app.get("/runs/{uuid}/outcomes.csv", response_class=Response, responses=_CSV_ANSWER)
    def get_outcomes_csv_route(
        request: Request,
        uuid: UUID,
        configuration_index: Annotated[int | None, Query(ge=0, lt=2**31)] = None,
    ) -> Response:
        """Every simulation of a completed run, by configuration and cohort, one line for each.

        The body is sent while it is read, in chunks. If it cannot be sent whole, it ends without
        its last chunk, which HTTP clients report as an error.
        """
        chunks = outcomes_csv(partial(_database, request), uuid, configuration_index)
        # The first one is read here, so that a refusal has its own status.
        return _GeneratorResponse(next(chunks), chunks, _CSV)

    # The answer is only described by its model: checking megabytes against it would be slow.
    @app.get(
        "/runs/{uuid}/trajectories",
        response_class=JSONResponse,
        responses={200: {"model": TrajectoriesAnswer}},
    )
    def get_trajectories_route(
        request: Request,
        uuid: UUID,
        configuration_index: Annotated[int, Query(ge=0)],
        first_cohort: Annotated[int, Query(ge=0)],
        cohorts: Annotated[int, Query(ge=1, le=100)] = 1,
    ) -> Response:
        try:
            trajectories = calculate_trajectories(
                partial(_database, request),
                settings,
                uuid,
                configuration_index,
                range(first_cohort, first_cohort + cohorts),
            )
        except TrajectoryOutOfRange:
            raise
        except OSError as error:
            _log.warning("cannot read the data: %s", error)
            raise ApiError(
                409, "data_unavailable", "the data files of the service cannot be read"
            ) from error
        except _STUDY_ERRORS as error:
            _log.warning("the study of run %s cannot be opened: %s", uuid, error)
            raise ApiError(
                409,
                "trajectories_changed",
                "the study of this run cannot run with the current data. Run the study again",
            ) from error
        # Built here, in a thread of its own, so that megabytes are not written on the event loop.
        return JSONResponse(
            trajectories_answer(configuration_index, first_cohort, trajectories)
        )

    return app
