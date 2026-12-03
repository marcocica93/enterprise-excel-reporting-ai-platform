from dataclasses import FrozenInstanceError, replace
from pathlib import Path

import pandas as pd
import pytest

from src.excel_reporting.kpi_engine import (
    PRIORITY_KPI_COLUMNS,
    TEAM_KPI_COLUMNS,
    ExecutiveCounts,
    ExecutiveSummary,
    KPIInputError,
    KPIReconciliationError,
    calculate_executive_counts,
    calculate_executive_summary,
    calculate_kpi_by_priority,
    calculate_kpi_by_team,
    validate_executive_reconciliations,
    validate_kpi_inputs,
    validate_priority_reconciliations,
    validate_team_reconciliations,
)
from src.excel_reporting.excel_loader import load_excel_tickets
from src.excel_reporting.ticket_business_rules import (
    calculate_ticket_elapsed_hours,
    classify_ticket_lifecycle,
    classify_ticket_sla,
)
from src.excel_reporting.ticket_cleaner import clean_tickets
from src.excel_reporting.ticket_validator import validate_tickets


def _valid_records() -> pd.DataFrame:
    return pd.DataFrame({
        "ticket_id": ["TCK-001", "TCK-002"],
        "priority": ["P1", "P2"],
        "assigned_team": ["Service Desk", "Infrastructure"],
        "lifecycle_status": ["BACKLOG", "COMPLETED"],
        "elapsed_hours": [12.0, 20.5],
        "sla_status": ["MET", "BREACHED"],
    })


def _rejected_records() -> pd.DataFrame:
    return pd.DataFrame({
        "validation_errors": [
            ["VAL-001"],
            ["VAL-003", "VAL-005"],
        ]
    })


def _mixed_valid_records() -> pd.DataFrame:
    return pd.DataFrame({
        "ticket_id": ["TCK-001", "TCK-002", "TCK-003", "TCK-004"],
        "priority": ["P1", "P2", "P3", "P4"],
        "assigned_team": [
            "Service Desk",
            "Infrastructure",
            "Applications",
            "Security",
        ],
        "lifecycle_status": [
            "BACKLOG",
            "BACKLOG",
            "COMPLETED",
            "COMPLETED",
        ],
        "elapsed_hours": [12.0, 30.0, 18.0, 42.0],
        "sla_status": ["MET", "BREACHED", "MET", "BREACHED"],
    })


def _team_valid_records() -> pd.DataFrame:
    return pd.DataFrame({
        "ticket_id": [
            "TCK-001",
            "TCK-002",
            "TCK-003",
            "TCK-004",
            "TCK-005",
            "TCK-006",
        ],
        "priority": ["P1", "P2", "P3", "P4", "P2", "P3"],
        "assigned_team": [
            "Service Desk",
            "Applications",
            "Infrastructure",
            "Service Desk",
            "Applications",
            "Service Desk",
        ],
        "lifecycle_status": [
            "BACKLOG",
            "COMPLETED",
            "BACKLOG",
            "COMPLETED",
            "COMPLETED",
            "COMPLETED",
        ],
        "elapsed_hours": [25.0, 10.0, 50.0, 8.0, 30.0, 12.0],
        "sla_status": [
            "MET",
            "MET",
            "BREACHED",
            "MET",
            "BREACHED",
            "MET",
        ],
    })


def _priority_valid_records() -> pd.DataFrame:
    return pd.DataFrame({
        "ticket_id": [
            "TCK-001",
            "TCK-002",
            "TCK-003",
            "TCK-004",
            "TCK-005",
        ],
        "priority": ["P3", "P1", "P2", "P3", "P1"],
        "assigned_team": [
            "Applications",
            "Service Desk",
            "Infrastructure",
            "Security",
            "Service Desk",
        ],
        "lifecycle_status": [
            "COMPLETED",
            "BACKLOG",
            "BACKLOG",
            "COMPLETED",
            "COMPLETED",
        ],
        "elapsed_hours": [12.0, 30.0, 18.0, 30.0, 8.0],
        "sla_status": ["MET", "BREACHED", "MET", "BREACHED", "MET"],
    })


def test_validate_kpi_inputs_accepts_contract_and_preserves_sources() -> None:
    valid_records = _valid_records()
    rejected_records = _rejected_records()
    original_valid = valid_records.copy(deep=True)
    original_rejected = rejected_records.copy(deep=True)

    result = validate_kpi_inputs(valid_records, rejected_records)

    assert result is None
    pd.testing.assert_frame_equal(valid_records, original_valid)
    pd.testing.assert_frame_equal(rejected_records, original_rejected)


def test_validate_kpi_inputs_accepts_empty_frames_with_complete_schema() -> None:
    valid_records = _valid_records().iloc[:0]
    rejected_records = _rejected_records().iloc[:0]

    validate_kpi_inputs(valid_records, rejected_records)


@pytest.mark.parametrize(
    ("target", "missing_column", "expected_message"),
    [
        (
            "valid",
            "elapsed_hours",
            "valid_records missing required columns: elapsed_hours",
        ),
        (
            "rejected",
            "validation_errors",
            "rejected_records missing required columns: validation_errors",
        ),
    ],
)
def test_validate_kpi_inputs_rejects_missing_columns(
    target: str,
    missing_column: str,
    expected_message: str,
) -> None:
    valid_records = _valid_records()
    rejected_records = _rejected_records()
    if target == "valid":
        valid_records = valid_records.drop(columns=missing_column)
    else:
        rejected_records = rejected_records.drop(columns=missing_column)

    with pytest.raises(KPIInputError, match=expected_message):
        validate_kpi_inputs(valid_records, rejected_records)


@pytest.mark.parametrize(
    ("column", "invalid_value", "expected_message"),
    [
        (
            "lifecycle_status",
            "PENDING",
            "lifecycle_status contains unsupported values: 'PENDING'",
        ),
        (
            "sla_status",
            "AT_RISK",
            "sla_status contains unsupported values: 'AT_RISK'",
        ),
        (
            "priority",
            "P0",
            "priority contains unsupported values: 'P0'",
        ),
    ],
)
def test_validate_kpi_inputs_rejects_unsupported_controlled_values(
    column: str,
    invalid_value: str,
    expected_message: str,
) -> None:
    valid_records = _valid_records()
    valid_records.loc[0, column] = invalid_value

    with pytest.raises(KPIInputError, match=expected_message):
        validate_kpi_inputs(valid_records, _rejected_records())


@pytest.mark.parametrize(
    ("elapsed_hours", "expected_message"),
    [
        ("12", "elapsed_hours must use a numeric dtype"),
        (None, "elapsed_hours must not contain missing values"),
        (-0.5, "elapsed_hours must not contain negative values"),
    ],
)
def test_validate_kpi_inputs_rejects_invalid_elapsed_hours(
    elapsed_hours: object,
    expected_message: str,
) -> None:
    valid_records = _valid_records()
    if isinstance(elapsed_hours, str):
        valid_records["elapsed_hours"] = valid_records[
            "elapsed_hours"
        ].astype(object)
    valid_records.loc[0, "elapsed_hours"] = elapsed_hours

    with pytest.raises(KPIInputError, match=expected_message):
        validate_kpi_inputs(valid_records, _rejected_records())


@pytest.mark.parametrize(
    ("assigned_team", "expected_message"),
    [
        (None, "assigned_team must not contain missing or blank values"),
        ("   ", "assigned_team must not contain missing or blank values"),
        (
            " Service Desk ",
            "assigned_team must be trimmed before KPI calculation",
        ),
    ],
)
def test_validate_kpi_inputs_rejects_invalid_team_labels(
    assigned_team: object,
    expected_message: str,
) -> None:
    valid_records = _valid_records()
    valid_records.loc[0, "assigned_team"] = assigned_team

    with pytest.raises(KPIInputError, match=expected_message):
        validate_kpi_inputs(valid_records, _rejected_records())


@pytest.mark.parametrize(
    "validation_errors",
    [
        None,
        ("VAL-001",),
        [],
        ["VAL-013"],
    ],
)
def test_validate_kpi_inputs_rejects_malformed_validation_errors(
    validation_errors: object,
) -> None:
    rejected_records = _rejected_records()
    rejected_records.at[0, "validation_errors"] = validation_errors

    with pytest.raises(
        KPIInputError,
        match=(
            "validation_errors must contain non-empty lists of "
            "VAL-001 through VAL-012"
        ),
    ):
        validate_kpi_inputs(_valid_records(), rejected_records)


def test_calculate_executive_counts_applies_approved_count_rules() -> None:
    valid_records = _mixed_valid_records()
    rejected_records = _rejected_records()
    original_valid = valid_records.copy(deep=True)
    original_rejected = rejected_records.copy(deep=True)

    result = calculate_executive_counts(valid_records, rejected_records)

    assert result == ExecutiveCounts(
        total_input_records=6,
        valid_ticket_count=4,
        rejected_record_count=2,
        backlog_count=2,
        completed_count=2,
        sla_met_count=2,
        sla_breached_count=2,
        open_sla_breached_count=1,
        completed_sla_met_count=1,
        completed_sla_breached_count=1,
    )
    pd.testing.assert_frame_equal(valid_records, original_valid)
    pd.testing.assert_frame_equal(rejected_records, original_rejected)


def test_executive_counts_result_is_immutable() -> None:
    result = calculate_executive_counts(
        _mixed_valid_records(),
        _rejected_records(),
    )

    with pytest.raises(FrozenInstanceError):
        result.backlog_count = 99  # type: ignore[misc]


def test_calculate_executive_counts_handles_empty_inputs() -> None:
    result = calculate_executive_counts(
        _valid_records().iloc[:0],
        _rejected_records().iloc[:0],
    )

    assert result == ExecutiveCounts(
        total_input_records=0,
        valid_ticket_count=0,
        rejected_record_count=0,
        backlog_count=0,
        completed_count=0,
        sla_met_count=0,
        sla_breached_count=0,
        open_sla_breached_count=0,
        completed_sla_met_count=0,
        completed_sla_breached_count=0,
    )


def test_calculate_executive_counts_handles_all_rejected_input() -> None:
    result = calculate_executive_counts(
        _valid_records().iloc[:0],
        _rejected_records(),
    )

    assert result.total_input_records == 2
    assert result.valid_ticket_count == 0
    assert result.rejected_record_count == 2
    assert result.backlog_count == 0
    assert result.completed_count == 0
    assert result.sla_met_count == 0
    assert result.sla_breached_count == 0


@pytest.mark.parametrize(
    ("field", "expected_rule"),
    [
        ("total_input_records", "REC-001"),
        ("backlog_count", "REC-002"),
        ("sla_met_count", "REC-003"),
        ("completed_sla_met_count", "REC-008"),
    ],
)
def test_validate_executive_reconciliations_fails_clearly(
    field: str,
    expected_rule: str,
) -> None:
    consistent_counts = ExecutiveCounts(
        total_input_records=6,
        valid_ticket_count=4,
        rejected_record_count=2,
        backlog_count=2,
        completed_count=2,
        sla_met_count=2,
        sla_breached_count=2,
        open_sla_breached_count=1,
        completed_sla_met_count=1,
        completed_sla_breached_count=1,
    )
    inconsistent_counts = replace(
        consistent_counts,
        **{field: getattr(consistent_counts, field) + 1},
    )

    with pytest.raises(
        KPIReconciliationError,
        match=f"KPI reconciliation failed: {expected_rule}",
    ):
        validate_executive_reconciliations(inconsistent_counts)


def test_executive_counts_match_approved_synthetic_baseline() -> None:
    dataset_path = (
        Path(__file__).resolve().parents[1]
        / "examples/input/synthetic_it_ticket_dataset.xlsx"
    )
    report_datetime = pd.Timestamp("2026-07-01 12:00")
    source = load_excel_tickets(dataset_path)
    original = source.copy(deep=True)
    validation = validate_tickets(source, report_datetime)
    cleaned = clean_tickets(validation.valid_records)
    enriched = classify_ticket_sla(calculate_ticket_elapsed_hours(
        classify_ticket_lifecycle(cleaned),
        report_datetime,
    ))

    result = calculate_executive_counts(
        enriched,
        validation.rejected_records,
    )

    assert result.total_input_records == 30
    assert result.valid_ticket_count == 20
    assert result.rejected_record_count == 10
    assert result.backlog_count == 10
    assert result.completed_count == 10
    assert result.sla_met_count == 10
    assert result.sla_breached_count == 10
    assert result.open_sla_breached_count == 5
    assert result.completed_sla_met_count == 5
    assert result.completed_sla_breached_count == 5
    pd.testing.assert_frame_equal(source, original)


def test_calculate_executive_summary_applies_rates_and_completed_mean() -> None:
    valid_records = _mixed_valid_records()
    rejected_records = _rejected_records()
    original_valid = valid_records.copy(deep=True)
    original_rejected = rejected_records.copy(deep=True)

    result = calculate_executive_summary(valid_records, rejected_records)
    repeated = calculate_executive_summary(valid_records, rejected_records)

    assert isinstance(result, ExecutiveSummary)
    assert result.total_input_records == 6
    assert result.rejected_record_rate == 2 / 6 * 100
    assert result.current_sla_met_rate == 50.0
    assert result.completed_sla_compliance_rate == 50.0
    assert result.average_resolution_hours == 30.0
    assert result == repeated
    pd.testing.assert_frame_equal(valid_records, original_valid)
    pd.testing.assert_frame_equal(rejected_records, original_rejected)


def test_executive_summary_result_is_immutable() -> None:
    result = calculate_executive_summary(
        _mixed_valid_records(),
        _rejected_records(),
    )

    with pytest.raises(FrozenInstanceError):
        result.current_sla_met_rate = 0.0  # type: ignore[misc]


def test_calculate_executive_summary_handles_empty_inputs() -> None:
    result = calculate_executive_summary(
        _valid_records().iloc[:0],
        _rejected_records().iloc[:0],
    )

    assert result.rejected_record_rate == 0.0
    assert result.current_sla_met_rate == 0.0
    assert result.completed_sla_compliance_rate == 0.0
    assert result.average_resolution_hours is None


def test_calculate_executive_summary_handles_all_rejected_input() -> None:
    result = calculate_executive_summary(
        _valid_records().iloc[:0],
        _rejected_records(),
    )

    assert result.rejected_record_rate == 100.0
    assert result.current_sla_met_rate == 0.0
    assert result.completed_sla_compliance_rate == 0.0
    assert result.average_resolution_hours is None


def test_calculate_executive_summary_handles_no_completed_tickets() -> None:
    valid_records = _valid_records()
    valid_records["lifecycle_status"] = "BACKLOG"

    result = calculate_executive_summary(
        valid_records,
        _rejected_records().iloc[:0],
    )

    assert result.current_sla_met_rate == 50.0
    assert result.completed_sla_compliance_rate == 0.0
    assert result.average_resolution_hours is None


def test_executive_summary_preserves_full_percentage_precision() -> None:
    valid_records = _mixed_valid_records().iloc[:3].copy()

    result = calculate_executive_summary(
        valid_records,
        _rejected_records().iloc[:0],
    )

    assert result.current_sla_met_rate == 2 / 3 * 100


def test_executive_summary_is_independent_from_source_indexes() -> None:
    valid_records = _mixed_valid_records()
    rejected_records = _rejected_records()
    expected = calculate_executive_summary(
        valid_records,
        rejected_records,
    )
    valid_records.index = [9, 2, 2, 1]
    rejected_records.index = [8, 8]

    result = calculate_executive_summary(
        valid_records,
        rejected_records,
    )

    assert result == expected


def test_executive_summary_matches_approved_synthetic_baseline() -> None:
    dataset_path = (
        Path(__file__).resolve().parents[1]
        / "examples/input/synthetic_it_ticket_dataset.xlsx"
    )
    report_datetime = pd.Timestamp("2026-07-01 12:00")
    source = load_excel_tickets(dataset_path)
    validation = validate_tickets(source, report_datetime)
    cleaned = clean_tickets(validation.valid_records)
    enriched = classify_ticket_sla(calculate_ticket_elapsed_hours(
        classify_ticket_lifecycle(cleaned),
        report_datetime,
    ))

    result = calculate_executive_summary(
        enriched,
        validation.rejected_records,
    )

    assert result.rejected_record_rate == 10 / 30 * 100
    assert result.current_sla_met_rate == 50.0
    assert result.completed_sla_compliance_rate == 50.0
    assert result.average_resolution_hours == 25.4


def test_calculate_kpi_by_team_applies_approved_aggregations() -> None:
    valid_records = _team_valid_records()
    rejected_records = _rejected_records()
    original_valid = valid_records.copy(deep=True)
    original_rejected = rejected_records.copy(deep=True)

    result = calculate_kpi_by_team(valid_records, rejected_records)

    assert result.columns.tolist() == list(TEAM_KPI_COLUMNS)
    assert result.to_dict(orient="records") == [
        {
            "assigned_team": "Applications",
            "total_tickets": 2,
            "backlog_count": 0,
            "completed_count": 2,
            "open_sla_breached_count": 0,
            "completed_sla_met_count": 1,
            "completed_sla_breached_count": 1,
            "completed_sla_compliance_rate": 50.0,
            "average_resolution_hours": 20.0,
        },
        {
            "assigned_team": "Infrastructure",
            "total_tickets": 1,
            "backlog_count": 1,
            "completed_count": 0,
            "open_sla_breached_count": 1,
            "completed_sla_met_count": 0,
            "completed_sla_breached_count": 0,
            "completed_sla_compliance_rate": 0.0,
            "average_resolution_hours": None,
        },
        {
            "assigned_team": "Service Desk",
            "total_tickets": 3,
            "backlog_count": 1,
            "completed_count": 2,
            "open_sla_breached_count": 0,
            "completed_sla_met_count": 2,
            "completed_sla_breached_count": 0,
            "completed_sla_compliance_rate": 100.0,
            "average_resolution_hours": 10.0,
        },
    ]
    pd.testing.assert_frame_equal(valid_records, original_valid)
    pd.testing.assert_frame_equal(rejected_records, original_rejected)


def test_calculate_kpi_by_team_returns_stable_empty_schema() -> None:
    result = calculate_kpi_by_team(
        _valid_records().iloc[:0],
        _rejected_records().iloc[:0],
    )

    assert result.empty
    assert result.columns.tolist() == list(TEAM_KPI_COLUMNS)
    assert result.dtypes.astype(str).to_dict() == {
        "assigned_team": "object",
        "total_tickets": "int64",
        "backlog_count": "int64",
        "completed_count": "int64",
        "open_sla_breached_count": "int64",
        "completed_sla_met_count": "int64",
        "completed_sla_breached_count": "int64",
        "completed_sla_compliance_rate": "float64",
        "average_resolution_hours": "object",
    }


def test_calculate_kpi_by_team_is_deterministic_and_index_independent() -> None:
    valid_records = _team_valid_records()
    rejected_records = _rejected_records()
    expected = calculate_kpi_by_team(valid_records, rejected_records)
    valid_records.index = [7, 2, 2, 9, 1, 7]
    rejected_records.index = [5, 5]

    result = calculate_kpi_by_team(valid_records, rejected_records)

    pd.testing.assert_frame_equal(result, expected)


@pytest.mark.parametrize(
    ("column", "expected_rule"),
    [
        ("backlog_count", "REC-004"),
        ("completed_count", "REC-006"),
    ],
)
def test_validate_team_reconciliations_fails_clearly(
    column: str,
    expected_rule: str,
) -> None:
    valid_records = _team_valid_records()
    rejected_records = _rejected_records()
    counts = calculate_executive_counts(valid_records, rejected_records)
    kpi_by_team = calculate_kpi_by_team(valid_records, rejected_records)
    kpi_by_team.loc[0, column] += 1

    with pytest.raises(
        KPIReconciliationError,
        match=f"KPI reconciliation failed: {expected_rule}",
    ):
        validate_team_reconciliations(counts, kpi_by_team)


def test_kpi_by_team_matches_approved_synthetic_baseline() -> None:
    dataset_path = (
        Path(__file__).resolve().parents[1]
        / "examples/input/synthetic_it_ticket_dataset.xlsx"
    )
    report_datetime = pd.Timestamp("2026-07-01 12:00")
    source = load_excel_tickets(dataset_path)
    validation = validate_tickets(source, report_datetime)
    cleaned = clean_tickets(validation.valid_records)
    enriched = classify_ticket_sla(calculate_ticket_elapsed_hours(
        classify_ticket_lifecycle(cleaned),
        report_datetime,
    ))

    result = calculate_kpi_by_team(
        enriched,
        validation.rejected_records,
    )

    assert result["assigned_team"].tolist() == [
        "Applications",
        "Infrastructure",
        "Security",
        "Service Desk",
    ]
    assert result["total_tickets"].tolist() == [5, 5, 5, 5]
    assert result["backlog_count"].tolist() == [3, 2, 2, 3]
    assert result["completed_count"].tolist() == [2, 3, 3, 2]
    assert result["open_sla_breached_count"].tolist() == [1, 0, 2, 2]
    assert result["completed_sla_met_count"].tolist() == [0, 3, 0, 2]
    assert result["completed_sla_breached_count"].tolist() == [2, 0, 3, 0]
    assert result["completed_sla_compliance_rate"].tolist() == [
        0.0,
        100.0,
        0.0,
        100.0,
    ]
    assert result["average_resolution_hours"].tolist() == pytest.approx([
        43.0,
        29 / 3,
        59 / 3,
        40.0,
    ])


def test_calculate_kpi_by_priority_applies_fixed_business_order() -> None:
    valid_records = _priority_valid_records()
    rejected_records = _rejected_records()
    original_valid = valid_records.copy(deep=True)
    original_rejected = rejected_records.copy(deep=True)

    result = calculate_kpi_by_priority(valid_records, rejected_records)

    assert result.columns.tolist() == list(PRIORITY_KPI_COLUMNS)
    assert result.to_dict(orient="records") == [
        {
            "priority": "P1",
            "total_tickets": 2,
            "backlog_count": 1,
            "completed_count": 1,
            "open_sla_breached_count": 1,
            "completed_sla_met_count": 1,
            "completed_sla_breached_count": 0,
            "completed_sla_compliance_rate": 100.0,
            "average_resolution_hours": 8.0,
        },
        {
            "priority": "P2",
            "total_tickets": 1,
            "backlog_count": 1,
            "completed_count": 0,
            "open_sla_breached_count": 0,
            "completed_sla_met_count": 0,
            "completed_sla_breached_count": 0,
            "completed_sla_compliance_rate": 0.0,
            "average_resolution_hours": None,
        },
        {
            "priority": "P3",
            "total_tickets": 2,
            "backlog_count": 0,
            "completed_count": 2,
            "open_sla_breached_count": 0,
            "completed_sla_met_count": 1,
            "completed_sla_breached_count": 1,
            "completed_sla_compliance_rate": 50.0,
            "average_resolution_hours": 21.0,
        },
        {
            "priority": "P4",
            "total_tickets": 0,
            "backlog_count": 0,
            "completed_count": 0,
            "open_sla_breached_count": 0,
            "completed_sla_met_count": 0,
            "completed_sla_breached_count": 0,
            "completed_sla_compliance_rate": 0.0,
            "average_resolution_hours": None,
        },
    ]
    pd.testing.assert_frame_equal(valid_records, original_valid)
    pd.testing.assert_frame_equal(rejected_records, original_rejected)


@pytest.mark.parametrize("input_case", ["empty", "all_rejected"])
def test_calculate_kpi_by_priority_returns_all_priorities_for_no_valid_data(
    input_case: str,
) -> None:
    rejected_records = (
        _rejected_records().iloc[:0]
        if input_case == "empty"
        else _rejected_records()
    )

    result = calculate_kpi_by_priority(
        _valid_records().iloc[:0],
        rejected_records,
    )

    assert result["priority"].tolist() == ["P1", "P2", "P3", "P4"]
    assert result.columns.tolist() == list(PRIORITY_KPI_COLUMNS)
    assert result.dtypes.astype(str).to_dict() == {
        "priority": "object",
        "total_tickets": "int64",
        "backlog_count": "int64",
        "completed_count": "int64",
        "open_sla_breached_count": "int64",
        "completed_sla_met_count": "int64",
        "completed_sla_breached_count": "int64",
        "completed_sla_compliance_rate": "float64",
        "average_resolution_hours": "object",
    }
    assert result[list(PRIORITY_KPI_COLUMNS[1:7])].to_numpy().sum() == 0
    assert result["completed_sla_compliance_rate"].eq(0.0).all()
    assert result["average_resolution_hours"].isna().all()


def test_calculate_kpi_by_priority_is_deterministic_and_index_independent() -> None:
    valid_records = _priority_valid_records()
    rejected_records = _rejected_records()
    expected = calculate_kpi_by_priority(valid_records, rejected_records)
    valid_records.index = [7, 2, 2, 9, 1]
    rejected_records.index = [5, 5]

    result = calculate_kpi_by_priority(valid_records, rejected_records)

    pd.testing.assert_frame_equal(result, expected)


@pytest.mark.parametrize(
    ("column", "expected_rule"),
    [
        ("backlog_count", "REC-005"),
        ("completed_count", "REC-007"),
    ],
)
def test_validate_priority_reconciliations_fails_clearly(
    column: str,
    expected_rule: str,
) -> None:
    valid_records = _priority_valid_records()
    rejected_records = _rejected_records()
    counts = calculate_executive_counts(valid_records, rejected_records)
    kpi_by_priority = calculate_kpi_by_priority(
        valid_records,
        rejected_records,
    )
    kpi_by_priority.loc[0, column] += 1

    with pytest.raises(
        KPIReconciliationError,
        match=f"KPI reconciliation failed: {expected_rule}",
    ):
        validate_priority_reconciliations(counts, kpi_by_priority)


def test_kpi_by_priority_matches_approved_synthetic_baseline() -> None:
    dataset_path = (
        Path(__file__).resolve().parents[1]
        / "examples/input/synthetic_it_ticket_dataset.xlsx"
    )
    report_datetime = pd.Timestamp("2026-07-01 12:00")
    source = load_excel_tickets(dataset_path)
    validation = validate_tickets(source, report_datetime)
    cleaned = clean_tickets(validation.valid_records)
    enriched = classify_ticket_sla(calculate_ticket_elapsed_hours(
        classify_ticket_lifecycle(cleaned),
        report_datetime,
    ))

    result = calculate_kpi_by_priority(
        enriched,
        validation.rejected_records,
    )

    assert result["priority"].tolist() == ["P1", "P2", "P3", "P4"]
    assert result["total_tickets"].tolist() == [4, 6, 6, 4]
    assert result["backlog_count"].tolist() == [2, 3, 3, 2]
    assert result["completed_count"].tolist() == [2, 3, 3, 2]
    assert result["open_sla_breached_count"].tolist() == [1, 1, 2, 1]
    assert result["completed_sla_met_count"].tolist() == [1, 2, 1, 1]
    assert result["completed_sla_breached_count"].tolist() == [1, 1, 2, 1]
    assert result["completed_sla_compliance_rate"].tolist() == pytest.approx([
        50.0,
        2 / 3 * 100,
        1 / 3 * 100,
        50.0,
    ])
    assert result["average_resolution_hours"].tolist() == pytest.approx([
        4.0,
        8.0,
        74 / 3,
        74.0,
    ])
