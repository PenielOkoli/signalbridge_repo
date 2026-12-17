"""Run with python -m signalbridge_v2 from the v2 directory."""
import argparse
import asyncio
import sqlite3
import sys

from .config import ConfigurationError, load_settings
from .offline import install_guard


async def serve(port: int) -> None:
    # asyncio on Windows needs its local wakeup socket pair before the guard.
    install_guard()
    import uvicorn
    from .app import create_app

    server = uvicorn.Server(uvicorn.Config(
        create_app(), host="127.0.0.1", port=port, proxy_headers=False,
        access_log=False, server_header=False, ws="none", workers=1,
    ))
    await server.serve()


def maintain(command: str, name: str | None):
    install_guard()
    from .backups import create_backup, restore
    from .identity import issue_ticket
    from .storage import Store, audit

    store = Store()
    try:
        with store.transaction() as db:
            if command in ("bootstrap", "recover"):
                result = issue_ticket(db, command)
            elif command == "backup":
                result = create_backup(db, store.root)
            elif command == "restore":
                result = restore(db, store.root, name)
            else:
                result = "V2 database is up to date."
    except (OSError, ValueError, TypeError, KeyError, RecursionError, sqlite3.Error):
        with store.transaction() as db:
            audit(db, {"restore": "Restore rejected", "bootstrap": "Setup rejected",
                       "recover": "Recovery rejected", "backup": "Backup rejected"}
                  .get(command, "Request rejected"))
        if command in {"bootstrap", "recover"}:
            raise ConfigurationError("This owner operation is unavailable.") from None
        raise ConfigurationError("Maintenance request rejected. Check the backup and local storage.") from None
    print(result)


def main() -> None:
    parser = argparse.ArgumentParser(description="Offline SignalBridge AI V2", allow_abbrev=False)
    if "--host" in sys.argv:
        parser.error("unrecognized arguments. Host binding is fixed to loopback.")
    parser.add_argument("--port", type=int, default=8020)
    parser.add_argument("command", nargs="?", default="serve",
                        choices=("serve", "migrate", "bootstrap", "recover", "backup", "restore"))
    parser.add_argument("name", nargs="?")
    args = parser.parse_args()
    if (args.command == "restore") != (args.name is not None):
        parser.error("Only restore requires a local backup filename.")
    if not 1 <= args.port <= 65535:
        parser.error("port must be between 1 and 65535")
    try:
        load_settings()  # Fail before bringing in the web stack.
        if args.command == "serve":
            asyncio.run(serve(args.port))
        else:
            maintain(args.command, args.name)
    except ConfigurationError as exc:
        sys.exit(f"V2 refused to start: {exc}")
    except (sqlite3.Error, ValueError, OSError, TypeError):
        sys.exit("V2 refused to start. Check local storage and configuration.")
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
