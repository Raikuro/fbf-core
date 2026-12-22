"""Test-only evidence helpers for the recovered Part 52 workbook.

The helpers read the deterministic workbook-evidence manifest and exercise the
independent formula evaluator against the recovered 1929/1965 cohorts and
cached scenario summaries. They do not call the production Part 52 kernel and
do not claim to replay Frontline GRG or reproduce Solver optimization for
cached scenario blocks.
"""

from __future__ import annotations

import copy
import csv
import json
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from typing import Any, cast

from tests.support.ern import part52_workbook_formula as formula

_FIXTURE_DIR = Path(__file__).resolve().parents[2] / "fixtures" / "ern"
EVIDENCE_PATH = _FIXTURE_DIR / "part52_solver_workbook_evidence.json"
FIXTURE_1929_PATH = _FIXTURE_DIR / "part52_solver_workbook_1929_08.csv"
CASE_STUDY_1965_PATH = _FIXTURE_DIR / "part52_solver_workbook_1965_10_case_study.csv"
CASE_STUDY_1929_PATH = _FIXTURE_DIR / "part52_solver_workbook_1929_08_case_study.csv"

_ZERO = Decimal("0")
_ONE = Decimal("1")
_LTV_FLOOR = Decimal("1.01")
_BASE_CASE_WITHDRAWAL_RATE = Decimal("0.04")
_BASE_CASE_BORROW_PCT = Decimal("0.25")
_B25_DISPLAY_LABELS = {
    "SPX": "1",
    "SPX-TR": "2",
    "Real SPX-TR": "3",
    "SPX-TR-Real": "3",
    "PortfOnTrack": "4",
}
_BLANK_INPUT_DEFAULTS = {
    "B22": "0",
    "B23": "0",
    "B24": "0",
    "B25": "3",
}
_CASE_STUDY_RATE_ASSUMPTIONS = {
    "loan_0_5_over_ffr": {"B20": "0.005", "M36": "0", "M34": "0.015"},
    "loan_1_25_over_ffr": {"B20": "0.0125", "M36": "0", "M34": "0.015"},
    "loan_2_75_over_ffr": {"B20": "0.0275", "M36": "0", "M34": "0.015"},
    "loan_1_5_real": {"B20": "0.005", "M36": "1", "M34": "0.015"},
}
_CASE_STUDY_LTV_FIELDS = {
    "loan_0_5_over_ffr": "ltv_0_5_over_ffr",
    "loan_1_25_over_ffr": "ltv_1_25_over_ffr",
    "loan_2_75_over_ffr": "ltv_2_75_over_ffr",
    "loan_1_5_real": "ltv_1_5_real",
}
_CASE_STUDY_COLUMNS = (
    "t",
    "portfolio",
    "loan_0_5_over_ffr",
    "loan_1_25_over_ffr",
    "loan_2_75_over_ffr",
    "loan_1_5_real",
    "ltv_0_5_over_ffr",
    "ltv_1_25_over_ffr",
    "ltv_2_75_over_ffr",
    "ltv_1_5_real",
)


@dataclass(frozen=True)
class ScenarioEvidence:
    """One cached scenario summary in a workbook scenario block."""

    block_id: str
    cohort: str
    name: str
    column: str
    cells: dict[str, dict[str, Any]]

    def cached_decimal(self, row: str) -> Decimal:
        cell = self.cells[row]
        value = cell.get("cached_value")
        if value is None:
            raise ValueError(f"Scenario {self.block_id}/{self.name} row {row} has no cached value")
        return Decimal(str(value))


def load_evidence(path: Path = EVIDENCE_PATH) -> dict[str, Any]:
    """Load the recovered workbook-evidence manifest."""
    with path.open(encoding="utf-8") as handle:
        data = json.load(handle)
    if not isinstance(data, dict):
        raise ValueError("Part 52 workbook evidence must be a JSON object")
    return cast(dict[str, Any], data)


def load_scenarios(evidence: dict[str, Any] | None = None) -> tuple[ScenarioEvidence, ...]:
    """Return all cached scenario summaries from the evidence manifest."""
    manifest = evidence if evidence is not None else load_evidence()
    result: list[ScenarioEvidence] = []
    for block in manifest["scenario_blocks"]:
        block_id = str(block["id"])
        cohort = str(block["cohort"])
        for scenario in block["scenarios"]:
            result.append(
                ScenarioEvidence(
                    block_id=block_id,
                    cohort=cohort,
                    name=str(scenario["name"]),
                    column=str(scenario["column"]),
                    cells=cast(dict[str, dict[str, Any]], scenario["cells"]),
                )
            )
    return tuple(result)


def _cohort_input_rows(cohort: str) -> tuple[dict[str, str], ...]:
    if cohort == "1965-10":
        return formula.load_input_rows()
    if cohort == "1929-08":
        return formula.load_input_rows(FIXTURE_1929_PATH)
    raise ValueError(f"Unsupported Part 52 workbook cohort: {cohort!r}")


def _workbook_inputs_for_scenario(scenario: ScenarioEvidence) -> dict[str, str]:
    base = formula.load_spec()["workbook_inputs"]
    result = {str(key): str(value) for key, value in base.items()}
    cell_to_input = {
        "2": "B2",
        "3": "B3",
        "5": "B5",
        "6": "B6",
        "7": "B7",
        "8": "B8",
        "9": "B9",
        "10": "B10",
        "20": "B20",
        "22": "B22",
        "23": "B23",
        "24": "B24",
        "25": "B25",
        "28": "B28",
    }
    for row, input_cell in cell_to_input.items():
        if row not in scenario.cells:
            if input_cell in _BLANK_INPUT_DEFAULTS:
                result[input_cell] = _BLANK_INPUT_DEFAULTS[input_cell]
            continue
        raw = str(scenario.cells[row]["cached_value"])
        if input_cell == "B25":
            result[input_cell] = _B25_DISPLAY_LABELS.get(raw, raw)
        else:
            result[input_cell] = raw
    for input_cell in ("B22", "B23", "B24", "B25"):
        if input_cell not in result:
            result[input_cell] = _BLANK_INPUT_DEFAULTS[input_cell]
    return result


def evaluate_scenario(
    scenario: ScenarioEvidence,
    *,
    spec: dict[str, Any] | None = None,
) -> formula.Part52WorkbookEvaluation:
    """Evaluate one cached scenario at its recorded WR/Borrow% inputs."""
    scenario_spec = copy.deepcopy(spec if spec is not None else formula.load_spec())
    scenario_spec["workbook_inputs"] = _workbook_inputs_for_scenario(scenario)
    rows = _cohort_input_rows(scenario.cohort)
    return formula.evaluate_part52_workbook(
        scenario_spec,
        rows,
        withdrawal_rate=scenario.cached_decimal("11"),
        borrow_pct=scenario.cached_decimal("21"),
    )


SCENARIO_FORMULA_REPRODUCED_ROWS = (
    "12",
    "13",
    "14",
    "15",
    "16",
    "17",
    "26",
    "27",
    "29",
)
SCENARIO_CACHED_EVIDENCE_ONLY_ROWS = ("10", "18")


def scenario_output_values(
    evaluation: formula.Part52WorkbookEvaluation,
    *,
    baseline_swr: Decimal,
) -> dict[str, Decimal]:
    """Return formula-reproduced scenario output rows from an evaluation.

    Row 13 reproduces the workbook improvement formula ``WR / baseline_SWR - 1``
    using the scenario's cached baseline SWR (row 10). Baseline SWR and real
    IRR (row 18) remain cached evidence only.
    """
    if baseline_swr == _ZERO:
        raise ValueError("Scenario baseline SWR must be non-zero")
    return {
        "12": evaluation.monthly_consumption,
        "13": evaluation.withdrawal_rate / baseline_swr - _ONE,
        "14": evaluation.final_portfolio,
        "15": evaluation.final_debt,
        "16": evaluation.final_net_worth,
        "17": evaluation.min_net_worth,
        "26": Decimal(evaluation.draw_months),
        "27": Decimal(evaluation.repayment_months),
        "29": evaluation.max_ltv,
    }


def _base_case_scenario(cohort: str, evidence: dict[str, Any]) -> ScenarioEvidence:
    for scenario in load_scenarios(evidence):
        if scenario.cohort == cohort and scenario.name == "Base Case":
            return scenario
    raise ValueError(f"No Base Case scenario found for cohort {cohort!r}")


def _base_case_inputs(cohort: str, evidence: dict[str, Any]) -> dict[str, str]:
    scenario = _base_case_scenario(cohort, evidence)
    inputs = _workbook_inputs_for_scenario(scenario)
    inputs["B22"] = "0"
    inputs["B23"] = "0"
    inputs["B24"] = "0"
    inputs["B25"] = "3"
    inputs["M34"] = "0.015"
    return inputs


def evaluate_case_study_columns(
    cohort: str,
    *,
    evidence: dict[str, Any] | None = None,
    spec: dict[str, Any] | None = None,
) -> dict[str, tuple[Decimal, ...]]:
    """Reproduce the 361-row base-case portfolio, debt, and ratio columns."""
    manifest = evidence if evidence is not None else load_evidence()
    base_inputs = _base_case_inputs(cohort, manifest)
    rows = _cohort_input_rows(cohort)
    base_spec = copy.deepcopy(spec if spec is not None else formula.load_spec())
    result: dict[str, tuple[Decimal, ...]] = {}
    portfolio: tuple[Decimal, ...] | None = None
    for field, assumptions in _CASE_STUDY_RATE_ASSUMPTIONS.items():
        case_spec = copy.deepcopy(base_spec)
        inputs = dict(base_inputs)
        inputs.update(assumptions)
        case_spec["workbook_inputs"] = inputs
        evaluation = formula.evaluate_part52_workbook(
            case_spec,
            rows,
            withdrawal_rate=_BASE_CASE_WITHDRAWAL_RATE,
            borrow_pct=_BASE_CASE_BORROW_PCT,
        )
        if portfolio is None:
            portfolio = tuple(month.portfolio for month in evaluation.months)
            result["t"] = tuple(Decimal(month.t) for month in evaluation.months)
            result["portfolio"] = portfolio
        debts = tuple(month.debt for month in evaluation.months)
        result[field] = debts
        result[_CASE_STUDY_LTV_FIELDS[field]] = tuple(
            debt / asset if asset > _ZERO else _LTV_FLOOR
            for debt, asset in zip(debts, portfolio, strict=True)
        )
    return result


def load_case_study_rows(path: Path) -> tuple[dict[str, str], ...]:
    """Load a recovered case-study trajectory CSV fixture."""
    with path.open(newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        if tuple(reader.fieldnames or ()) != _CASE_STUDY_COLUMNS:
            raise ValueError(f"Unexpected case-study fixture columns: {reader.fieldnames!r}")
        rows = tuple({key: value or "" for key, value in row.items()} for row in reader)
    if len(rows) != formula_observation_count():
        raise ValueError(f"Case-study fixture has {len(rows)} rows")
    return rows


def formula_observation_count() -> int:
    """Return the recovered cohort observation count."""
    return int(formula.load_spec()["cohort"]["observation_count"])


__all__ = [
    "CASE_STUDY_1929_PATH",
    "CASE_STUDY_1965_PATH",
    "EVIDENCE_PATH",
    "FIXTURE_1929_PATH",
    "SCENARIO_CACHED_EVIDENCE_ONLY_ROWS",
    "SCENARIO_FORMULA_REPRODUCED_ROWS",
    "ScenarioEvidence",
    "evaluate_case_study_columns",
    "evaluate_scenario",
    "load_case_study_rows",
    "load_evidence",
    "load_scenarios",
    "scenario_output_values",
]
