# SignalBridge AI V2 · Windows launcher

Requires the installed V2 environment and Phase 5.2. Stop separately launched
V2 services before first use. Double-click **Start SignalBridge.cmd** inside
the v2 folder. You can create a Windows desktop shortcut to this file. Keep the
original file beside launcher.py.

The dashboard listens only at http://127.0.0.1:8021/. After its health check,
the launcher starts the public market collector, offline scanner (60 instruments
every 60 seconds), public news collector and public fundamentals collector.
Starting this launcher explicitly enables those three public feeds. The original
dashboard-only command remains available for offline use.

Leave the console open. Press **Enter** in that console to stop the group.
Normal shutdown allows 20 seconds for cleanup. Closing the window abruptly
can interrupt writes and skip graceful logout. Each service has its own Windows job. If Windows denies nested job assignment,
the launcher reports pipe shutdown for that service. Its dedicated pipe signals
shutdown when the launcher exits. Phase 5.2 clears leftover sessions on startup.
After a crash, restart only after the old processes exit. Closing a browser
tab does not stop collection. An existing open tab may reconnect alongside
the new browser tab.

No Oracle processes or V1 services are managed. No automatic start at Windows
login, changes to Git, package installation or cloud provisioning occur.

If a service exits unexpectedly the launcher reports its name, shuts down
its remaining children and pauses for review. Individual feed retries are
handled by the collectors. A running process does not guarantee fresh data.
Check Data quality, News and Fundamentals. A busy port or worker lock calls
for checking existing services before retrying. Do not delete active locks.
