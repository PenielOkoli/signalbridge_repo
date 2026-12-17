# Phase 0 report · SignalBridge AI V2 containment

**17 December 2026 · `feature/signalbridge-ai-v2` · version `2.0.0-phase.0`**

**Result — implemented and verified locally.** The dedicated Windows launcher serves a paper-only dashboard without starting V1, reading its runtime data or contacting any exchange or hosted AI provider. V1 remains capable of its original behavior if started separately. Use the [V2 setup guide](V2_SETUP.md) and [architecture reference](V2_ARCHITECTURE.md).

## Files created

| Location | Purpose |
|---|---|
| `v2/.gitignore`, `v2/requirements.txt` | Isolate generated state and pin the small Python environment. |
| `v2/signalbridge_v2/__init__.py`, `__main__.py` | Version and dedicated Windows-compatible launcher. |
| `v2/signalbridge_v2/config.py`, `offline.py` | Decimal settings, storage checks and outbound guard. |
| `v2/signalbridge_v2/app.py`, `ports.py` | FastAPI factory, four read-only routes and nine minimal interfaces. |
| `v2/signalbridge_v2/dashboard.py`, `dashboard.html`, `dashboard.css` | Local responsive dashboard and illustrative dollar calculations. |
| `v2/tests/test_containment.py` | Isolated CLI integration tests, synthetic legacy fixtures and forbidden-access monitor. |
| `V2_SETUP.md`, `V2_ARCHITECTURE.md`, `PHASE_0_REPORT.md` | Run instructions, design and verification evidence. |

**Existing files modified — none.** The pre-existing untracked `REPOSITORY_AUDIT.md` was preserved. Local installation created an ignored `v2/.venv/` and startup reserved the ignored empty `v2/.state/`. No V1 source, credentials, session artifacts or dependency files were modified. No deployment, commit or push was performed.

## Verification

| Check | Observed result |
|---|---|
| Windows isolation | Separate CPython 3.11.9 environment. Installed pinned dependencies and checked them with pip. No broken requirements. |
| V2 automated tests | **12 passed, 0 failures, 0 errors, 0 skipped** via Windows Git Bash. The initial nine tests also failed before the dedicated package was created. |
| V1 regression suite | **16 passed, 0 skipped** under the pre-existing Python 3.14.2 environment. Used temporary copies of the root Python sources and tests, a clean application environment, ephemeral signing material and a guard against remote connections, DNS and subprocesses. No production V1 instance was launched. |
| Startup and shutdown | Started V2 from Git Bash at `http://127.0.0.1:8020/`. A local health request returned healthy and version `2.0.0-phase.0`. Stopped the server after inspection. |
| Dashboard | Inspected the live page in headless Edge at 1440px and the returned HTML and CSS in temporary local frames at 320, 375 and 768px. Health, capital, limits, exchange and AI states and footer were readable at these sizes. No device or screen-reader testing was performed. |
| Preservation | Checked branch, status and tracked diffs against the starting commit `46e8bda45eb070238b6006d0b83cac04eef1ee5b`. The only intended new source and documentation are listed above. |

### What the 12 V2 tests cover

- Boot and restart with synthetic mainnet settings, saved run intent, dummy provider keys, fake sessions, environment files, user data and a legacy workspace. The test harness rejects monitored imports and reads and verifies the original fixtures byte-for-byte. Only the empty V2 state directory is created.
- Repeat real loopback HTTP requests to the dashboard, stylesheet and status endpoint. Check security headers, invalid host refusal, route absence and rejection of writes. Check that a public bind cannot be requested.
- Verify status and defaults, cent-preserving capital overrides, half-cent rounding, invalid monetary inputs, unsupported V2 settings and refusal to adopt pre-existing state.
- Verify the launcher guard is installed before the listener binds. Simulate forbidden audit events without sending packets. An independent negative control confirms that a swallowed DNS attempt leaves a failing monitor record. No forbidden access was recorded during normal tested flows.

The tests use a temporary installation and allow loopback for Windows asyncio and HTTP verification. The only network needed for setup was package installation. No trading, testnet, private account, public market, Telegram or paid AI call was made. These checks establish behavior for the tested Python paths. They are not an operating-system sandbox or a dependency security audit.

## Limits and next steps

The status app is local and unauthenticated. Capital resets on startup. Venue and AI states are fixed indicators. Risk values are configured only. No data ingestion, market scanning, inference, paper fills, portfolio ledger, persistent decisions, backtesting, alerts or manual approvals are implemented. Existing V1 findings in [the audit](REPOSITORY_AUDIT.md) remain unresolved.

**Recommended Phase 1 work — not started**

1. Establish an owner identity and workspace authorization boundary with revocable sessions. Test denied cross-workspace reads and writes.
2. Resolve the membership foreign-key ambiguity and reconcile the password and Google principal models before reusing ORM code. Keep OAuth disabled until redirect and cookie tests pass.
3. Establish separate V2 storage migrations, backup and restore tests using disposable data. Avoid the V1 metadata-wide downgrade.
4. Add safe validation errors, logging canaries, dependency checks and continuous containment tests. Keep external access and execution disabled as identity and storage are introduced.
