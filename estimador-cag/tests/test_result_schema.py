import copy

import pytest
from pydantic import ValidationError

from app.schemas.estimation import OUT_OF_SCOPE_PREFIX, EstimationResult, Phase
from tests.helpers import DESCRIPTION, VALID_RESULT


def test_coherent_result_is_accepted() -> None:
    result = EstimationResult.model_validate(VALID_RESULT)

    assert result.total_duration_weeks == 10
    assert [phase.name for phase in result.phases] == ["Design", "Build"]


@pytest.mark.parametrize(
    "path, value",
    [
        (("phases", 0, "duration_weeks"), 0),
        (("phases", 0, "duration_weeks"), 53),
        (("phases", 0, "cost_eur"), -1),
        (("phases", 0, "confidence_pct"), 101),
        (("confidence_pct",), -1),
        (("total_duration_weeks",), 0),
        (("total_cost_eur",), -5),
    ],
)
def test_out_of_range_values_are_rejected(path, value) -> None:
    payload = copy.deepcopy(VALID_RESULT)
    target = payload
    for key in path[:-1]:
        target = target[key]
    target[path[-1]] = value

    with pytest.raises(ValidationError):
        EstimationResult.model_validate(payload)


def test_inconsistent_totals_are_rejected() -> None:
    payload = copy.deepcopy(VALID_RESULT)
    payload["total_duration_weeks"] = 20

    with pytest.raises(
        ValidationError, match="total_duration_weeks does not match the sum of the phases"
    ):
        EstimationResult.model_validate(payload)


def test_inconsistent_cost_is_rejected() -> None:
    payload = copy.deepcopy(VALID_RESULT)
    payload["total_cost_eur"] = 20000

    with pytest.raises(
        ValidationError, match="total_cost_eur does not match the sum of the phases"
    ):
        EstimationResult.model_validate(payload)


def test_zero_total_with_costly_phases_is_rejected_without_dividing_by_zero() -> None:
    payload = copy.deepcopy(VALID_RESULT)
    payload["total_cost_eur"] = 0

    with pytest.raises(
        ValidationError, match="total_cost_eur is zero but phases have costs"
    ):
        EstimationResult.model_validate(payload)


def test_out_of_scope_result_is_accepted() -> None:
    payload = {
        "summary": f"{OUT_OF_SCOPE_PREFIX} Proyecto no relacionado con software",
        "total_duration_weeks": 0,
        "total_cost_eur": 0,
        "confidence_pct": 0,
        "phases": [],
    }

    result = EstimationResult.model_validate(payload)

    assert result.phases == []
    assert result.total_duration_weeks == 0


@pytest.mark.parametrize(
    "path, value",
    [
        (("summary",), "Estimación normal sin marcador"),
        (("confidence_pct",), 10),
        (("phases",), VALID_RESULT["phases"]),
        (("total_duration_weeks",), 2),
        (("total_cost_eur",), 1000),
    ],
)
def test_partial_out_of_scope_marker_is_rejected(path, value) -> None:
    payload = {
        "summary": f"{OUT_OF_SCOPE_PREFIX} Proyecto no relacionado con software",
        "total_duration_weeks": 0,
        "total_cost_eur": 0,
        "confidence_pct": 0,
        "phases": [],
    }
    target = payload
    for key in path[:-1]:
        target = target[key]
    target[path[-1]] = value

    with pytest.raises(ValidationError):
        EstimationResult.model_validate(payload)


def test_coherence_errors_have_distinct_messages() -> None:
    def message(**changes):
        payload = copy.deepcopy(VALID_RESULT)
        payload.update(changes)
        with pytest.raises(ValidationError) as excinfo:
            EstimationResult.model_validate(payload)
        return excinfo.value.errors()[0]["msg"]

    weeks = message(total_duration_weeks=20)
    cost = message(total_cost_eur=20000)
    zero = message(total_cost_eur=0)
    incomplete = message(confidence_pct=0)

    assert len({weeks, cost, zero, incomplete}) == 4


def test_coherence_error_carries_numeric_diagnostics() -> None:
    payload = copy.deepcopy(VALID_RESULT)
    payload["total_duration_weeks"] = 20

    with pytest.raises(ValidationError) as excinfo:
        EstimationResult.model_validate(payload)

    error = excinfo.value.errors()[0]
    cause = error["ctx"]["error"]
    assert cause.cause == "weeks_sum"
    assert cause.weeks_sum == 10
    assert cause.total_weeks == 20
    assert cause.phases_count == 2
    assert cause.confidence_pct == 80
    assert cause.marked is False
    assert DESCRIPTION not in str(error)


def test_extra_fields_are_rejected() -> None:
    payload = copy.deepcopy(VALID_RESULT)
    payload["surprise"] = "extra"

    with pytest.raises(ValidationError):
        EstimationResult.model_validate(payload)

    with pytest.raises(ValidationError):
        Phase.model_validate({**VALID_RESULT["phases"][0], "extra": 1})


def test_wire_schema_has_no_unsupported_constraints() -> None:
    raw = EstimationResult.model_json_schema()
    dumped = str(raw)

    for forbidden in ("minimum", "maximum", "multipleOf", "minLength", "maxLength"):
        assert forbidden not in dumped
    assert raw["additionalProperties"] is False
    definitions = raw.get("$defs", {})
    assert definitions["Phase"]["additionalProperties"] is False
