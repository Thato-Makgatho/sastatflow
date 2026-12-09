# SAStatFlow

## Live Application

Try SAStatFlow: [Open the live application](https://thatomakgatho-sastatflow.streamlit.app/)


**An independent statistical data processing and analysis platform prototype.**

SAStatFlow is an actively developed Python and Streamlit application for importing, validating, processing, organising and analysing statistical datasets.

## Current case study

Statistics South Africa: P6242.1 – Retail Trade Sales (New time series), from January 2002.

The project explores historical retail-trade trends, sector performance, data quality, growth rates, robustness analysis and statistical visualisation.

## Main capabilities

- Import CSV and Excel statistical datasets.
- Validate metadata and inspect data quality.
- Identify missing values, duplicates and potential data issues.
- Standardise and process statistical datasets.
- Maintain a SQLite-based dataset catalogue.
- Manage versioned dataset bundles and verify file integrity.
- Explore retail-trade time series and sector performance.
- Generate analytical reports and visualisations.

## Technology

- Python, Pandas and NumPy
- Streamlit
- Plotly and Matplotlib
- SQLite
- OpenPyXL and XlsxWriter
- Pydantic
- Pytest

## Run locally

Install dependencies:

    python -m venv .venv
    pip install -r requirements.txt

On Windows, activate the environment:

    .venv\Scripts\Activate.ps1

Launch the application:

    streamlit run app.py

## Testing

The local test suite recorded 173 passing tests on 9 December 2026.

Run tests using:

    python -m pytest -q

## Deployment and storage

The application is designed for deployment using Streamlit Community Cloud, with app.py as its entry point.

The catalogue and managed dataset bundles currently use local SQLite and filesystem storage. Hosted deployments should treat uploaded datasets and catalogue records as temporary until durable external storage is implemented.

Do not upload confidential or sensitive datasets.

## Data provenance

The current retail-trade case study uses data published by Statistics South Africa. Source files and derived analytical datasets are maintained in the project data directory.

SAStatFlow is an independent portfolio project and is not affiliated with or endorsed by Statistics South Africa.

## Development status

SAStatFlow is actively being developed. Features, analytical methods, validation rules and deployment architecture will continue to evolve.

## Acknowledgement and copyright

The source statistical data is published by Statistics South Africa (Stats SA).

Source: [Stats SA, P6242.1 - Retail trade sales, September 2026](https://www.statssa.gov.za/?PPN=P6242.1&SCH=74366&page_id=1854).

Copyright: [Stats SA copyright and disclaimer](https://www.statssa.gov.za/?page_id=425).

Stats SA retains copyright in its products. Stats SA is acknowledged as the source of the basic data. The processing workflows, derived analytical outputs and interpretations in this project are the author's independent work.

SAStatFlow is not affiliated with or endorsed by Statistics South Africa.
