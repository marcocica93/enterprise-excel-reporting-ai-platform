"""Calcolo deterministico dei KPI sui ticket validati."""

from dataclasses import asdict, dataclass

import pandas as pd
from pandas.api.types import is_bool_dtype, is_numeric_dtype

from .ticket_validator import (
    SUPPORTED_PRIORITIES,
    VALIDATION_ERRORS_COLUMN,
)


REQUIRED_VALID_COLUMNS = (
    "ticket_id",
    "priority",
    "assigned_team",
    "lifecycle_status",
    "elapsed_hours",
    "sla_status",
)
REQUIRED_REJECTED_COLUMNS = (VALIDATION_ERRORS_COLUMN,)
SUPPORTED_LIFECYCLE_STATUSES = ("BACKLOG", "COMPLETED")
SUPPORTED_SLA_STATUSES = ("MET", "BREACHED")
SUPPORTED_VALIDATION_RULES = tuple(
    f"VAL-{rule_number:03d}" for rule_number in range(1, 13)
)
TEAM_KPI_COLUMNS = (
    "assigned_team",
    "total_tickets",
    "backlog_count",
    "completed_count",
    "open_sla_breached_count",
    "completed_sla_met_count",
    "completed_sla_breached_count",
    "completed_sla_compliance_rate",
    "average_resolution_hours",
)
TEAM_KPI_COUNT_COLUMNS = (
    "total_tickets",
    "backlog_count",
    "completed_count",
    "open_sla_breached_count",
    "completed_sla_met_count",
    "completed_sla_breached_count",
)
PRIORITY_KPI_COLUMNS = (
    "priority",
    *TEAM_KPI_COLUMNS[1:],
)
DATA_QUALITY_COLUMNS = (
    "validation_rule",
    "affected_record_count",
    "affected_input_rate",
)
RECONCILIATION_CHECK_COLUMNS = (
    "reconciliation_rule",
    "passed",
)
SUPPORTED_RECONCILIATION_RULES = tuple(
    f"REC-{rule_number:03d}" for rule_number in range(1, 9)
)


class KPIInputError(ValueError):
    """Segnala una violazione del contratto interno del KPI Engine."""


class KPIReconciliationError(ValueError):
    """Segnala conteggi KPI internamente incoerenti."""


@dataclass(frozen=True, slots=True)
class ExecutiveCounts:
    """Contiene i conteggi executive approvati per il KPI Engine."""

    total_input_records: int
    valid_ticket_count: int
    rejected_record_count: int
    backlog_count: int
    completed_count: int
    sla_met_count: int
    sla_breached_count: int
    open_sla_breached_count: int
    completed_sla_met_count: int
    completed_sla_breached_count: int


@dataclass(frozen=True, slots=True)
class ExecutiveSummary(ExecutiveCounts):
    """Estende i conteggi con gli indicatori executive derivati."""

    rejected_record_rate: float
    current_sla_met_rate: float
    completed_sla_compliance_rate: float
    average_resolution_hours: float | None
    most_frequent_rejection_rules: tuple[str, ...]


@dataclass(frozen=True, slots=True, eq=False)
class KPIResult:
    """Contiene l'output completo e combinato del KPI Engine."""

    executive_summary: ExecutiveSummary
    kpi_by_team: pd.DataFrame
    kpi_by_priority: pd.DataFrame
    data_quality_summary: pd.DataFrame
    reconciliation_checks: pd.DataFrame


def _raise_for_invalid_frame_type(
    dataframe: object,
    frame_name: str,
) -> None:
    if not isinstance(dataframe, pd.DataFrame):
        raise KPIInputError(f"{frame_name} must be a pandas DataFrame")


def _raise_for_missing_columns(
    dataframe: pd.DataFrame,
    frame_name: str,
    required_columns: tuple[str, ...],
) -> None:
    missing_columns = [
        column for column in required_columns
        if column not in dataframe.columns
    ]
    if missing_columns:
        formatted_columns = ", ".join(missing_columns)
        raise KPIInputError(
            f"{frame_name} missing required columns: {formatted_columns}"
        )


def _raise_for_unsupported_values(
    dataframe: pd.DataFrame,
    column: str,
    supported_values: tuple[str, ...],
) -> None:
    invalid_mask = ~dataframe[column].isin(supported_values)
    if invalid_mask.any():
        invalid_values = (
            dataframe.loc[invalid_mask, column]
            .drop_duplicates()
            .tolist()
        )
        formatted_values = ", ".join(
            repr(value) for value in invalid_values
        )
        raise KPIInputError(
            f"{column} contains unsupported values: {formatted_values}"
        )


def _validate_elapsed_hours(valid_records: pd.DataFrame) -> None:
    elapsed_hours = valid_records["elapsed_hours"]

    if (
        not is_numeric_dtype(elapsed_hours.dtype)
        or is_bool_dtype(elapsed_hours.dtype)
    ):
        raise KPIInputError("elapsed_hours must use a numeric dtype")

    if elapsed_hours.isna().any():
        raise KPIInputError(
            "elapsed_hours must not contain missing values"
        )

    if elapsed_hours.lt(0).any():
        raise KPIInputError(
            "elapsed_hours must not contain negative values"
        )


def _validate_assigned_team(valid_records: pd.DataFrame) -> None:
    assigned_team = valid_records["assigned_team"]
    assigned_team_as_text = assigned_team.astype("string")
    trimmed_team = assigned_team_as_text.str.strip()
    missing_or_blank = (
        assigned_team.isna()
        | trimmed_team.eq("").fillna(False)
    )

    if missing_or_blank.any():
        raise KPIInputError(
            "assigned_team must not contain missing or blank values"
        )

    not_trimmed = assigned_team_as_text.ne(trimmed_team).fillna(False)
    if not_trimmed.any():
        raise KPIInputError(
            "assigned_team must be trimmed before KPI calculation"
        )


def _validate_rejection_errors(
    rejected_records: pd.DataFrame,
) -> None:
    def is_valid_rule_list(value: object) -> bool:
        return (
            isinstance(value, list)
            and bool(value)
            and all(
                isinstance(rule, str)
                and rule in SUPPORTED_VALIDATION_RULES
                for rule in value
            )
        )

    valid_error_lists = rejected_records[VALIDATION_ERRORS_COLUMN].map(
        is_valid_rule_list
    )
    if not valid_error_lists.all():
        raise KPIInputError(
            "validation_errors must contain non-empty lists of "
            "VAL-001 through VAL-012"
        )


def validate_kpi_inputs(
    valid_records: pd.DataFrame,
    rejected_records: pd.DataFrame,
) -> None:
    """Verifica le precondizioni approvate del KPI Engine.

    Il controllo non modifica i DataFrame sorgente. Una violazione rappresenta
    un errore interno di pipeline e interrompe l'elaborazione.
    """

    _raise_for_invalid_frame_type(valid_records, "valid_records")
    _raise_for_invalid_frame_type(rejected_records, "rejected_records")
    _raise_for_missing_columns(
        valid_records,
        "valid_records",
        REQUIRED_VALID_COLUMNS,
    )
    _raise_for_missing_columns(
        rejected_records,
        "rejected_records",
        REQUIRED_REJECTED_COLUMNS,
    )

    _raise_for_unsupported_values(
        valid_records,
        "lifecycle_status",
        SUPPORTED_LIFECYCLE_STATUSES,
    )
    _raise_for_unsupported_values(
        valid_records,
        "sla_status",
        SUPPORTED_SLA_STATUSES,
    )
    _raise_for_unsupported_values(
        valid_records,
        "priority",
        SUPPORTED_PRIORITIES,
    )
    _validate_elapsed_hours(valid_records)
    _validate_assigned_team(valid_records)
    _validate_rejection_errors(rejected_records)


def validate_executive_reconciliations(
    counts: ExecutiveCounts,
) -> None:
    """Interrompe l'elaborazione se i conteggi executive non quadrano."""

    reconciliation_results = {
        "REC-001": counts.total_input_records == (
            counts.valid_ticket_count + counts.rejected_record_count
        ),
        "REC-002": counts.valid_ticket_count == (
            counts.backlog_count + counts.completed_count
        ),
        "REC-003": counts.valid_ticket_count == (
            counts.sla_met_count + counts.sla_breached_count
        ),
        "REC-008": counts.completed_count == (
            counts.completed_sla_met_count
            + counts.completed_sla_breached_count
        ),
    }
    failed_rules = [
        rule
        for rule, passed in reconciliation_results.items()
        if not passed
    ]

    if failed_rules:
        formatted_rules = ", ".join(failed_rules)
        raise KPIReconciliationError(
            f"KPI reconciliation failed: {formatted_rules}"
        )


def calculate_executive_counts(
    valid_records: pd.DataFrame,
    rejected_records: pd.DataFrame,
) -> ExecutiveCounts:
    """Calcola i conteggi executive e ne verifica la riconciliazione."""

    validate_kpi_inputs(valid_records, rejected_records)

    backlog_mask = valid_records["lifecycle_status"].eq("BACKLOG")
    completed_mask = valid_records["lifecycle_status"].eq("COMPLETED")
    sla_met_mask = valid_records["sla_status"].eq("MET")
    sla_breached_mask = valid_records["sla_status"].eq("BREACHED")

    counts = ExecutiveCounts(
        total_input_records=len(valid_records) + len(rejected_records),
        valid_ticket_count=len(valid_records),
        rejected_record_count=len(rejected_records),
        backlog_count=int(backlog_mask.sum()),
        completed_count=int(completed_mask.sum()),
        sla_met_count=int(sla_met_mask.sum()),
        sla_breached_count=int(sla_breached_mask.sum()),
        open_sla_breached_count=int(
            (backlog_mask & sla_breached_mask).sum()
        ),
        completed_sla_met_count=int(
            (completed_mask & sla_met_mask).sum()
        ),
        completed_sla_breached_count=int(
            (completed_mask & sla_breached_mask).sum()
        ),
    )
    validate_executive_reconciliations(counts)

    return counts


def _calculate_percentage(
    numerator: int,
    denominator: int,
) -> float:
    if denominator == 0:
        return 0.0
    return numerator / denominator * 100


def _calculate_rejection_rule_counts(
    rejected_records: pd.DataFrame,
) -> pd.Series:
    """Conta i record interessati da ogni regola, una volta per record."""

    if rejected_records.empty:
        return pd.Series(
            0,
            index=SUPPORTED_VALIDATION_RULES,
            dtype="int64",
        )

    unique_rules_per_record = rejected_records[
        VALIDATION_ERRORS_COLUMN
    ].map(lambda rules: tuple(dict.fromkeys(rules)))
    return (
        unique_rules_per_record.explode()
        .value_counts(sort=False)
        .reindex(SUPPORTED_VALIDATION_RULES, fill_value=0)
        .astype("int64")
    )


def _most_frequent_rejection_rules(
    rejected_records: pd.DataFrame,
) -> tuple[str, ...]:
    if rejected_records.empty:
        return ()

    rule_counts = _calculate_rejection_rule_counts(rejected_records)
    highest_count = int(rule_counts.max())
    return tuple(
        rule
        for rule, count in rule_counts.items()
        if count == highest_count
    )


def calculate_executive_summary(
    valid_records: pd.DataFrame,
    rejected_records: pd.DataFrame,
) -> ExecutiveSummary:
    """Calcola tutti gli indicatori executive approvati."""

    counts = calculate_executive_counts(
        valid_records,
        rejected_records,
    )
    completed_elapsed_hours = valid_records.loc[
        valid_records["lifecycle_status"].eq("COMPLETED"),
        "elapsed_hours",
    ]
    average_resolution_hours = (
        None
        if completed_elapsed_hours.empty
        else float(completed_elapsed_hours.mean())
    )

    return ExecutiveSummary(
        **asdict(counts),
        rejected_record_rate=_calculate_percentage(
            counts.rejected_record_count,
            counts.total_input_records,
        ),
        current_sla_met_rate=_calculate_percentage(
            counts.sla_met_count,
            counts.valid_ticket_count,
        ),
        completed_sla_compliance_rate=_calculate_percentage(
            counts.completed_sla_met_count,
            counts.completed_count,
        ),
        average_resolution_hours=average_resolution_hours,
        most_frequent_rejection_rules=_most_frequent_rejection_rules(
            rejected_records
        ),
    )


def _empty_team_kpi_dataframe() -> pd.DataFrame:
    return pd.DataFrame({
        "assigned_team": pd.Series(dtype="object"),
        "total_tickets": pd.Series(dtype="int64"),
        "backlog_count": pd.Series(dtype="int64"),
        "completed_count": pd.Series(dtype="int64"),
        "open_sla_breached_count": pd.Series(dtype="int64"),
        "completed_sla_met_count": pd.Series(dtype="int64"),
        "completed_sla_breached_count": pd.Series(dtype="int64"),
        "completed_sla_compliance_rate": pd.Series(dtype="float64"),
        "average_resolution_hours": pd.Series(dtype="object"),
    })


def validate_team_reconciliations(
    counts: ExecutiveCounts,
    kpi_by_team: pd.DataFrame,
) -> None:
    """Verifica che i totali per team quadrino con i conteggi executive."""

    reconciliation_results = {
        "REC-004": counts.backlog_count
        == int(kpi_by_team["backlog_count"].sum()),
        "REC-006": counts.completed_count
        == int(kpi_by_team["completed_count"].sum()),
    }
    failed_rules = [
        rule
        for rule, passed in reconciliation_results.items()
        if not passed
    ]

    if failed_rules:
        formatted_rules = ", ".join(failed_rules)
        raise KPIReconciliationError(
            f"KPI reconciliation failed: {formatted_rules}"
        )


def calculate_kpi_by_team(
    valid_records: pd.DataFrame,
    rejected_records: pd.DataFrame,
) -> pd.DataFrame:
    """Aggrega workload e performance per team operativo."""

    counts = calculate_executive_counts(
        valid_records,
        rejected_records,
    )
    if valid_records.empty:
        result = _empty_team_kpi_dataframe()
        validate_team_reconciliations(counts, result)
        return result

    backlog_mask = valid_records["lifecycle_status"].eq("BACKLOG")
    completed_mask = valid_records["lifecycle_status"].eq("COMPLETED")
    sla_met_mask = valid_records["sla_status"].eq("MET")
    sla_breached_mask = valid_records["sla_status"].eq("BREACHED")
    working_dataframe = pd.DataFrame({
        "assigned_team": valid_records["assigned_team"],
        "is_backlog": backlog_mask,
        "is_completed": completed_mask,
        "is_open_sla_breached": backlog_mask & sla_breached_mask,
        "is_completed_sla_met": completed_mask & sla_met_mask,
        "is_completed_sla_breached": (
            completed_mask & sla_breached_mask
        ),
        "completed_elapsed_hours": valid_records["elapsed_hours"].where(
            completed_mask
        ),
    })

    result = (
        working_dataframe.groupby(
            "assigned_team",
            as_index=False,
            sort=True,
        )
        .agg(
            total_tickets=("is_backlog", "size"),
            backlog_count=("is_backlog", "sum"),
            completed_count=("is_completed", "sum"),
            open_sla_breached_count=("is_open_sla_breached", "sum"),
            completed_sla_met_count=("is_completed_sla_met", "sum"),
            completed_sla_breached_count=(
                "is_completed_sla_breached",
                "sum",
            ),
            average_resolution_hours=("completed_elapsed_hours", "mean"),
        )
        .reset_index(drop=True)
    )
    result["completed_sla_compliance_rate"] = (
        result["completed_sla_met_count"]
        .div(result["completed_count"])
        .mul(100)
        .where(result["completed_count"].ne(0), 0.0)
    )
    result["assigned_team"] = result["assigned_team"].astype(object)
    result[list(TEAM_KPI_COUNT_COLUMNS)] = result[
        list(TEAM_KPI_COUNT_COLUMNS)
    ].astype("int64")
    result["completed_sla_compliance_rate"] = result[
        "completed_sla_compliance_rate"
    ].astype("float64")
    result["average_resolution_hours"] = result[
        "average_resolution_hours"
    ].astype(object)
    result.loc[
        result["completed_count"].eq(0),
        "average_resolution_hours",
    ] = None
    result = result.loc[:, TEAM_KPI_COLUMNS]

    validate_team_reconciliations(counts, result)

    return result


def _empty_priority_kpi_dataframe() -> pd.DataFrame:
    row_count = len(SUPPORTED_PRIORITIES)
    return pd.DataFrame({
        "priority": pd.Series(SUPPORTED_PRIORITIES, dtype="object"),
        "total_tickets": pd.Series([0] * row_count, dtype="int64"),
        "backlog_count": pd.Series([0] * row_count, dtype="int64"),
        "completed_count": pd.Series([0] * row_count, dtype="int64"),
        "open_sla_breached_count": pd.Series(
            [0] * row_count,
            dtype="int64",
        ),
        "completed_sla_met_count": pd.Series(
            [0] * row_count,
            dtype="int64",
        ),
        "completed_sla_breached_count": pd.Series(
            [0] * row_count,
            dtype="int64",
        ),
        "completed_sla_compliance_rate": pd.Series(
            [0.0] * row_count,
            dtype="float64",
        ),
        "average_resolution_hours": pd.Series(
            [None] * row_count,
            dtype="object",
        ),
    })


def validate_priority_reconciliations(
    counts: ExecutiveCounts,
    kpi_by_priority: pd.DataFrame,
) -> None:
    """Verifica che i totali per priorita quadrino con l'executive summary."""

    reconciliation_results = {
        "REC-005": counts.backlog_count
        == int(kpi_by_priority["backlog_count"].sum()),
        "REC-007": counts.completed_count
        == int(kpi_by_priority["completed_count"].sum()),
    }
    failed_rules = [
        rule
        for rule, passed in reconciliation_results.items()
        if not passed
    ]

    if failed_rules:
        formatted_rules = ", ".join(failed_rules)
        raise KPIReconciliationError(
            f"KPI reconciliation failed: {formatted_rules}"
        )


def calculate_kpi_by_priority(
    valid_records: pd.DataFrame,
    rejected_records: pd.DataFrame,
) -> pd.DataFrame:
    """Aggrega workload e performance nell'ordine P1, P2, P3, P4."""

    counts = calculate_executive_counts(
        valid_records,
        rejected_records,
    )
    if valid_records.empty:
        result = _empty_priority_kpi_dataframe()
        validate_priority_reconciliations(counts, result)
        return result

    backlog_mask = valid_records["lifecycle_status"].eq("BACKLOG")
    completed_mask = valid_records["lifecycle_status"].eq("COMPLETED")
    sla_met_mask = valid_records["sla_status"].eq("MET")
    sla_breached_mask = valid_records["sla_status"].eq("BREACHED")
    working_dataframe = pd.DataFrame({
        "priority": valid_records["priority"],
        "is_backlog": backlog_mask,
        "is_completed": completed_mask,
        "is_open_sla_breached": backlog_mask & sla_breached_mask,
        "is_completed_sla_met": completed_mask & sla_met_mask,
        "is_completed_sla_breached": (
            completed_mask & sla_breached_mask
        ),
        "completed_elapsed_hours": valid_records["elapsed_hours"].where(
            completed_mask
        ),
    })

    result = (
        working_dataframe.groupby(
            "priority",
            sort=False,
        )
        .agg(
            total_tickets=("is_backlog", "size"),
            backlog_count=("is_backlog", "sum"),
            completed_count=("is_completed", "sum"),
            open_sla_breached_count=("is_open_sla_breached", "sum"),
            completed_sla_met_count=("is_completed_sla_met", "sum"),
            completed_sla_breached_count=(
                "is_completed_sla_breached",
                "sum",
            ),
            average_resolution_hours=("completed_elapsed_hours", "mean"),
        )
        .reindex(SUPPORTED_PRIORITIES)
        .rename_axis("priority")
        .reset_index()
    )
    result[list(TEAM_KPI_COUNT_COLUMNS)] = (
        result[list(TEAM_KPI_COUNT_COLUMNS)]
        .fillna(0)
        .astype("int64")
    )
    result["completed_sla_compliance_rate"] = (
        result["completed_sla_met_count"]
        .div(result["completed_count"])
        .mul(100)
        .where(result["completed_count"].ne(0), 0.0)
        .astype("float64")
    )
    result["priority"] = result["priority"].astype(object)
    result["average_resolution_hours"] = result[
        "average_resolution_hours"
    ].astype(object)
    result.loc[
        result["completed_count"].eq(0),
        "average_resolution_hours",
    ] = None
    result = result.loc[:, PRIORITY_KPI_COLUMNS]

    validate_priority_reconciliations(counts, result)

    return result


def calculate_data_quality_summary(
    valid_records: pd.DataFrame,
    rejected_records: pd.DataFrame,
) -> pd.DataFrame:
    """Aggrega le non conformita per regola di validazione."""

    validate_kpi_inputs(valid_records, rejected_records)
    total_input_records = len(valid_records) + len(rejected_records)
    rule_counts = _calculate_rejection_rule_counts(rejected_records)
    if total_input_records == 0:
        affected_input_rate = pd.Series(
            0.0,
            index=SUPPORTED_VALIDATION_RULES,
            dtype="float64",
        )
    else:
        affected_input_rate = (
            rule_counts.div(total_input_records).mul(100).astype("float64")
        )

    return pd.DataFrame({
        "validation_rule": pd.Series(
            SUPPORTED_VALIDATION_RULES,
            dtype="object",
        ),
        "affected_record_count": pd.Series(
            rule_counts.to_numpy(),
            dtype="int64",
        ),
        "affected_input_rate": pd.Series(
            affected_input_rate.to_numpy(),
            dtype="float64",
        ),
    }).loc[:, DATA_QUALITY_COLUMNS]


def _build_reconciliation_checks(
    counts: ExecutiveCounts,
    kpi_by_team: pd.DataFrame,
    kpi_by_priority: pd.DataFrame,
) -> pd.DataFrame:
    reconciliation_results = {
        "REC-001": counts.total_input_records == (
            counts.valid_ticket_count + counts.rejected_record_count
        ),
        "REC-002": counts.valid_ticket_count == (
            counts.backlog_count + counts.completed_count
        ),
        "REC-003": counts.valid_ticket_count == (
            counts.sla_met_count + counts.sla_breached_count
        ),
        "REC-004": counts.backlog_count
        == int(kpi_by_team["backlog_count"].sum()),
        "REC-005": counts.backlog_count
        == int(kpi_by_priority["backlog_count"].sum()),
        "REC-006": counts.completed_count
        == int(kpi_by_team["completed_count"].sum()),
        "REC-007": counts.completed_count
        == int(kpi_by_priority["completed_count"].sum()),
        "REC-008": counts.completed_count == (
            counts.completed_sla_met_count
            + counts.completed_sla_breached_count
        ),
    }
    failed_rules = [
        rule
        for rule, passed in reconciliation_results.items()
        if not passed
    ]
    if failed_rules:
        formatted_rules = ", ".join(failed_rules)
        raise KPIReconciliationError(
            f"KPI reconciliation failed: {formatted_rules}"
        )

    return pd.DataFrame({
        "reconciliation_rule": pd.Series(
            SUPPORTED_RECONCILIATION_RULES,
            dtype="object",
        ),
        "passed": pd.Series(
            [
                reconciliation_results[rule]
                for rule in SUPPORTED_RECONCILIATION_RULES
            ],
            dtype="bool",
        ),
    }).loc[:, RECONCILIATION_CHECK_COLUMNS]


def calculate_kpis(
    valid_records: pd.DataFrame,
    rejected_records: pd.DataFrame,
) -> KPIResult:
    """Calcola il risultato completo, deterministico e riconciliato."""

    executive_summary = calculate_executive_summary(
        valid_records,
        rejected_records,
    )
    kpi_by_team = calculate_kpi_by_team(
        valid_records,
        rejected_records,
    )
    kpi_by_priority = calculate_kpi_by_priority(
        valid_records,
        rejected_records,
    )
    data_quality_summary = calculate_data_quality_summary(
        valid_records,
        rejected_records,
    )
    reconciliation_checks = _build_reconciliation_checks(
        executive_summary,
        kpi_by_team,
        kpi_by_priority,
    )

    return KPIResult(
        executive_summary=executive_summary,
        kpi_by_team=kpi_by_team,
        kpi_by_priority=kpi_by_priority,
        data_quality_summary=data_quality_summary,
        reconciliation_checks=reconciliation_checks,
    )
