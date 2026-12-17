"""Process-local defense in depth for the dedicated CPython entry point."""
import sys


_DENIED = frozenset({
    "socket.connect", "socket.getaddrinfo", "socket.gethostbyname",
    "socket.gethostbyaddr", "socket.getnameinfo", "socket.sendto",
    "socket.sendmsg", "subprocess.Popen", "os.system", "os.exec",
    "os.posix_spawn", "os.spawn", "os.startfile",
})


def _offline(event: str, args: tuple) -> None:
    if event in _DENIED:
        raise PermissionError("V2 offline policy forbids outbound connections and child processes.")
    if event == "socket.bind":
        address = args[1]
        if not isinstance(address, tuple) or address[0] != "127.0.0.1":
            raise PermissionError("V2 only listens on IPv4 loopback.")


def install_guard() -> None:
    # Hooks are process-wide and irreversible. Never install on library import.
    sys.addaudithook(_offline)
