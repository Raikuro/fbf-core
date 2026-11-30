"""Concrete implementations of persistence codec protocols.

Provides production-ready implementations of the three codec
protocols required by PersistenceReconstructionContext:

- CanonicalDatasetLoader: loads the canonical dataset from CSV files
  via ``data_dir``.
- AllocationPolicyCodec: PolicyCodec for AllocationPolicy compatible objects
- WithdrawalPolicyCodec: PolicyCodec for WithdrawalPolicy compatible objects
- SimulationResultCodec: Codec for SimulationResult objects
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import TYPE_CHECKING, Any

from fbf.core.persistence.studies.sqlite.errors import UnsupportedSerializationError
from fbf.core.persistence.studies.sqlite.policy_data import (
    PersistedAllocationPolicy,
    PersistedWithdrawalPolicy,
    allocation_policy_from_parameters,
    withdrawal_policy_from_parameters,
)
from fbf.core.persistence.studies.sqlite.serializers import to_canonical_json

if TYPE_CHECKING:
    from fbf.core.domain.model.asset import AssetClass
    from fbf.core.domain.model.dataset import Dataset
    from fbf.core.domain.policies.decisions import WithdrawalDecision
    from fbf.core.execution.pipeline.simulation import MonthlyResult, SimulationResult

from fbf.core.persistence.studies.sqlite.sqlite_repository import (
    JSONScalar,
    JSONValue,
    PolicyKind,
    SerializedSimulationResult,
)


class CanonicalDatasetLoader:
    """Loads the canonical dataset from CSV files via ``data_dir``.

    This is the only supported dataset loading path. There is no
    dataset identifier, version, or in-memory fallback.
    """

    def __init__(self, data_dir: str) -> None:
        self._data_dir = data_dir

    def load(self) -> Dataset:
        from fbf.core.datasets import load_canonical_dataset

        return load_canonical_dataset(Path(self._data_dir))


_ConcreteAllocationPolicy = PersistedAllocationPolicy
_ConcreteWithdrawalPolicy = PersistedWithdrawalPolicy


class AllocationPolicyCodec:
    """Codec for AllocationPolicy-compatible objects.

    Legacy policies serialize ``equity_allocation``; explicit multi-asset
    policies serialize their ``allocations`` mapping (asset-class id → weight
    string) so the complete allocation round-trips losslessly.
    """

    policy_type: str = "AllocationPolicy"
    policy_kind: PolicyKind = PolicyKind.ALLOCATION

    def dump(self, policy: Any) -> Mapping[str, JSONValue]:
        allocations = getattr(policy, "allocations", None)
        if allocations:
            return {
                "allocations": {
                    str(asset_id): str(weight) for asset_id, weight in allocations
                }
            }
        equity = str(getattr(policy, "equity_allocation", "1.0"))
        return {"equity_allocation": equity}

    def load(self, parameters: Mapping[str, JSONValue]) -> Any:
        return allocation_policy_from_parameters(parameters)


class WithdrawalPolicyCodec:
    """Codec for WithdrawalPolicy-compatible objects.

    Serializes withdrawal_rate and loads a data-only
    ``PersistedWithdrawalPolicy``; execution of the loaded policy is rejected.
    """

    policy_type: str = "WithdrawalPolicy"
    policy_kind: PolicyKind = PolicyKind.WITHDRAWAL

    def dump(self, policy: Any) -> Mapping[str, JSONScalar]:
        rate = str(getattr(policy, "withdrawal_rate", "0.04"))
        return {"withdrawal_rate": rate}

    def load(self, parameters: Mapping[str, JSONValue]) -> Any:
        return withdrawal_policy_from_parameters(parameters)


class SimulationResultCodec:
    """Codec for SimulationResult objects.

    Provides lossless serialization of SimulationResult:
    - All Decimal precision preserved as strings
    - Date values preserved as ISO strings
    - Booleans, integers, floats preserved exactly
    - Monthly payload order preserved
    - WithdrawalDecision fields preserved as structured values
    """

    def dump(self, result: SimulationResult) -> SerializedSimulationResult:
        serialized = self._serialize(result)
        return SerializedSimulationResult(
            statistics_payload_json=serialized.statistics_payload_json,
            monthly_payloads_json=serialized.monthly_payloads_json,
        )

    def load(
        self,
        statistics_payload_json: str,
        monthly_payloads_json: Sequence[str],
    ) -> SimulationResult:
        from fbf.core.domain.model.money import Currency, Money
        from fbf.core.execution.pipeline.simulation import (
            SimulationResult,
            SimulationStatistics,
            SimulationTimeline,
        )

        stats_data = json.loads(statistics_payload_json)
        asset_classes = self._deserialize_asset_classes(stats_data)
        statistics = SimulationStatistics(
            final_wealth=Money(
                amount=Decimal(stats_data["final_wealth_amount"]),
                currency=Currency(stats_data["final_wealth_currency"]),
            ),
            max_drawdown=stats_data["max_drawdown"],
            success=stats_data["success"],
            failure_month=stats_data.get("failure_month"),
            failure_state=stats_data.get("failure_state"),
            months_simulated=stats_data["months_simulated"],
            execution_time_seconds=stats_data["execution_time_seconds"],
        )

        monthly_list: list[MonthlyResult] = []
        for p in monthly_payloads_json:
            data = json.loads(p)
            # Skip dummy markers inserted by SQLiteRepository._save_simulation_result
            # for empty timelines ({"dummy": True}). This couples the codec to the
            # repository's internal convention.
            if not data.get("date"):
                continue
            monthly_list.append(self._deserialize_monthly(data, asset_classes))
        monthly_results = tuple(monthly_list)

        timeline = SimulationTimeline(monthly_results=monthly_results)
        return SimulationResult(timeline=timeline, statistics=statistics)

    def _serialize(
        self, result: SimulationResult
    ) -> SerializedSimulationResult:
        stats = result.statistics
        asset_classes = self._collect_asset_classes(result.timeline.monthly_results)
        stats_payload = {
            "final_wealth_amount": str(stats.final_wealth.amount),
            "final_wealth_currency": stats.final_wealth.currency.value,
            "max_drawdown": stats.max_drawdown,
            "success": stats.success,
            "failure_month": stats.failure_month,
            "failure_state": stats.failure_state,
            "months_simulated": stats.months_simulated,
            "execution_time_seconds": stats.execution_time_seconds,
            "asset_classes": {
                asset_id: {
                    "name": asset.name,
                    "description": asset.description,
                }
                for asset_id, asset in sorted(asset_classes.items())
            },
        }

        monthly = tuple(
            to_canonical_json(self._serialize_monthly(mr))
            for mr in result.timeline.monthly_results
        )

        return SerializedSimulationResult(
            statistics_payload_json=to_canonical_json(stats_payload),
            monthly_payloads_json=monthly,
        )

    @staticmethod
    def _collect_asset_classes(
        monthly_results: Sequence[MonthlyResult],
    ) -> dict[str, AssetClass]:
        assets: dict[str, AssetClass] = {}

        def _add(asset: AssetClass) -> None:
            existing = assets.get(asset.id)
            if existing is not None and existing != asset:
                raise UnsupportedSerializationError(
                    "Conflicting AssetClass metadata for id "
                    f"{asset.id!r}: {existing!r} != {asset!r}"
                )
            assets[asset.id] = asset

        for monthly in monthly_results:
            for asset in monthly.market_snapshot.index_levels:
                _add(asset)
            for holding in monthly.portfolio.holdings:
                _add(holding.asset_class)
            if monthly.allocation is not None:
                for asset in monthly.allocation.weights:
                    _add(asset)
            if monthly.allocation_target is not None:
                for asset in monthly.allocation_target.weights:
                    _add(asset)
        return assets

    @staticmethod
    def _deserialize_asset_classes(
        stats_data: Mapping[str, Any],
    ) -> dict[str, AssetClass]:
        from fbf.core.domain.model.asset import AssetClass

        raw_assets = stats_data.get("asset_classes")
        if raw_assets is None:
            return {}
        if not isinstance(raw_assets, Mapping):
            raise UnsupportedSerializationError(
                "asset_classes payload must be a mapping"
            )
        assets: dict[str, AssetClass] = {}
        for asset_id, metadata in raw_assets.items():
            if not isinstance(metadata, Mapping):
                raise UnsupportedSerializationError(
                    f"AssetClass metadata for {asset_id!r} must be a mapping"
                )
            assets[str(asset_id)] = AssetClass(
                id=str(asset_id),
                name=str(metadata["name"]),
                description=str(metadata["description"]),
            )
        return assets

    @staticmethod
    def _serialize_withdrawal_decision(
        decision: WithdrawalDecision,
    ) -> dict[str, Any]:
        return {
            "reason": decision.reason,
            "nominal_amount": {
                "amount": str(decision.nominal_amount.amount),
                "currency": decision.nominal_amount.currency.value,
            },
            "real_amount": {
                "amount": str(decision.real_amount.amount),
                "currency": decision.real_amount.currency.value,
            },
            "loan_draw_amount": str(decision.loan_draw_amount),
            "is_repayment": decision.is_repayment,
            "spending_budget": str(decision.spending_budget),
        }

    @staticmethod
    def _deserialize_withdrawal_decision(
        data: Mapping[str, Any],
    ) -> WithdrawalDecision:
        from fbf.core.domain.model.money import Currency, Money
        from fbf.core.domain.policies.decisions import WithdrawalDecision

        if not isinstance(data, Mapping):
            raise ValueError("withdrawal_decision payload must be a mapping")
        nominal = data["nominal_amount"]
        real = data["real_amount"]
        if not isinstance(nominal, Mapping) or not isinstance(real, Mapping):
            raise ValueError("withdrawal_decision amounts must be mappings")
        return WithdrawalDecision(
            reason=str(data["reason"]),
            nominal_amount=Money(
                amount=Decimal(str(nominal["amount"])),
                currency=Currency(nominal["currency"]),
            ),
            real_amount=Money(
                amount=Decimal(str(real["amount"])),
                currency=Currency(real["currency"]),
            ),
            loan_draw_amount=Decimal(str(data["loan_draw_amount"])),
            is_repayment=bool(data["is_repayment"]),
            spending_budget=Decimal(str(data["spending_budget"])),
        )

    def _serialize_monthly(self, mr: MonthlyResult) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "date": mr.date.isoformat(),
            "period_index": mr.period_index,
            "drawdown": mr.drawdown,
            "cumulative_return": mr.cumulative_return,
            "cumulative_inflation": mr.cumulative_inflation,
        }

        market_snapshot = {
            "date": mr.market_snapshot.date.isoformat(),
            "index_levels": {
                aid: str(level)
                for aid, level in (
                    (k.id, v) for k, v in mr.market_snapshot.index_levels.items()
                )
            },
            "inflation": str(mr.market_snapshot.inflation),
            "inflation_cumulative": str(mr.market_snapshot.inflation_cumulative),
            "is_ath": mr.market_snapshot.is_ath,
            "is_underwater": mr.market_snapshot.is_underwater,
            "running_ath": str(mr.market_snapshot.running_ath),
            "cape": str(mr.market_snapshot.cape) if mr.market_snapshot.cape is not None else None,
        }
        payload["market_snapshot"] = market_snapshot

        holdings = []
        for h in mr.portfolio.holdings:
            holdings.append(
                {
                    "asset_class_id": h.asset_class.id,
                    "units": str(h.units),
                }
            )
        payload["portfolio_holdings"] = holdings

        if mr.allocation is not None:
            payload["allocation"] = {
                aid: str(w)
                for aid, w in (
                    (k.id, v) for k, v in mr.allocation.weights.items()
                )
            }
        if mr.allocation_target is not None:
            payload["allocation_target"] = {
                aid: str(w)
                for aid, w in (
                    (k.id, v) for k, v in mr.allocation_target.weights.items()
                )
            }

        if mr.allocation_drift is not None:
            payload["allocation_drift"] = str(mr.allocation_drift)
        if mr.withdrawal_decision is not None:
            payload["withdrawal_decision"] = (
                self._serialize_withdrawal_decision(mr.withdrawal_decision)
            )
        if mr.rebalance_result is not None:
            payload["rebalance_result"] = str(mr.rebalance_result)

        payload["events"] = [str(e) for e in mr.events]

        payload["is_repayment"] = mr.is_repayment
        if mr.net_cash_flow is not None:
            payload["net_cash_flow"] = {
                "amount": str(mr.net_cash_flow.amount),
                "currency": mr.net_cash_flow.currency.value,
            }
        if mr.debt_snapshot is not None:
            payload["debt_snapshot"] = {
                "loan_balance": str(mr.debt_snapshot.loan_balance),
                "cash_balance": str(mr.debt_snapshot.cash_balance),
                "ltv": str(mr.debt_snapshot.ltv),
                "net_worth": str(mr.debt_snapshot.net_worth),
                "ltv_enforcement": mr.debt_snapshot.ltv_enforcement,
                "is_repayment": mr.debt_snapshot.is_repayment,
            }

        return payload

    def _deserialize_monthly(
        self,
        data: dict[str, Any],
        asset_classes: Mapping[str, AssetClass],
    ) -> MonthlyResult:
        from fbf.core.domain.model.allocation import Allocation, AllocationTarget
        from fbf.core.domain.model.market_snapshot import MarketSnapshot
        from fbf.core.domain.model.portfolio import AssetHolding, Portfolio
        from fbf.core.execution.pipeline.simulation import DebtSnapshot, MonthlyResult

        ms_data = data.get("market_snapshot", {})

        def _get_asset(aid: str) -> AssetClass:
            asset = asset_classes.get(aid)
            if asset is None:
                raise UnsupportedSerializationError(
                    f"Missing AssetClass metadata for id {aid!r}"
                )
            return asset

        index_levels = {}
        for aid, level_str in ms_data.get("index_levels", {}).items():
            index_levels[_get_asset(aid)] = Decimal(level_str)

        market_snapshot = MarketSnapshot(
            date=date.fromisoformat(ms_data.get("date", data["date"])),
            index_levels=index_levels,
            inflation=Decimal(ms_data.get("inflation", "0")),
            inflation_cumulative=Decimal(
                ms_data.get("inflation_cumulative", "0")
            ),
            is_ath=ms_data.get("is_ath", False),
            is_underwater=ms_data.get("is_underwater", False),
            running_ath=Decimal(ms_data.get("running_ath", "0")),
            cape=Decimal(ms_data.get("cape", "0")) if ms_data.get("cape") is not None else None,
        )

        holdings = []
        for h_data in data.get("portfolio_holdings", []):
            holdings.append(
                AssetHolding(
                    asset_class=_get_asset(h_data["asset_class_id"]),
                    units=Decimal(h_data["units"]),
                )
            )
        portfolio = Portfolio(holdings=tuple(holdings))

        allocation = None
        if "allocation" in data:
            alloc_weights = {
                _get_asset(aid): Decimal(w)
                for aid, w in data["allocation"].items()
            }
            if alloc_weights:
                allocation = Allocation(weights=alloc_weights)

        allocation_target = None
        if "allocation_target" in data:
            target_weights = {
                _get_asset(aid): Decimal(w)
                for aid, w in data["allocation_target"].items()
            }
            if target_weights:
                allocation_target = AllocationTarget(
                    weights=target_weights
                )

        net_cash_flow = None
        if "net_cash_flow" in data:
            from fbf.core.domain.model.money import Currency, Money

            ncf = data["net_cash_flow"]
            net_cash_flow = Money(
                amount=Decimal(ncf["amount"]),
                currency=Currency(ncf["currency"]),
            )

        debt_snapshot = None
        if "debt_snapshot" in data:
            ds = data["debt_snapshot"]
            debt_snapshot = DebtSnapshot(
                loan_balance=Decimal(ds["loan_balance"]),
                cash_balance=Decimal(ds["cash_balance"]),
                ltv=Decimal(ds["ltv"]),
                net_worth=Decimal(ds["net_worth"]),
                ltv_enforcement=ds.get("ltv_enforcement", True),
                is_repayment=ds.get("is_repayment", False),
            )

        withdrawal_decision = None
        if "withdrawal_decision" in data:
            withdrawal_decision = self._deserialize_withdrawal_decision(
                data["withdrawal_decision"]
            )

        return MonthlyResult(
            date=date.fromisoformat(data["date"]),
            period_index=data["period_index"],
            market_snapshot=market_snapshot,
            portfolio=portfolio,
            allocation=allocation,
            allocation_target=allocation_target,
            allocation_drift=data.get("allocation_drift"),
            withdrawal_decision=withdrawal_decision,
            rebalance_result=data.get("rebalance_result"),
            drawdown=data["drawdown"],
            cumulative_return=data["cumulative_return"],
            cumulative_inflation=data["cumulative_inflation"],
            events=data.get("events", []),
            debt_snapshot=debt_snapshot,
            is_repayment=data.get("is_repayment", False),
            net_cash_flow=net_cash_flow,
        )
