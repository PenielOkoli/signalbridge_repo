# SignalBridge AI V2 · Local setup

Phase 0 provides a read-only FastAPI dashboard on Windows. The app starts offline, with synthetic capital and no worker. No Node server, database, Telegram account, exchange credential, AI key or environment file is needed.

## Install once in Windows Git Bash

Use a fresh Git Bash terminal and CPython 3.11 with pip and venv. This checkout was verified with Python 3.11.9. The first installation downloads packages from PyPI. Running the app and tests requires only local loopback.

```bash
cd "/c/Dev/Business idea project/v2"
git branch --show-current
python -I --version
python -I -m venv .venv
.venv/Scripts/python.exe -I -m pip --isolated install --disable-pip-version-check --no-input --only-binary=:all: -r requirements.txt
.venv/Scripts/python.exe -I -m pip --isolated check
```

Expected branch is `feature/signalbridge-ai-v2`. The new environment is `v2/.venv`. Using the explicit executable avoids activating or modifying the root V1 environment. If the environment is already installed, start directly.

## Start V2

```bash
cd "/c/Dev/Business idea project/v2"
.venv/Scripts/python.exe -B -m signalbridge_v2
```

Open [the local dashboard](http://127.0.0.1:8020/). Expect a healthy API, **Paper only**, $100.00 starting capital, two offline exchanges and a disabled AI budget of $0.00. Press **Ctrl+C** in that terminal to stop. The refresh link makes a new local GET request.

Use only this launcher for the contained runtime. The root `main.py`, `api_server.py`, existing Next.js app and historical replay CLI are V1. Starting V1 can resume legacy activity. An external ASGI runner also skips the V2 launcher's process guard.

## Verify from a second Git Bash terminal

```bash
curl --noproxy '*' -fsS http://127.0.0.1:8020/health
curl --noproxy '*' -fsS http://127.0.0.1:8020/status
```

The health response describes the local API only. Status reports decimal strings in USD and percentage points. It cannot return credentials, positions or market quotes.

## Run the V2 tests

The test suite launches its own temporary servers. It needs no running instance or existing state.

```bash
cd "/c/Dev/Business idea project/v2"
.venv/Scripts/python.exe -I -B -m unittest discover -s tests -v
```

The tests use synthetic V1 artifacts in temporary directories and an environment allowlist. They do not import the root test suite. Keep the working directory at `v2` throughout.

## Local options and troubleshooting

- If port 8020 is busy, run `.venv/Scripts/python.exe -B -m signalbridge_v2 --port 8021` and visit `http://127.0.0.1:8021/`. Only the port can change. No public host binding is accepted.
- The only supported V2 environment setting is `SIGNALBRIDGE_V2_PAPER_CAPITAL_USD`. For one run, use `SIGNALBRIDGE_V2_PAPER_CAPITAL_USD=125.50 .venv/Scripts/python.exe -B -m signalbridge_v2`. Use positive decimal text with at most 12 integer digits and two fractional digits. No commas or scientific notation.
- Unsupported names under `SIGNALBRIDGE_V2_` cause startup refusal. Use a clean terminal without extra V2 settings. Do not copy V1 configuration, source environment files or paste any keys into V2.
- V2 reserves an empty, ignored `v2/.state/` on startup. If it is a link, contains files or is unavailable, startup stops. Preserve any unexpected files and investigate their origin. Do not point V2 at V1 workspaces.
- This is a local development app with no user login. Do not publish it, expose it through a tunnel or add a reverse proxy.

See [architecture](V2_ARCHITECTURE.md) for the containment boundary and [verification report](PHASE_0_REPORT.md) for observed results.
