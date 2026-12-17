# SignalBridge AI V2 · Database and recovery

## Local layout and migrations

The database lives at `v2/.state/signalbridge.sqlite3`. SQLite may create a transient `-journal` file. Logical snapshots live under `v2/.state/backups/`. The whole state directory and the V2 virtual environment are ignored by Git. No copy of V1 configuration, session files, keys, database URLs or resume flags is required.

Protect the folder using Windows account permissions and disk encryption. The app does not configure Windows ACLs or encrypt the database or snapshot files. Keep another copy of trusted snapshots on protected storage separate from this disk. Git ignore is not a backup or a security boundary.

Run the following from Windows Git Bash after [installation](V2_SETUP.md).

```bash
cd "/c/Dev/Business idea project/v2"
.venv/Scripts/python.exe -B -m signalbridge_v2 migrate
```

Startup and maintenance commands also migrate automatically. Each database has application marker `0x53425632` and a SQLite `user_version`. The migration sequence in `storage.py` executes statements individually inside one explicit transaction. A fresh database applies revisions 1 and 2. Subsequent runs apply only newer revisions. Data with an unexpected marker, an unrecognized version, or a non-empty foreign schema is refused.

| Revision | Structure | Purpose |
|---|---|---|
| 1 | `owner` | One row with ID 1, random installation identity, Argon2id hash and creation time. A restored identity may temporarily lack a hash until recovery. |
| 1 | `sessions` | Foreign key to the owner, unique token digest, numeric management ID and creation, activity and expiry times. |
| 1 | `tickets`, `failures` | Expiring code digests and recent failed attempts. No raw authentication material. |
| 1 | `activity` | Random event IDs, UTC epoch seconds and allowlisted event descriptions. Time index supports recent-history reads. |
| 2 | `preferences` | One record with eight decimal text fields and fixed currency, display timezone, paper mode and AI-disabled constraints. |

Every connection enables foreign keys and secure deletion and disables trusted schema. The store uses `BEGIN IMMEDIATE`, commit on success and rollback on exceptions. Authorization, changes and successful activity entries share a transaction. Expected authentication refusals commit their counters. SQLite serializes writes, including owner creation and one-time code consumption. Startup runs database and foreign-key checks. There is no destructive downgrade command.

### Money and risk

Starting capital uses positive USD text with up to 12 integer digits and two cents digits. Rates are stored in percentage points with up to four fractional digits. Calculations convert strings to Python Decimal. Dollar illustrations round half up to cents. Missing, duplicate, unexpected, malformed, non-finite and inconsistent values are rejected. All eight fields must pass together.

The paper account does not hold money or positions. There is no trading ledger. The current store persists preferences, identity, sessions and security history only.

## Create a backup

Use **Backups → Create backup** while signed in, or use the local CLI after owner setup.

```bash
cd "/c/Dev/Business idea project/v2"
.venv/Scripts/python.exe -B -m signalbridge_v2 backup
ls -1 .state/backups/
```

The command prints the generated filename. Each versioned JSON snapshot includes the owner identifier and creation time, validated financial preferences, and the complete activity history at the time of capture. Fixed policy settings are reconstructed from the schema. Password hashes, raw passwords, sessions, one-time codes, CSRF material and throttle counters are excluded. This is a logical data backup, not a byte-for-byte SQLite image.

A write transaction provides a consistent source view. The writer flushes a temporary file before replacing the final destination in the same directory. SQLite and filesystem commits are separate. A crash may leave a temporary file or an unrecorded snapshot. The inventory ignores temporary files. No automatic pruning is performed. Snapshot size is limited to 32 MiB.

## Restore a backup

1. Stop the server with Ctrl+C. If the current database works, make a precautionary snapshot. Identify the desired filename from the protected Backups page or the directory listing.
2. If restoring from a separate disk, copy only the trusted, originally named JSON file into the V2 backup folder. For a fresh installation run migrations first. Never copy a V1 database or session.
3. Use Git Bash below. Paste **only the filename**, without a folder, at the prompt. The Backups page also supplies the exact command for each stored file.

```bash
cd "/c/Dev/Business idea project/v2"
mkdir -p .state/backups
ls -1 .state/backups/
read -r -p "Backup filename only > " snapshot
.venv/Scripts/python.exe -B -m signalbridge_v2 restore "$snapshot"
```

Only a basename in the form `sbv2-<10 digit epoch>-<64 lowercase SHA-256 hex digits>.json` is accepted. The CLI checks directory and file types, rejects links, verifies the digest, bounds the size, validates the exact document structure, preference ranges and allowed events, then applies changes transactionally. The digest detects corruption. It cannot authenticate an attacker-controlled file and filename. Restore only trusted snapshots.

- **Same owner** — restore financial settings, merge history by event ID, preserve the current password hash, discard all sessions and unused tickets, and append a restore event. Recent login failures remain subject to throttling.
- **Empty database** — restore identity and data with sign-in disabled. Run the local recovery command below and choose a fresh password at [recovery](http://127.0.0.1:8021/recover). Bootstrap is blocked.
- **Different owner** — reject the snapshot. Invalid restores leave financial and identity data unchanged and record a refusal when the database is available.
- **Corruption or unknown schema** — the CLI does not overwrite an unreadable database. Preserve the entire stopped installation and use a clean, independently migrated V2 directory with a trusted snapshot.

```bash
cd "/c/Dev/Business idea project/v2"
# Only when a new password is needed
.venv/Scripts/python.exe -B -m signalbridge_v2 recover
# Start the local server
.venv/Scripts/python.exe -B -m signalbridge_v2 --port 8021
```

After restoring, check Settings and Activity. Server shutdown before restoration is an operational precaution. There is no separate inter-process maintenance lock.

## Event history and future storage

Timestamps use UTC epoch seconds. Views convert through `Africa/Lagos` using timezone data. The latest 200 entries appear in Activity. The full history remains local. The event log is application-managed and is not tamper-proof against users with filesystem access.

A future PostgreSQL adapter can retain the validation, identity, event vocabulary and logical export format. Replace connection management, SQLite pragmas, row ordering, placeholder syntax, integer identity generation and migration tooling. Use fixed-scale numeric columns, unique singleton constraints and row locking or equivalent conditional transactions. Verify migration in a separate database and run the same concurrency, restoration and authorization tests before switching. No PostgreSQL service or ORM is used today.


## Phase 2 market storage

The existing owner schema, identity checks, activity history, recovery flow and 32 MiB backup format are unchanged. Market storage has a different application ID (0x53424D32), an independent user_version and no foreign keys to the owner. The private code path never attaches the market file to the owner connection. The collector never opens the owner store.

The first authenticated market view or normal collector startup migrates `v2/.market/markets.sqlite3`. The smoke command uses a temporary database. The entire .market directory, SQLite sidecars and collector.lock are ignored by Git. Protect this directory because watch choices can be personal. Neither the watchlist nor reconstructible history is included in owner backups. Restoring an owner snapshot leaves the local watchlist and cached quotes unchanged. Keep the market database on this machine if you want to preserve watches. For a manual copy, stop both processes and preserve the whole directory on trusted storage.

| Market version | Tables | Invariants |
|---|---|---|
| 1 | instruments, latest | Unique venue, kind, native symbol. Stable IDs across catalog changes. Latest payload, receipt, source, latency and sanitized errors. |
| 1 | candles | Unique instrument, frame and UTC opening millisecond. Exact OHLCV text and completion bit. Secondary index for aligned returns. |
| 1 | funding, open_interest | Per-instrument timestamp keys and time indexes for retention. Nullable supplemental next funding time or OI value. |
| 1 | health | Last attempt, last success, latency and error per venue, product and job. |
| 2 | watchlist, demand, details | Persistent watches and deduplicated, expiring detail requests. One current book or funding schedule per instrument. |

Migrations run under BEGIN IMMEDIATE and reject unrelated databases or unsupported versions. The market store uses foreign keys, WAL, trusted_schema off and batched writes. Decimal values are encoded as strings in JSON or in TEXT columns. SQL null and JSON null retain unavailable values. All market timestamps use UTC milliseconds. Existing owner timestamps remain UTC seconds. Keep the market path free from unrelated files, hard links, junctions and symlinks.

### Capacity

The collector accepts --hours 1–168 (default 12) for samples, detail snapshots and detail health, --candles 30–1000 (default 300) for each timeframe window, and --mib 64–4096 (default 512) for the collector connection's SQLite main-file page limit. The pruning pass runs at startup and every five minutes. Current metadata, inactive IDs, watches and latest records survive history pruning. SQLite reuses freed pages. The physical file need not shrink.

For planning, 2,000 perpetuals × 360 two-minute buckets × 2 series gives up to 1.44 million sample rows in 12 hours. At an estimated 60–120 bytes per row including indexes, that is about 82–165 MiB. Fifty watched pairs × 300 hourly candles × 150 bytes is about 2.1 MiB. Extra selected frames add similar costs per frame. A 5,000-row universe at 2 KiB per combined metadata and ticker row adds about 10 MiB. These estimates exclude page slack, WAL bursts and temporary files. Actual size varies with payloads and activity.

The page limit is a writer guard, not a directory quota. Dashboard writes use the 512 MiB default. WAL and shared memory are additional, and SQLite cannot lower the cap below the current page count. A full database may stop a worker. Stop collection, ensure adequate free disk, then retry with shorter retention or a larger cap. Never delete the owner database to resolve market capacity issues. See [setup](V2_SETUP.md) and [collection policy](MARKET_DATA_SPEC.md).


## Phase 3 additions

Stop older Phase 2 processes before the additive migration. The scanner and market reader use the same market schema checks as the collector. All prior owner and market rows remain intact.

| Store | Version | Additions |
|---|---:|---|
| .market/markets.sqlite3 | 3 | instruments.first_seen, candles.available, candles.turnover and scanner_demand leases keyed by market ID |
| .research/research.sqlite3 | 1 | Research-only SQLite file, application ID 0x53425233, WAL, foreign keys, trusted schema off and 524,288-page limit |
| .state/signalbridge.sqlite3 | unchanged | Owner identity, security and financial settings only |

Existing instruments start with the oldest catalog observation known from the retained metadata row, its updated timestamp. This is an approximation of when this installation first saw an asset. The exchange listing timestamp is independent. Earlier candles keep their values but have unknown availability. The scanner waits for a controlled refetch before using them. Once a completed candle has a recorded availability, subsequent refreshes cannot overwrite that point. Existing Phase 2 funding and interest samples lack separate availability times, so the scanner starts new observations.

The scanner uses a separate local ID per (venue, kind, native symbol) to tolerate market-cache reconstruction. Changes to native symbols or reuse by a different project need human review. It does not infer token identity from names alone for cross-venue calculations. All scanner timestamps are UTC epoch milliseconds. All financial values use decimal strings, with current scores stored as integer hundredths for sorting.

| Research tables | Purpose and bounds |
|---|---|
| instruments, delistings | Durable local identity and transition history. Inactivity is recorded even if the symbol returns before a horizon. Transition retention 30 days. |
| samples, depth | First valid source quote per five-minute bucket per instrument, plus bounded book summaries when available. Four-day retention, with time and identity indexes. |
| runs | Seven days of counts, timing, version and coverage. |
| events | Current reports and episode IDs, indexed for current and per-instrument access. Expired events age out 30 days after expiry. |
| snapshots | Immutable point-in-time reports indexed by cohort, instrument and time. Retain 30 days and preserve unresolved snapshots during cleanup. |
| outcomes | Five horizon rows per snapshot, indexed by state and due time. Delete with an aged-out snapshot. |

Cleanup runs on the first scan and hourly boundaries. A crash between the capture and reporting commits can leave samples without a report for that pass. Per-bucket uniqueness makes recapture idempotent. Research snapshots are independent of market cleanup. Their chart may be shorter than the evidence references after cache pruning.

### Research capacity and preservation

At 4,000 fresh instruments, one point per five-minute bucket gives 1,152,000 rows/day, about 4.61 million rows retained over four days. At an assumed 110–200 bytes per point including index overhead, budget about 483–879 MiB. Twenty books refreshed every five minutes add at most about 23,040 summary rows in four days under steady scheduling. At 1,000 material snapshots per day and 6–12 KiB per snapshot plus outcomes, budget roughly 176–352 MiB over 30 days. This estimate is sensitive to market churn, execution interval and payload sizes. It excludes current episodes, transient WAL, page slack and the separate market store.

The research writer's page ceiling is about 2 GiB at 4 KiB/page. It stops on storage errors. The cap bounds the main database, not WAL, temporary files or the whole directory. Keep free disk space and monitor growth. SQLite reuses freed pages. Repeated high churn or a lengthy evaluation backlog can exhaust space before normal expiry. No automatic destructive reset or archival service exists.

All research files and scanner.lock are ignored by Git. Snapshots contain market evidence and local research interests and are not encrypted. They are outside the owner backup and restore path. To preserve records past retention, stop the scanner and dashboard, then copy the entire .research directory to trusted storage. Keep any historical archive separate from the working installation. See [evaluation rules](RESEARCH_EVALUATION.md).
