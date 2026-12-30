# Linux, CI and deployment

How to install, run, test and deploy Market Monitor. Tested on Ubuntu 24.04.

## Requirements

- Linux with Bash and Python 3.11 or later
- on Ubuntu / Debian: `sudo apt install git python3 python3-venv`
- internet access to install the dependencies, then for Yahoo Finance prices (not for the demo mode)

No password or API key is needed.

## Run

```bash
bash scripts/run.sh              # production server (gunicorn), http://127.0.0.1:8050
bash scripts/run.sh --dev        # Dash development server
bash scripts/run.sh --install    # install only
bash scripts/run.sh --test       # install, then run the tests
```

The script checks the settings and the Python version, creates `.venv`, installs the dependencies if
`requirements.txt` or `constraints.txt` changed, then starts the server. Ctrl+C stops it.

| Variable | Default | Role |
|---|---|---|
| `MM_HOST` / `MM_PORT` | `127.0.0.1` / `8050` | address of the server |
| `MM_PROVIDER` | `auto` | source selected at page load: `auto`, `yahoo`, `bloomberg` or `demo` |
| `MM_THREADS` | `4` | requests served at the same time (gunicorn) |
| `PYTHON` | `python3` | interpreter used to create `.venv` |

Example: `MM_PORT=9000 MM_PROVIDER=demo bash scripts/run.sh`. The cache and Bloomberg variables are
described in [DATA.md](DATA.md).

## Dependencies

- `requirements.txt`: the packages used by the project, with the accepted versions.
- `constraints.txt`: the exact version of every package, indirect ones included. Two installations at
  different dates therefore give the same versions.

To update, regenerate `constraints.txt` with the command written at the top of the file, then run the tests.

## Check a running dashboard

```bash
python3 scripts/smoke_test.py http://127.0.0.1:8050
```

The smoke test loads the page and runs the two main callbacks with the demo data. It shows that the server,
the data layer, the analytics and the charts work together. It does not test Yahoo Finance.

## Deploy as a service

```bash
sudo bash deploy/install.sh
python3 /opt/market-monitor/scripts/smoke_test.py
```

The installer creates a `market-monitor` account without login, copies the last commit to
`/opt/market-monitor`, installs the dependencies and starts a systemd service. The service starts at boot
and restarts after a crash.

| Action | Command |
|---|---|
| State | `systemctl status market-monitor` |
| Log | `sudo journalctl -u market-monitor -f` |
| Settings | `sudo nano /etc/market-monitor.env`, then `sudo systemctl restart market-monitor` |
| Update | `git pull`, then `sudo bash deploy/install.sh` |
| Return to a version | `git checkout v1.0.0`, then `sudo bash deploy/install.sh` |
| Remove | `sudo systemctl disable --now market-monitor` |

By default the dashboard is only reachable from the server itself. To open it from another computer, use an
SSH tunnel: `ssh -L 8050:127.0.0.1:8050 user@server`, then http://127.0.0.1:8050. The dashboard has no login
and no HTTPS: do not expose it directly on the internet.

## Continuous integration

`.github/workflows/ci.yml` runs on every pull request and every update of `main`.

| Check | What it proves |
|---|---|
| `Tests (Python 3.11)` and `Tests (Python 3.13)` | all the tests pass with the network cut, so without Yahoo Finance or Bloomberg |
| `Clean launch` | `bash scripts/run.sh` works on a new machine and the dashboard answers |
| `Deployment (systemd)` | installation, update and restart after a crash work on a real systemd |

The deployment check runs on a temporary GitHub machine, deleted afterwards: it is not a public website.

## Protection of `main`

To be set by the owner of the repository in Settings > Rules > Rulesets, for the default branch:

- require a pull request with 1 approval, and dismiss old approvals after a new commit
- require the four checks above
- block force pushes and deletion

## Choices

- **gunicorn** in production: the Dash server is made for development only.
- **One worker, four threads**: the lock that prevents parallel downloads in `app.py` only works inside one
  process.
- **systemd** rather than Docker: it is already present on Ubuntu and enough for one Python application.

## Release

After the approval of the whole team, from an up-to-date `main` with a green CI:

```bash
git tag -a v1.0.0 -m "Market Monitor v1.0.0"
git push origin v1.0.0
```
