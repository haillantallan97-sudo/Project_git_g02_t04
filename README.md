# ESILV Market Monitor — G02 / T04

Final project · Python, Git and Linux (MESIFI472326)

## Objective

Build a reproducible financial dashboard comparing NVIDIA (NVDA) with the NASDAQ-100 (NDX). The application will retrieve historical market prices, calculate performance and risk measures, and present them in an interactive Dash interface with automatic refresh.

| Role | Financial instrument | Internal ticker | Yahoo Finance | Bloomberg |
|---|---|---|---|---|
| Instrument | NVIDIA | NVDA | NVDA | NVDA US Equity |
| Benchmark | NASDAQ-100 | NDX | ^NDX | NDX Index |

The Bloomberg mapping is intended for use when an authorized Bloomberg connection is available. The project must never present demo or cached data as live market data.

## Team and responsibilities

| Member | GitHub | Responsibility | Feature branch | Reviewer |
|---|---|---|---|---|
| Wijdane Garab | @wijdanegarab | Data acquisition, providers, cache, validation | feature/data-provider | Louis |
| Louis Alexandre Villard | @villardlouisalexandre-dot | Financial analytics, formulas and unit tests | feature/financial-analytics | Allan |
| Allan Haillant | @haillantallan97-sudo | Dash interface, charts, interactive controls | feature/dashboard | Wijdane |
| Dorian Payet | @dppersoff-bot | Linux, CI, deployment, integration and release | feature/deployment | Louis |

## Architecture

    market_monitor/
      __init__.py
      contracts.py             # Shared data / analytics contracts
      demo.py                  # Explicitly synthetic offline fixture loader
      providers/               # Wijdane: service.py and data adapters
      analytics.py             # Louis: performance and risk calculations
      app.py                   # Allan: Dash app and callbacks
    data/demo/prices.csv       # Deterministic synthetic test data only
    docs/INTERFACES.md         # Shared interface specification
    tests/                    # Tests by module
    scripts/run.sh             # Dorian: installation and launch on Linux
    scripts/smoke_test.py      # Dorian: check of a running dashboard
    deploy/                    # Dorian: systemd service and installer
    .github/workflows/ci.yml   # Dorian: tests, launch and deployment checks
    constraints.txt            # Exact versions of every dependency
    requirements.txt

Read [docs/INTERFACES.md](docs/INTERFACES.md) before implementing a module. The fixture loader and shared contracts allow all members to develop separately before integration.

## Quick start

Linux, Python 3.11 or later:

    git clone https://github.com/haillantallan97-sudo/Project_git_g02_t04.git
    cd Project_git_g02_t04
    bash scripts/run.sh

Then open http://127.0.0.1:8050. The script creates `.venv`, installs the pinned dependencies and starts the server. To start offline with the synthetic data, use `MM_PROVIDER=demo bash scripts/run.sh`.

| Command | Role |
|---|---|
| `bash scripts/run.sh --test` | install, then run all the tests |
| `bash scripts/run.sh --dev` | Dash development server |
| `sudo bash deploy/install.sh` | deploy as a systemd service |

Settings, deployment and CI are described in [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md).

## Team workflow

1. Keep main as the shared, validated baseline; create your assigned feature branch from the latest main.
2. Keep commits focused and understandable. Use the shared contract rather than duplicating another module.
3. Run relevant tests before opening a PR. Explain changes, assumptions, tests and remaining limitations in the PR.
4. Request the assigned review. Merge after actual review and successful checks; don't merge your own unreviewed PR.
5. Keep main protected and avoid force pushes or deletion of shared branches.
6. Finalize by testing the clean Linux run, checking CI and preparing the v1.0.0 release after collective validation.

The project is assessed on execution (25%), data layer (20%), Git practice (20%), analytics (15%), application and UX (10%), and demonstration/defence (10%). The project itself represents 30% of the module grade.

## Data policy

Use only authorized market data sources. Never commit credentials, private tokens, API keys or personal data. The bundled CSV is synthetic, intended solely for offline testing, and must be clearly labelled if shown in the UI.
