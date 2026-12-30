# SAStatFlow

**An independent Python and Streamlit application for statistical data ingestion, validation, cataloguing, processing and South African retail-trade analysis.**

[Open the live application](https://thatomakgatho-sastatflow.streamlit.app/) · [View the source code](https://github.com/Thato-Makgatho/sastatflow)

## Overview

SAStatFlow is a developing statistical-data workflow that brings data import, quality checks, dataset organisation and applied analysis into one application. It is intended as a practical portfolio project at the intersection of economic statistics, data engineering and applied economic research.

The current public case study uses Statistics South Africa's **P6242.1 - Retail Trade Sales** time series, which begins in January 2002. The project explores historical retail-trade trends, sector performance, growth rates, data quality and statistical visualisation.

## Main capabilities

- Import CSV and Excel statistical datasets.
- Inspect metadata, missing values, duplicates and potential data-quality issues.
- Standardise and process statistical datasets.
- Maintain a SQLite-based dataset catalogue.
- Manage dataset bundles and verify file integrity.
- Explore retail-trade time series and sector performance.
- Produce analytical reports, robustness outputs and visualisations.

## Technology

- **Language and data:** Python, Pandas and NumPy
- **Application:** Streamlit
- **Visualisation:** Plotly and Matplotlib
- **Storage:** SQLite and filesystem-based dataset storage
- **Excel:** OpenPyXL and XlsxWriter
- **Validation:** Pydantic
- **Testing:** Pytest

## Run locally

Python 3.12 is recommended for the current development environment.

Create and activate a virtual environment.

**Windows PowerShell**

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements-dev.txt
streamlit run app.py
```

**macOS / Linux**

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -r requirements-dev.txt
streamlit run app.py
```

## Tests

The repository includes tests covering dataset cataloguing, data import, filesystem storage, data-quality rules, retail-trade analysis and Streamlit integration.

Run the test suite from the repository root:

```bash
python -m pytest -q
```

Test counts can change as the project evolves. For that reason, this README does not advertise a historical test count as the current result.

**GitHub Actions note:** the currently published scheduled workflow is used to check/wake the hosted Streamlit application. It is not an automated test-CI workflow. Treat local test results and hosted-app availability as separate checks.

## Data provenance and limitations

The retail-trade case study uses data published by Statistics South Africa. Source files, derived datasets and analytical outputs are maintained in the repository's data and reports directories. Consult the source files and accompanying documentation for the data vintage and transformations used.

SAStatFlow is an independent portfolio project and is not affiliated with or endorsed by Statistics South Africa. Stats SA retains copyright in its products; the source is acknowledged as required by its published terms.

The catalogue and managed dataset bundles currently use local SQLite and filesystem storage. Hosted deployments should treat uploaded datasets and catalogue records as temporary until durable external storage is implemented. Do not upload confidential or sensitive datasets.

## Repository guide

- `app.py` - Streamlit application entry point.
- `docs/` - architecture, operations and acceptance documentation.
- `data/` - source and processed statistical datasets.
- `reports/` - generated retail-trade analysis outputs and visualisations.
- `tests/` - automated test suite.
- `.github/workflows/` - repository automation.

## Development status

SAStatFlow is an actively developed portfolio prototype. Analytical methods, validation rules, application structure and deployment architecture may change. Check the repository's latest commits and documentation before relying on a particular feature.

## Source acknowledgement

**Statistics South Africa (Stats SA):** [P6242.1 - Retail trade sales](https://www.statssa.gov.za/?PPN=P6242.1&SCH=74366&page_id=1854).

[Stats SA copyright and disclaimer](https://www.statssa.gov.za/?page_id=425).
