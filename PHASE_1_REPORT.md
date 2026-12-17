# Phase 1 report · Identity, persistent storage and application security

**17 December 2026 · `feature/signalbridge-ai-v2` · baseline `8276308` · version `2.0.0-phase.1`**

Phase 1 was implemented and verified locally. The V2 database is migrated. The owner has intentionally been left unregistered. No actual owner code, session, password or backup was created during verification of the working installation. All account and restoration tests used disposable installations and synthetic fixtures.

## Start here

In a private Windows Git Bash terminal, use the installed environment.

```bash
cd "/c/Dev/Business idea project/v2"
.venv/Scripts/python.exe -B -m signalbridge_v2 bootstrap
.venv/Scripts/python.exe -B -m signalbridge_v2 --port 8021
```

Open [owner setup](http://127.0.0.1:8021/setup). Use the code within ten minutes. Do not share it. After registration, only the last command is needed from the V2 directory. Port 8020 was occupied during verification, so 8021 is used here without changing the launcher default.

See [Windows installation and tests](V2_SETUP.md), [architecture](V2_ARCHITECTURE.md) and [database operations](V2_DATABASE.md).

## Implementation inventory

| Files under `v2/` | Work |
|---|---|
| `requirements.txt`, `signalbridge_v2/__init__.py`, `signalbridge_v2/__main__.py` | Pinned runtime dependencies, version update, migration, bootstrap, recovery and maintenance commands. |
| `signalbridge_v2/config.py`, new `storage.py` and `backups.py` | Decimal validation, fixed policy settings, independent SQLite store, migrations, transactions, activity events and restricted logical snapshots. |
| New `signalbridge_v2/identity.py`, updated `app.py` | Argon2id, expiring local codes, persistent throttling, revocable sessions, owner checks, CSRF, strict form handling and protected routes. |
| `signalbridge_v2/dashboard.py`, `dashboard.html`, `dashboard.css`, new `forms.js` | Autoescaped server views, session controls, recovery, preferences, backup inventory, WAT activity history, system light/dark themes and submit feedback. |
| `tests/test_containment.py`, new `tests/test_identity.py` | Retained the 12 containment checks and added 14 Phase 1 tests. |

Updated root `V2_SETUP.md` and `V2_ARCHITECTURE.md`. Created `V2_DATABASE.md` and this report. The existing V2 ignore rules already exclude runtime data. No changes to V1, the original audit or the Phase 0 report were required.

## Verification evidence

| Check | Result |
|---|---|
| Windows Git Bash V2 suite | **26 passed, 0 failures, 0 errors, 0 skips** in 56.810 seconds with CPython 3.11.9. |
| Isolated V1 regression suite | **16 passed, 0 skips** under Python 3.14.2 using temporary Python source copies, synthetic signing material, a scrubbed environment and blocked external connections, name resolution and subprocesses. |
| Pinned dependencies | Installation and pip dependency check passed in the separate V2 environment. |
| Storage | Fresh and repeat migration, upgrade from revision 1, rejected unknown versions and foreign databases, enforced foreign keys, transaction rollback, hard-link rejection and restart persistence passed. Git confirmed database and backup paths are ignored. |
| Owner and sessions | Duplicate and concurrent setup, replaced and expired codes, recovery, session expiration, inactivity, individual revocation, logout, anonymous access, invalid credentials and rate limits across restarts passed. |
| Integrity and privacy | Foreign and null origins, mismatched or missing CSRF, hidden configuration changes, decimal precision, invalid inputs, secret canaries, changed-field audit entries and immutable policy checks passed. |
| Backup and restore | Dashboard and CLI snapshots, traversal refusal, modified checksum, mismatched owner, same-owner password preservation, new-database recovery and session invalidation passed. |
| Containment | The monitored CLI continued to reject legacy runtime imports, credential and session reads, outbound activity and subprocesses. A negative control confirms even swallowed network attempts are recorded. Authenticated dashboard refresh and restart still require zero exchange, AI or Telegram access. |
| Browser | A disposable Edge profile submitted the native login and settings forms on loopback. A separate authenticated read verified the saved capital. Inspected returned HTML and CSS at phone and tablet widths from 320 to 720px with synthetic data. No physical-device or assistive-technology audit was performed. |
| Working installation | Git Bash migration succeeded. The default port was busy. On port 8021, health returned `healthy` and the Phase 1 version. The first-run page returned HTTP 200. The verification server was stopped and the existing listener was left alone. |

### Problems discovered during verification

- The first Argon2 library triggered Windows platform detection through a subprocess. The containment monitor rejected it. V2 now uses cryptography's Argon2id implementation. The unused trial packages were removed. The offline guard was not relaxed.
- Edge rejected an otherwise valid same-origin form because the original referrer policy suppressed the expected origin. Switching the policy to same-origin fixed native form submission. The application continues to reject missing, null and cross-origin submissions.
- The hard-link test initially referenced a helper on another test class. It now verifies rejection against a valid migrated database with a second hard link. The full suite passed after correction.

## Operating limits

- This is a single-owner application for a trusted local computer. Local recovery relies on control of the Windows account and data directory. Local HTTP does not provide TLS or port-isolated cookies. The audit hook is an application safeguard, not an OS firewall.
- SQLite files and logical JSON snapshots are unencrypted. Snapshots deliberately omit credentials, active sessions and temporary security state. A SHA-256 filename checksum detects accidental changes but does not sign the backup. The working filesystem and backup source must be trusted.
- Audit history is local and mutable by someone with filesystem access. There is no automatic retention or backup schedule. Snapshots are limited to 32 MiB. Transactions serialize writes and use the last valid preference submission.
- Financial limits are stored and validated only. All execution, including simulated orders, remains disabled. There are no market feeds, trading adapters, hosted AI calls, Telegram, Google OAuth or Phase 2 features.

No commit, push or deployment was performed.
