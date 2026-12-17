# PremiumIQ local workflow. Every target runs against local DuckDB unless noted.
#   make demo              defects dataset end to end (generate -> build -> evaluate)
#   make demo-clean        clean baseline end to end
#   make PROFILE=small ... smaller synthetic volume (used by CI)

# Optional local settings (never committed); see .env.example.
-include .env
export

PROFILE ?= default
VARIANT ?= defects
VENV    ?= .venv
PYTHON  ?= $(if $(wildcard $(VENV)/bin/python),$(VENV)/bin/python,python)
BIN     := $(if $(wildcard $(VENV)/bin/python),$(VENV)/bin/,)
DBT     := cd dbt_premiumiq && DBT_PROFILES_DIR=. ../$(BIN)dbt
DBT_TARGET ?= duckdb

PHONY_EXTRA := data-dictionary
.PHONY: $(PHONY_EXTRA) help install profiles generate controls inject ingest ingest-bigquery deps build \
        build-bigquery test test-python test-dbt test-integration lint format reconcile docs \
        dashboard snapshot demo demo-clean clean

help:
	@grep -E '^[a-z-]+:.*?## ' $(MAKEFILE_LIST) | awk 'BEGIN{FS=":.*?## "}{printf "  %-18s %s\n",$$1,$$2}'

install: ## Create .venv and install the package with dbt, dashboard and dev extras
	python3 -m venv $(VENV)
	$(VENV)/bin/pip install --upgrade pip
	$(VENV)/bin/pip install -e ".[dbt,dashboard,dev]"

profiles: ## Create dbt_premiumiq/profiles.yml from the example (never committed)
	@test -f dbt_premiumiq/profiles.yml || cp dbt_premiumiq/profiles.example.yml dbt_premiumiq/profiles.yml

generate: ## Generate the clean synthetic baseline (PROFILE=small|default|large)
	$(PYTHON) scripts/generate_data.py --profile $(PROFILE)

controls: ## Compute independent accounting control totals from the clean baseline
	$(PYTHON) scripts/generate_accounting_controls.py

inject: ## Create the defects dataset and its manifest
	$(PYTHON) scripts/inject_defects.py

ingest: ## Load VARIANT (clean|defects) into local DuckDB
	$(PYTHON) scripts/load_duckdb.py --variant $(VARIANT) --force

ingest-bigquery: ## Load VARIANT into BigQuery (needs GCP_PROJECT_ID, ADC, existing dataset)
	$(PYTHON) scripts/load_bigquery.py --variant $(VARIANT) --force

build: profiles ## dbt seed, run and test (full refresh) on DuckDB
	$(DBT) build --full-refresh --target $(DBT_TARGET) --exclude snap_month_end_close

build-bigquery: profiles ## dbt build on BigQuery (needs credentials and existing datasets)
	$(DBT) build --full-refresh --target bigquery --exclude snap_month_end_close

snapshot: profiles ## Record month-end close status history
	$(DBT) snapshot --target $(DBT_TARGET)

test: test-python test-dbt ## Python and dbt tests

test-python: ## Pytest unit tests (integration tests are skipped without a warehouse)
	$(BIN)pytest -q

test-dbt: profiles ## dbt unit tests and data tests
	$(DBT) test --target $(DBT_TARGET)

test-integration: ## SQL engine vs Python reference engine on the built warehouse
	$(BIN)pytest -q -m integration

lint: profiles ## ruff and sqlfluff
	$(BIN)ruff check src scripts tests dashboard
	$(BIN)ruff format --check src scripts tests dashboard
	cd dbt_premiumiq && ../$(BIN)sqlfluff lint models tests macros --processes 1

format: ## Apply ruff fixes and formatting
	$(BIN)ruff check --fix src scripts tests dashboard
	$(BIN)ruff format src scripts tests dashboard

reconcile: ## Evaluate reconciliation and defect detection for VARIANT
	$(PYTHON) scripts/evaluate_reconciliation.py --variant $(VARIANT)

data-dictionary: ## Regenerate docs/data_dictionary.md from the dbt manifest
	$(DBT) parse
	$(PYTHON) scripts/generate_data_dictionary.py

docs: profiles ## Generate and serve dbt documentation
	$(DBT) docs generate --target $(DBT_TARGET)
	$(DBT) docs serve --port 8081

dashboard: ## Run the Streamlit dashboard on the local warehouse
	$(BIN)streamlit run dashboard/app.py

demo: ## Defects dataset end to end
	$(MAKE) generate controls inject
	$(MAKE) ingest build reconcile VARIANT=defects

demo-clean: ## Clean baseline end to end
	$(MAKE) generate controls
	$(MAKE) ingest build reconcile VARIANT=clean

clean: ## Remove generated data, the local warehouse, reports and dbt artifacts
	rm -rf data/generated data/premiumiq.duckdb data/premiumiq.duckdb.wal reports \
	       dbt_premiumiq/target dbt_premiumiq/logs
