# Enterprise Excel Reporting & AI Platform

[![Release](https://img.shields.io/badge/release-0.3.0-blue.svg)](CHANGELOG.md)
[![Development](https://img.shields.io/badge/development-0.4.0%20in%20progress-orange.svg)](CHANGELOG.md)
[![Tests](https://img.shields.io/badge/tests-131%20passing-brightgreen.svg)](tests)

An enterprise-oriented Python platform for validating operational Excel data,
applying deterministic business rules, calculating auditable KPIs, and producing
structured management reports.

The repository is both a working software product and a professional portfolio
project. It demonstrates how business requirements can be translated into tested,
traceable, and maintainable data-processing components before introducing web or
AI delivery layers.

## Project status

| Item | Current state |
|---|---|
| Stable release | `v0.3.0` — Cleaning and Business Rules Engine |
| Development milestone | `v0.4.0` — KPI and Reporting Engine |
| Development version | `0.4.0.dev0` |
| Active branch | `feature/kpi-reporting-engine` |
| Automated suite | 131 passing tests |
| Acceptance dataset | 30 input, 20 valid, 10 rejected |

### Stable release: v0.3.0

The stable release provides:

- controlled loading from the Excel `Tickets` worksheet;
- workbook and required-column validation;
- twelve record-level validation rules (`VAL-001`–`VAL-012`);
- separation of valid and rejected records;
- deterministic cleaning of datetime and SLA-target fields;
- lifecycle classification into `BACKLOG` and `COMPLETED`;
- calendar-hour elapsed-time calculation;
- SLA classification into `MET` and `BREACHED`;
- source DataFrame preservation and empty-pipeline handling;
- 83 automated tests at the release checkpoint.

See the [v0.3.0 verification record](docs/RELEASE_V0.3.0_VERIFICATION.md)
for the complete release evidence.

### Development checkpoint: v0.4.0

The active branch currently provides:

- complete KPI input-contract validation;
- immutable executive counts and summary indicators;
- current SLA health and completed-ticket compliance as separate metrics;
- completed-ticket average resolution time;
- deterministic KPI aggregation by assigned team;
- fixed-order KPI aggregation for `P1`, `P2`, `P3`, and `P4`;
- stable schemas for empty and all-rejected inputs;
- reconciliation enforcement for `REC-001` through `REC-008`;
- fixed-schema data-quality aggregation for `VAL-001` through `VAL-012`;
- deterministic identification of every most-frequent rejection rule;
- immutable combined `KPIResult` contract for downstream reporting;
- full-precision calculations without presentation rounding;
- 140 passing automated tests.

Remaining v0.4.0 scope:

1. Excel Reporting Engine;
2. end-to-end report verification;
3. release verification and publication.

The approved rules are defined in the
[KPI Engine Specification](docs/KPI_SPECIFICATION.md).

## Business objective

Many operations teams manage critical data through manually maintained Excel
workbooks. This can make validation, reporting, and audit activities slow,
inconsistent, and dependent on individual knowledge.

The MVP transforms an IT ticket workbook into a deterministic reporting pipeline
that can:

1. load a controlled Excel source;
2. validate structure and individual records;
3. quarantine rejected records with every applicable reason;
4. normalize valid data;
5. apply explicit lifecycle and SLA rules;
6. calculate executive and segmented KPIs;
7. export an auditable Excel report.

## Processing pipeline

```mermaid
flowchart TD
    A["Excel workbook"] --> B["Excel Loader"]
    B --> C["Validation Engine"]
    C --> D["Cleaning Engine"]
    D --> E["Business Rules Engine"]
    E --> F["KPI Engine"]
    F --> G["Reporting Engine (planned)"]
```

Rejected records leave the operational calculation path after validation and never
contribute to business KPIs.

## Implemented components

| Module | Responsibility | Status |
|---|---|---|
| `excel_loader.py` | Load and structurally validate the `Tickets` worksheet | Stable |
| `ticket_validator.py` | Apply `VAL-001`–`VAL-012` and split valid/rejected records | Stable |
| `ticket_cleaner.py` | Normalize validated datetime and numeric fields | Stable |
| `ticket_business_rules.py` | Apply lifecycle, elapsed-time, and SLA rules | Stable |
| `kpi_engine.py` | Calculate executive, team, priority, quality, and reconciliation outputs | Implemented |
| Reporting Engine | Create the structured output workbook | Planned |

Business logic remains independent from Excel formatting, Flask, and future AI
services.

## KPI contract

The current KPI Engine calculates:

- total, valid, and rejected record counts;
- rejected-record rate;
- backlog and completed counts;
- current SLA met and breached counts;
- open backlog already outside SLA;
- completed-ticket SLA performance;
- average completed-ticket resolution hours;
- the same operational profile by team and priority;
- affected-record counts and input rates for every validation rule;
- the most-frequent rejection rule or tied rules;
- explicit successful reconciliation results for `REC-001`–`REC-008`.

Current acceptance baseline:

| KPI | Expected result |
|---|---:|
| Total input records | 30 |
| Valid tickets | 20 |
| Rejected records | 10 |
| Backlog | 10 |
| Completed | 10 |
| SLA met | 10 |
| SLA breached | 10 |
| Current SLA met rate | 50.0% |
| Completed SLA compliance | 50.0% |
| Average resolution time | 25.4 hours |

The engine preserves full numeric precision. Display rounding and percentage
formatting belong to the future Reporting Engine.

## Validation rules

| Rule | Validation |
|---|---|
| `VAL-001` | `ticket_id` is required |
| `VAL-002` | Every occurrence of a duplicated `ticket_id` is rejected |
| `VAL-003` | `created_at` must be a valid datetime |
| `VAL-004` | `created_at` must not be later than `report_datetime` |
| `VAL-005` | Status must be supported |
| `VAL-006` | Completed tickets require `closed_at` |
| `VAL-007` | Active tickets must not contain `closed_at` |
| `VAL-008` | `closed_at` must not precede `created_at` |
| `VAL-009` | `closed_at`, when present, must be a valid datetime |
| `VAL-010` | Priority must be `P1`, `P2`, `P3`, or `P4` |
| `VAL-011` | `assigned_team` is required |
| `VAL-012` | `sla_target_hours` must be numeric and greater than zero |

## Repository structure

```text
enterprise-excel-reporting-ai-platform/
├── src/excel_reporting/
│   ├── __init__.py
│   ├── excel_loader.py
│   ├── ticket_validator.py
│   ├── ticket_cleaner.py
│   ├── ticket_business_rules.py
│   └── kpi_engine.py
├── tests/
│   ├── test_excel_loader.py
│   ├── test_ticket_validator.py
│   ├── test_ticket_cleaner.py
│   ├── test_ticket_business_rules.py
│   ├── test_kpi_engine.py
│   └── test_package_metadata.py
├── docs/
│   ├── adr/
│   ├── ARCHITECTURE.md
│   ├── DATASET_SPECIFICATION.md
│   ├── KPI_SPECIFICATION.md
│   ├── MVP_BUSINESS_REQUIREMENTS.md
│   └── RELEASE_V0.3.0_VERIFICATION.md
├── config/
├── data/
│   ├── input/
│   └── output/
├── examples/input/
├── reports/
├── AGENTS.md
├── CHANGELOG.md
├── LICENSE
├── README.md
└── requirements.txt
```

Directory roles:

- `examples/input/` contains the versioned acceptance fixture used by integration
  tests;
- `data/input/` is the operational input workspace and currently mirrors the
  approved synthetic fixture;
- `data/output/` and `reports/` are reserved for generated artifacts;
- `config/` is reserved for runtime configuration when the approved roadmap
  reaches that increment.

Empty architectural layers are intentionally not created before they have a real
responsibility and implementation.

## Quick start

Clone the repository and create an isolated environment.

### Windows PowerShell

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -m pytest
```

### macOS or Linux

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m pytest
```

Run a focused test module during development:

```bash
python -m pytest tests/test_kpi_engine.py
```

The CLI and Excel report writer are not yet part of the published contract. Current
functionality is exercised through Python components and automated integration tests.

## Documentation map

| Document | Purpose |
|---|---|
| [MVP Business Requirements](docs/MVP_BUSINESS_REQUIREMENTS.md) | Approved business problem, scope, and acceptance criteria |
| [Architecture](docs/ARCHITECTURE.md) | Architectural boundaries and evolution strategy |
| [Dataset Specification](docs/DATASET_SPECIFICATION.md) | Synthetic fixture and expected baseline |
| [KPI Specification](docs/KPI_SPECIFICATION.md) | KPI formulas, schemas, precision, and reconciliation rules |
| [ADR-001](docs/adr/ADR-001-pragmatic-hexagonal-architecture.md) | Pragmatic hexagonal architecture decision |
| [Changelog](CHANGELOG.md) | Versioned delivery history |

## Release roadmap

| Version | Milestone |
|---|---|
| `0.1.0` | Foundation, synthetic dataset, and Excel Loader |
| `0.2.0` | Validation Engine and data-quality controls |
| `0.3.0` | Cleaning and Business Rules Engine |
| `0.4.0` | KPI and Reporting Engine |
| `0.5.0` | Logging, configuration, and expanded testing |
| `0.6.0` | Flask REST API |
| `0.7.0` | AI Reporting Agent |
| `0.8.0`–`0.9.0` | Hardening, security, and deployment preparation |
| `1.0.0` | Stable, documented, deployable MVP |

## Engineering principles

- Business requirements before code.
- Deterministic calculations before AI commentary.
- Structural failures stop processing; record failures are quarantined.
- Rejected records never contribute to operational KPIs.
- Business logic remains independent from delivery technologies.
- Source data is preserved unless mutation is explicitly authorized.
- Every release checkpoint is tested, documented, and traceable.
- Only synthetic or anonymized data belongs in the repository.

## AI-assisted development

AI supports planning, implementation, review, debugging, testing, and
documentation. Human ownership remains responsible for business meaning,
architecture, acceptance criteria, release approval, and validation of outputs.

Future AI components will interpret validated KPI outputs; they will never calculate
or invent business facts.

## Versioning

The project follows Semantic Versioning. During active development it remains in the
`0.x.x` series. Development branches use PEP 440 development versions such as
`0.4.0.dev0`; stable release tags use versions such as `v0.4.0`.

## Author

Marco Cicatiello — Business Analyst and Applied AI Engineer.
