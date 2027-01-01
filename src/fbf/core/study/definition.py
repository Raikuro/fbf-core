"""Portable, versioned study definitions and their content identity."""

from __future__ import annotations

import hashlib
import json
import math
import types
from collections.abc import Mapping
from dataclasses import dataclass, fields, is_dataclass
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from enum import Enum
from typing import (
    Any,
    Literal,
    Union,
    get_args,
    get_origin,
    get_type_hints,
)

from fbf.core.domain.model.money import Money
from fbf.core.study.builder import BuiltStudy, build_study_plan
from fbf.core.study.configuration import StudyConfiguration

_FORMAT_VERSION = 4
# Encoded defaults of the settings that version 1 does not have, and of those of a loan that
# version 2 does not have.  A study without them is still written in the older version, so its
# hash does not change.
_NOT_IN_VERSION_1: dict[str, Any] = {"loans": [], "debt_ltv_is_failure": True}
_LOAN_NOT_IN_VERSION_2: dict[str, Any] = {"variable_rate": None, "review_months": None}

# Decimals are written without an exponent, so a short text such as ``1E+999999999``
# would expand to gigabytes. No study value comes near this magnitude.
_MAX_DECIMAL_EXPONENT = 100


def _decimal_text(value: Decimal, path: str) -> str:
    if not value.is_finite():
        raise ValueError(f"{path}: Decimal must be finite")
    sign, digits, exponent = value.as_tuple()
    if not any(digits):
        return "0"
    assert isinstance(exponent, int)
    if abs(exponent) > _MAX_DECIMAL_EXPONENT:
        raise ValueError(f"{path}: Decimal exponent is out of range")
    significant = list(digits)
    while len(significant) > 1 and significant[-1] == 0:
        significant.pop()
        exponent += 1
    coefficient = "".join(str(digit) for digit in significant)
    if exponent >= 0:
        result = coefficient + ("0" * exponent)
    else:
        point = len(coefficient) + exponent
        if point > 0:
            result = coefficient[:point] + "." + coefficient[point:]
        else:
            result = "0." + ("0" * -point) + coefficient
    return ("-" if sign else "") + result


def _encode(value: Any, declared_type: Any, path: str) -> Any:
    if declared_type is Any:
        if isinstance(value, Decimal):
            if not value.is_finite():
                raise ValueError(f"{path}: explicit Decimal must be finite")
            try:
                converted = float(value)
            except OverflowError as exc:
                raise ValueError(
                    f"{path}: Decimal cannot be represented exactly as a float"
                ) from exc
            if not math.isfinite(converted) or Decimal(str(converted)) != value:
                raise ValueError(
                    f"{path}: Decimal cannot be represented exactly as a float"
                )
            return converted
        if isinstance(value, (str, bool, int)):
            return value
        if isinstance(value, float):
            if not math.isfinite(value):
                raise ValueError(f"{path}: float must be finite")
            return value
        raise ValueError(
            f"{path}: unsupported explicit configuration value "
            f"{type(value).__name__}"
        )

    if declared_type is Decimal:
        if not isinstance(value, Decimal):
            raise ValueError(f"{path}: expected Decimal")
        return _decimal_text(value, path)
    if declared_type is date:
        if isinstance(value, datetime) or not isinstance(value, date):
            raise ValueError(f"{path}: expected date (datetime is not supported)")
        return value.isoformat()
    if isinstance(declared_type, type) and issubclass(declared_type, Enum):
        if not isinstance(value, declared_type):
            raise ValueError(f"{path}: expected {declared_type.__name__}")
        return value.value
    if is_dataclass(declared_type) and isinstance(declared_type, type):
        if not isinstance(value, declared_type):
            raise ValueError(f"{path}: expected {declared_type.__name__}")
        hints = get_type_hints(declared_type)
        return {
            field.name: _encode(
                getattr(value, field.name),
                hints[field.name],
                f"{path}.{field.name}",
            )
            for field in fields(declared_type)
        }

    origin = get_origin(declared_type)
    args = get_args(declared_type)
    if origin in (Union, types.UnionType):
        if value is None and type(None) in args:
            return None
        errors: list[str] = []
        for option in args:
            if option is type(None):
                continue
            try:
                return _encode(value, option, path)
            except ValueError as exc:
                errors.append(str(exc))
        details = "; ".join(errors)
        raise ValueError(
            f"{path}: value does not match {declared_type}: {details}"
        )
    if origin is Literal:
        if not any(type(value) is type(item) and value == item for item in args):
            raise ValueError(f"{path}: expected one of {args!r}")
        return value
    if origin is tuple:
        if not isinstance(value, tuple):
            raise ValueError(f"{path}: expected tuple")
        if len(args) == 2 and args[1] is Ellipsis:
            return [
                _encode(item, args[0], f"{path}[{index}]")
                for index, item in enumerate(value)
            ]
        if len(value) != len(args):
            raise ValueError(f"{path}: expected tuple of length {len(args)}")
        return [
            _encode(item, item_type, f"{path}[{index}]")
            for index, (item, item_type) in enumerate(zip(value, args, strict=True))
        ]
    if origin is dict:
        key_type, value_type = args
        if not isinstance(value, dict):
            raise ValueError(f"{path}: expected dict")
        encoded: dict[str, Any] = {}
        for key, item in value.items():
            encoded_key = _encode(key, key_type, f"{path}.<key>")
            if not isinstance(encoded_key, str):
                raise ValueError(f"{path}: dictionary keys must be strings")
            encoded[encoded_key] = _encode(item, value_type, f"{path}.{encoded_key}")
        return encoded

    if declared_type is str:
        if not isinstance(value, str):
            raise ValueError(f"{path}: expected string")
        return value
    if declared_type is bool:
        if not isinstance(value, bool):
            raise ValueError(f"{path}: expected bool")
        return value
    if declared_type is int:
        if isinstance(value, bool) or not isinstance(value, int):
            raise ValueError(f"{path}: expected int")
        return value
    if declared_type is float:
        if isinstance(value, bool) or not isinstance(value, float):
            raise ValueError(f"{path}: expected float")
        if not math.isfinite(value):
            raise ValueError(f"{path}: float must be finite")
        return value
    raise ValueError(f"{path}: unsupported declared type {declared_type!r}")


def _decode(value: Any, declared_type: Any, path: str) -> Any:
    if declared_type is Any:
        if value is None or isinstance(value, (str, bool, int, float)):
            if isinstance(value, float) and not math.isfinite(value):
                raise ValueError(f"{path}: float must be finite")
            return value
        raise ValueError(f"{path}: expected a JSON scalar")
    if declared_type is Decimal:
        if not isinstance(value, str):
            raise ValueError(f"{path}: expected Decimal encoded as a JSON string")
        try:
            result = Decimal(value)
        except InvalidOperation as exc:
            raise ValueError(f"{path}: invalid Decimal {value!r}") from exc
        if not result.is_finite():
            raise ValueError(f"{path}: Decimal must be finite")
        return result
    if declared_type is date:
        if not isinstance(value, str):
            raise ValueError(f"{path}: expected ISO date string")
        try:
            day = date.fromisoformat(value)
        except ValueError as exc:
            raise ValueError(f"{path}: invalid ISO date {value!r}") from exc
        if day.isoformat() != value:
            raise ValueError(f"{path}: expected canonical ISO date")
        return day
    if isinstance(declared_type, type) and issubclass(declared_type, Enum):
        try:
            return declared_type(value)
        except (TypeError, ValueError) as exc:
            raise ValueError(
                f"{path}: unknown {declared_type.__name__} value {value!r}"
            ) from exc
    if is_dataclass(declared_type) and isinstance(declared_type, type):
        if not isinstance(value, dict):
            raise ValueError(f"{path}: expected object")
        declared_fields = fields(declared_type)
        expected = {field.name for field in declared_fields}
        actual = set(value)
        unknown = actual - expected
        if unknown:
            key = min(unknown)
            raise ValueError(f"{path}.{key}: unknown key")
        missing = expected - actual
        if missing:
            key = min(missing)
            raise ValueError(f"{path}.{key}: missing key")
        hints = get_type_hints(declared_type)
        decoded = {
            field.name: _decode(
                value[field.name],
                hints[field.name],
                f"{path}.{field.name}",
            )
            for field in declared_fields
        }
        try:
            return declared_type(**decoded)
        except (TypeError, ValueError) as exc:
            raise ValueError(
                f"{path}: invalid {declared_type.__name__}: {exc}"
            ) from exc

    origin = get_origin(declared_type)
    args = get_args(declared_type)
    if origin in (Union, types.UnionType):
        if value is None and type(None) in args:
            return None
        errors: list[str] = []
        for option in args:
            if option is type(None):
                continue
            try:
                return _decode(value, option, path)
            except ValueError as exc:
                errors.append(str(exc))
        details = "; ".join(errors)
        raise ValueError(
            f"{path}: value does not match {declared_type}: {details}"
        )
    if origin is Literal:
        if not any(type(value) is type(item) and value == item for item in args):
            raise ValueError(f"{path}: expected one of {args!r}")
        return value
    if origin is tuple:
        if not isinstance(value, list):
            raise ValueError(f"{path}: expected array")
        if len(args) == 2 and args[1] is Ellipsis:
            return tuple(
                _decode(item, args[0], f"{path}[{index}]")
                for index, item in enumerate(value)
            )
        if len(value) != len(args):
            raise ValueError(f"{path}: expected array of length {len(args)}")
        return tuple(
            _decode(item, item_type, f"{path}[{index}]")
            for index, (item, item_type) in enumerate(zip(value, args, strict=True))
        )
    if origin is dict:
        key_type, value_type = args
        if not isinstance(value, dict):
            raise ValueError(f"{path}: expected object")
        return {
            _decode(key, key_type, f"{path}.<key>"): _decode(
                item, value_type, f"{path}.{key}"
            )
            for key, item in value.items()
        }

    if declared_type is str:
        if not isinstance(value, str):
            raise ValueError(f"{path}: expected string")
        return value
    if declared_type is bool:
        if not isinstance(value, bool):
            raise ValueError(f"{path}: expected bool")
        return value
    if declared_type is int:
        if isinstance(value, bool) or not isinstance(value, int):
            raise ValueError(f"{path}: expected int")
        return value
    if declared_type is float:
        if isinstance(value, bool) or not isinstance(value, float):
            raise ValueError(f"{path}: expected float")
        if not math.isfinite(value):
            raise ValueError(f"{path}: float must be finite")
        return value
    raise ValueError(f"{path}: unsupported declared type {declared_type!r}")


@dataclass(frozen=True)
class StudyDefinition:
    """A complete, immutable, repeatable description of a study build."""

    config: StudyConfiguration
    initial_wealth: Money

    def __post_init__(self) -> None:
        if not isinstance(self.config, StudyConfiguration):
            raise ValueError("config: expected StudyConfiguration")
        if not isinstance(self.initial_wealth, Money):
            raise ValueError("initial_wealth: expected Money")
        if self.initial_wealth.amount <= 0:
            raise ValueError("initial_wealth: must be above 0")
        self.to_text()

    def to_text(self) -> str:
        """Return canonical versioned JSON containing every declared field."""
        hints = get_type_hints(type(self))
        payload: dict[str, Any] = {
            field.name: _encode(
                getattr(self, field.name),
                hints[field.name],
                f"$.{field.name}",
            )
            for field in fields(self)
        }
        payload["format_version"] = _FORMAT_VERSION
        config = payload["config"]
        if config["data_files"] is None:
            del config["data_files"]
            payload["format_version"] = 3
            if all(loan["variable_rate"] is None for loan in config["loans"]):
                payload["format_version"] = 2
                for loan in config["loans"]:
                    for name in _LOAN_NOT_IN_VERSION_2:
                        del loan[name]
            if all(
                config[name] == default
                for name, default in _NOT_IN_VERSION_1.items()
            ):
                payload["format_version"] = 1
                for name in _NOT_IN_VERSION_1:
                    del config[name]
        return json.dumps(
            payload,
            sort_keys=True,
            indent=2,
            allow_nan=False,
        )

    @classmethod
    def from_text(cls, text: str) -> StudyDefinition:
        """Decode canonical versioned JSON, reporting invalid values by path."""
        try:
            payload = json.loads(
                text,
                parse_constant=lambda token: (_ for _ in ()).throw(
                    ValueError(f"non-finite JSON number {token}")
                ),
            )
        except (json.JSONDecodeError, ValueError) as exc:
            raise ValueError(f"$: invalid JSON: {exc}") from exc
        if not isinstance(payload, dict):
            raise ValueError("$: expected object")
        definition_fields = fields(cls)
        field_names = {field.name for field in definition_fields}
        allowed = {"format_version"} | field_names
        unknown = set(payload) - allowed
        if unknown:
            raise ValueError(f"$.{min(unknown)}: unknown key")
        missing = allowed - set(payload)
        if missing:
            raise ValueError(f"$.{min(missing)}: missing key")
        version = payload["format_version"]
        if isinstance(version, bool) or not isinstance(version, int):
            raise ValueError("$.format_version: expected int")
        if version not in (1, 2, 3, _FORMAT_VERSION):
            raise ValueError(f"$.format_version: unsupported format version {version}")
        hints = get_type_hints(cls)
        config = payload["config"]
        if version in (1, 2, 3) and isinstance(config, dict):
            if "data_files" in config:
                raise ValueError("$.config.data_files: unknown key")
            if version == 1:
                for name in _NOT_IN_VERSION_1:
                    if name in config:
                        raise ValueError(f"$.config.{name}: unknown key")
                payload["config"] = config | _NOT_IN_VERSION_1
            elif version == 2:
                loans = config.get("loans")
                for index, loan in enumerate(loans if isinstance(loans, list) else ()):
                    if isinstance(loan, dict):
                        for name in _LOAN_NOT_IN_VERSION_2:
                            if name in loan:
                                raise ValueError(
                                    f"$.config.loans[{index}].{name}: unknown key"
                                )
                        loan.update(_LOAN_NOT_IN_VERSION_2)
            payload["config"] = payload["config"] | {"data_files": None}
        elif (
            version == _FORMAT_VERSION
            and isinstance(config, dict)
            and config.get("data_files") is None
        ):
            raise ValueError(
                "$.config.data_files: must be an object in format version 4"
            )
        decoded = {
            field.name: _decode(
                payload[field.name],
                hints[field.name],
                f"$.{field.name}",
            )
            for field in definition_fields
        }
        try:
            return cls(**decoded)
        except (TypeError, ValueError) as exc:
            raise ValueError(f"$: invalid StudyDefinition: {exc}") from exc

    @property
    def definition_hash(self) -> str:
        """SHA-256 hex digest of this definition's canonical UTF-8 JSON."""
        return hashlib.sha256(self.to_text().encode("utf-8")).hexdigest()

    def build(
        self,
        data_dir: str,
        *,
        files: Mapping[str, bytes] | None = None,
    ) -> BuiltStudy:
        """Build this definition against the supplied data directory."""
        return build_study_plan(
            self.config,
            data_dir,
            self.initial_wealth,
            files=files,
        )


@dataclass(frozen=True)
class StudyProvenance:
    """Identity of a study definition, source dataset, and Core version."""

    definition_hash: str
    data_hash: str
    core_version: str
