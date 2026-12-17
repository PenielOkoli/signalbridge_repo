"""Run with python -m signalbridge_v2 from the v2 directory."""
import argparse
import asyncio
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


def main() -> None:
    parser = argparse.ArgumentParser(description="Offline SignalBridge AI V2")
    parser.add_argument("--port", type=int, default=8020)
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error("port must be between 1 and 65535")
    try:
        load_settings()  # Fail before bringing in the web stack.
        asyncio.run(serve(args.port))
    except ConfigurationError as exc:
        sys.exit(f"V2 refused to start: {exc}")
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
