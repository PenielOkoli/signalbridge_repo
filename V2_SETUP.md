# SignalBridge AI V2 · Windows setup

Phase 3 runs locally on Windows with SQLite and one owner. The dashboard and independent scanner stay offline. A separate optional process can read public markets. Trading, simulated orders, testnet, hosted AI, Telegram and OAuth remain disabled. Use the V2 launcher only. The repository root contains a separate V1 app that can resume legacy workers.

## Upgrading from Phase 2

Stop the older dashboard and collector with Ctrl+C before restarting either one. Older binaries cannot use market schema 3. Keep the existing owner account, .state and .market directories. No new dependency or bootstrap is required. The first market-store open upgrades the existing cache in place. Research storage initializes on the first scanner run. The migrate command handles the owner schema.

Use three Windows Git Bash terminals for continuous discovery. The dashboard, public collector and local scanner each have independent lifetimes. Stop each with Ctrl+C. The public collector is optional for offline review. Fresh observations require a running collector.

**Terminal 1 · Local dashboard**

```bash
cd "/c/Dev/Business idea project/v2"
.venv/Scripts/python.exe -B -m signalbridge_v2 migrate
.venv/Scripts/python.exe -B -m signalbridge_v2 --port 8021
```

**Terminal 2 · Optional public collector**

```bash
cd "/c/Dev/Business idea project/v2"
.venv/Scripts/python.exe -B -m signalbridge_v2.collector --public
```

**Terminal 3 · Offline discovery**

```bash
cd "/c/Dev/Business idea project/v2"
.venv/Scripts/python.exe -B -m signalbridge_v2.scanner --interval 60 --limit 60
```

Open [Discovery](http://127.0.0.1:8021/discovery) and sign in. Start with Shortlist and review the coverage counts. Active can be empty. Select any symbol to inspect supporting evidence and missing inputs. History contains frozen reports, rejected observations, baseline samples and subsequent raw returns. Market history is requested through leases and may take several cycles. Keep the collector candle window at 60 or more. OI changes and spread improvements need a prior sample at least 15 minutes earlier.

For a single scan stop the continuous scanner first. The command uses local observations only. It persists the result and detail requests, which expire after 15 minutes.

```bash
cd "/c/Dev/Business idea project/v2"
.venv/Scripts/python.exe -B -m signalbridge_v2.scanner --once
```

Run the offline automated tests and separate disposable benchmark from Git Bash.

```bash
cd "/c/Dev/Business idea project/v2"
.venv/Scripts/python.exe -I -B -m unittest discover -s tests -v
.venv/Scripts/python.exe -B tests/benchmark_scanner.py
```

See [scanner options](SCANNER_SPEC.md), [score interpretation](DISCOVERY_SCORING.md) and [outcome rules](RESEARCH_EVALUATION.md).

## First installation

Use Windows Git Bash and CPython 3.11. The commands below use the checkout on this computer. The isolated environment does not require activation. The first installation downloads pinned packages from PyPI.

```bash
cd "/c/Dev/Business idea project/v2"
git branch --show-current
python -I --version
python -I -m venv .venv
.venv/Scripts/python.exe -I -m pip --isolated install --disable-pip-version-check --no-input --only-binary=:all: -r requirements.txt
.venv/Scripts/python.exe -I -m pip --isolated check
.venv/Scripts/python.exe -B -m signalbridge_v2 migrate
```

Expected branch is `feature/signalbridge-ai-v2`. If upgrading an installed Phase 0 environment, skip the venv creation step and run the install, check and migrate commands. No root Python environment, Node server, external database or environment file is needed.

## Create your owner account

Use a private terminal. Run this once when ready to choose a password. The first command after changing directory prints a temporary code. The second starts the server.

```bash
cd "/c/Dev/Business idea project/v2"
.venv/Scripts/python.exe -B -m signalbridge_v2 bootstrap
.venv/Scripts/python.exe -B -m signalbridge_v2 --port 8021
```

1. Visit [owner setup](http://127.0.0.1:8021/setup) and enter the local code within ten minutes. Never share the code, paste it into chat, store it in a script or pass it as a command argument.
2. Choose a unique passphrase of 15–256 characters and confirm it. Setup signs you in. Keep the terminal private until you stop the server.
3. If the code expires, run the bootstrap command again in another terminal from the same folder. Only the newest code is valid. Bootstrap becomes unavailable once the owner exists.

No username is needed. The installation has exactly one owner. Anyone able to run the recovery command against your database can reset the account. Protect your Windows user account, this folder and backups accordingly.

## Normal startup

```bash
cd "/c/Dev/Business idea project/v2"
.venv/Scripts/python.exe -B -m signalbridge_v2 --port 8021
```

Open [the dashboard](http://127.0.0.1:8021/). Use the same host and port throughout sign-in. **Ctrl+C** stops the server. The launcher defaults to 8020, which was occupied during verification. These commands use 8021 explicitly. If necessary change the port in both the command and the browser. No public bind option exists. Do not tunnel, deploy, proxy, share, or start the factory using another runner. Local HTTP relies on a trusted computer and browser.

- **Overview** shows synthetic capital, cached feed health, zero AI spending and experimental limits. No orders or risk rules execute.
- **Markets** defaults to USDT perpetuals. Select Spot for secondary coverage. Apply filters, sort with column headings or choose a ranking. Select a pair to request history, then choose a timeframe. Hover or tap for OHLCV, use +/− to zoom and the arrow keys to inspect older candles.
- **Watchlist** keeps hourly collection active for saved pairs. **Exchange comparison** needs both venues' completed hourly candles for aligned 24-hour returns. **Data quality** shows freshness, gaps in field coverage and source errors.
- **Settings** saves eight financial preferences. Use decimal points without currency or percent signs. The page describes the accepted ranges.
- **Security** shows active sessions, lets you end another session, and links to recovery. Sign out ends the current session. Sessions expire after 30 minutes idle or 12 hours total.
- **Activity** shows the most recent 200 recorded events in WAT.
- **Backups** creates and lists local snapshots. See [database recovery](V2_DATABASE.md) before restoring.

The theme follows the operating system. Forms work without JavaScript. Refresh an old form after a restart or change of session. Five failed attempts in five minutes temporarily block that action. Waiting for the window to clear works across restarts.

## Recover a forgotten password

With the server running, open a second private Git Bash terminal.

```bash
cd "/c/Dev/Business idea project/v2"
.venv/Scripts/python.exe -B -m signalbridge_v2 recover
```

Open [local recovery](http://127.0.0.1:8021/recover). Enter the new single-use code and a new password twice within ten minutes. Completing recovery ends all sessions. Sign in again. No code is issued over HTTP or email. If you no longer control the Windows account or database, regain legitimate local access first.

## Verify and test

From a second terminal while V2 runs, confirm the API responds. The unauthenticated status check should return HTTP 401.

```bash
curl --noproxy '*' -fsS http://127.0.0.1:8021/health
curl --noproxy '*' -i http://127.0.0.1:8021/status
```

Run the suite in Git Bash. It starts its own temporary servers and never needs your owner password or real application data.

```bash
cd "/c/Dev/Business idea project/v2"
.venv/Scripts/python.exe -I -B -m unittest discover -s tests -v
```

## Optional public collector

For an existing Phase 1 installation keep your owner database and virtual environment. There are no new dependencies. Run the existing migration and start the dashboard in Windows Git Bash.

```bash
cd "/c/Dev/Business idea project/v2"
.venv/Scripts/python.exe -B -m signalbridge_v2 migrate
.venv/Scripts/python.exe -B -m signalbridge_v2 --port 8021
```

Sign in at [Markets](http://127.0.0.1:8021/markets). The separate market schema initializes automatically. With no collector running, the dashboard can browse saved data and manage the watchlist offline. Empty feeds stay empty. To enable free public collection, leave the dashboard running and open a second Git Bash terminal.

```bash
cd "/c/Dev/Business idea project/v2"
.venv/Scripts/python.exe -B -m signalbridge_v2.collector --public
```

No key, sign-in, environment file, proxy or account is needed by the collector. Allow time for the first catalogs and tickers. The market pages refresh locally every 20 seconds with JavaScript. Reload manually without JavaScript. Use Ctrl+C to stop each process separately. Stopping the dashboard leaves an independently started collector running.

For a separate live connectivity check, stop the continuous collector first. The following explicitly enabled command uses temporary market storage and prints operation status. It exercises all four catalogs, tickers, six BTC timeframes per feed, four BTC books and the MEXC perpetual funding schedule. A failed or skipped operation returns a nonzero process status.

```bash
cd "/c/Dev/Business idea project/v2"
.venv/Scripts/python.exe -B -m signalbridge_v2.collector --public --smoke
```

To populate the local cache just once instead, use the following alternative. The same storage flags work for continuous collection.

```bash
cd "/c/Dev/Business idea project/v2"
.venv/Scripts/python.exe -B -m signalbridge_v2.collector --public --once --hours 12 --candles 300 --mib 512
```

See [market operation and containment](MARKET_DATA_SPEC.md). Public requests require direct HTTPS access. Check service availability and local clock if readings are stale. Respect regional restrictions and rate limits. Avoid changing hosts or disabling TLS verification.

## Troubleshooting

- Only `SIGNALBRIDGE_V2_PAPER_CAPITAL_USD` is accepted under the V2 prefix. It seeds a **new** preferences row only. Change saved values through Settings. Use a clean terminal without V1 environment scripts.
- A database, path or schema refusal is intentional. Preserve unexpected files. Do not move V1 artifacts into V2 or bypass storage checks. Review [V2_DATABASE.md](V2_DATABASE.md).
- If the owner already exists, sign in or use local recovery. Do not delete the database to regain access.

See [architecture](V2_ARCHITECTURE.md) and [the verification report](PHASE_3_REPORT.md).
