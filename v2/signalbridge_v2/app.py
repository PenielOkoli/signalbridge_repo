"""Single-owner loopback HTTP boundary. No external clients or worker lifecycle."""
from contextlib import asynccontextmanager
import hashlib
import hmac
import secrets
import sqlite3
import time
from urllib.parse import parse_qsl

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response
from starlette.concurrency import run_in_threadpool
from starlette.middleware.trustedhost import TrustedHostMiddleware

from . import __version__
from . import market_views, manual_report
from .backups import create_backup, inventory
from .config import ConfigurationError, InvalidPreferences, load_settings
from .dashboard import render, snapshot, STYLES, SCRIPT_HASH
from .identity import authenticate, owner, revoke, session, SESSION_LIFETIME, IDLE_TIMEOUT
from .storage import Store, audit, preferences, save_preferences


SESSION = "sbv2_session"
GUEST = "sbv2_guest"
AUTH = {"setup", "login", "recover"}
PAGES = {"ai", "", "status", "security", "settings", "activity", "backups", *market_views.VIEWS}
ACTIONS = {"manual-check", "manual-report", "logout", "sessions/revoke", "settings", "backups", "market-action"}
LIMIT = 8192


async def fields(request):
    if request.headers.get("content-type", "").split(";")[0] != "application/x-www-form-urlencoded":
        return None
    payload = bytearray()
    async for part in request.stream():
        if len(part) + len(payload) > LIMIT:
            return None
        payload.extend(part)
    try:
        pairs = parse_qsl(payload.decode("ascii"), keep_blank_values=True,
                          strict_parsing=True, max_num_fields=12, errors="strict")
        return dict(pairs) if len(dict(pairs)) == len(pairs) else None
    except ValueError:
        return None


def cookie(response, name, value, lifetime):
    # Loopback HTTP only. No Domain attribute, no browser script access.
    response.set_cookie(name, value, max_age=lifetime, httponly=True, samesite="strict", path="/")


def create_app() -> FastAPI:
    load_settings()
    store = Store()
    signing_key = secrets.token_bytes(32)
    boot = secrets.token_hex(16)

    def invalidate():
        with store.transaction() as db:
            db.execute("DELETE FROM sessions")

    @asynccontextmanager
    async def lifespan(_app):
        # Startup also covers power loss and forced termination on Windows.
        invalidate()
        try:
            yield
        finally:
            invalidate()

    app = FastAPI(lifespan=lifespan, title="SignalBridge AI V2", version=__version__, docs_url=None,
                  redoc_url=None, openapi_url=None, redirect_slashes=False)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])

    @app.middleware("http")
    async def protect(request: Request, call_next):
        try:
            response = await call_next(request)
        except (sqlite3.Error, OSError, ConfigurationError, InvalidPreferences):
            response = Response("Local data unavailable. Check V2 storage and retry.", status_code=503)
        response.headers.update({
            "Cache-Control": "no-store",
            "Content-Security-Policy": (
                f"default-src 'none'; style-src 'self'; script-src 'sha256-{SCRIPT_HASH}'; "
                "connect-src 'self'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'"
            ),
            # A no-referrer document can send Origin: null on native form POST.
            "Referrer-Policy": "same-origin",
            "X-Content-Type-Options": "nosniff",
        })
        return response

    @app.get("/health")
    async def health():
        return {"status": "healthy", "version": __version__}

    @app.get("/session-check")
    def heartbeat(request: Request):
        with store.transaction() as db:
            active = session(db, request.cookies.get(SESSION,""), touch=False)
            return {"boot":boot,"signed_in":active is not None}

    @app.get("/dashboard.css")
    async def stylesheet():
        return Response(STYLES, media_type="text/css")

    def handle(request, form):
        route = request.scope["path"][1:]
        post = request.method == "POST"
        token = request.cookies.get(SESSION, "")
        guest = request.cookies.get(GUEST, "")
        host = request.headers.get("host", "")
        server = request.scope.get("server")
        with store.transaction() as db:
            poll = not post and request.query_params.get("poll") == "1"
            active = session(db, token, touch=not poll and route!="status")
            registered = owner(db) is not None
            if route not in AUTH and not active:
                audit(db, "Access denied")
                if post or route == "status" or poll:
                    return JSONResponse({"detail": "Sign in required."}, status_code=401)
                return RedirectResponse("/login" if registered else "/setup", 303)

            if not guest or len(guest) != 43:
                guest = secrets.token_urlsafe(32)
            binding = "session:" + token if active else "guest:" + guest
            csrf = hmac.new(signing_key, binding.encode(), hashlib.sha256).hexdigest()

            def page(error="", status=200):
                view = route or "overview"
                context = {}
                if view in {"overview", "settings"}:
                    context["prefs"] = preferences(db)
                elif view == "ai":
                    from .ai_plan import forecast
                    from .provider_report import load_report
                    context["diagnostics"] = load_report()
                    context.update(reports=manual_report.recent(),queued=manual_report.pending(),
                                   manual_ready=manual_report.ready())
                    try:
                        params = request.query_params.multi_items()
                        if params==[("poll","1")]: params=[]
                        if len(params)==1 and params[0][0]=="manual" and params[0][1] in manual_report.MESSAGES:
                            context["manual_message"]=manual_report.MESSAGES[params[0][1]]
                            params=[]
                        context["plan"] = forecast(params)
                    except ValueError:
                        return Response("Invalid forecast. Return to /ai.", status_code=422)
                elif view in market_views.VIEWS:
                    try:
                        context = market_views.context(view,request.query_params)
                        if view=="discovery":
                            context["manual_ready"]=manual_report.ready()
                    except ValueError:
                        return Response("Unknown instrument or filter. Return to Markets.",status_code=400)
                elif view == "security":
                    context["sessions"] = db.execute("""SELECT id,created,last_seen,expires FROM sessions
                        WHERE owner_id=1 AND expires>? AND last_seen>? ORDER BY id DESC""",
                        (int(time.time()), int(time.time()) - IDLE_TIMEOUT)).fetchall()
                elif view == "activity":
                    context["events"] = db.execute("""SELECT occurred,event FROM activity
                        ORDER BY occurred DESC, rowid DESC LIMIT 200""").fetchall()
                elif view == "backups":
                    context["files"] = inventory(store.root)
                notices = {"settings": "Settings saved.", "security": "Session ended.",
                           "backups": "Backup saved to the local vault."}
                notice = ""
                if not post and request.query_params.get("saved") == "1":
                    notice = notices.get(view, "")
                if view == "login" and request.query_params.get("recovered") == "1":
                    notice = "Password reset. Sign in with your new password."
                html = render(view, csrf, active["id"] if active else None, error, notice, boot=boot, **context)
                response = HTMLResponse(html, status_code=status)
                if not active:
                    cookie(response, GUEST, guest, 900)
                return response

            if not post:
                if route == "status":
                    return JSONResponse(snapshot(preferences(db)))
                if route == "setup" and registered:
                    return RedirectResponse("/login", 303)
                if route in ("login", "recover") and not registered:
                    return RedirectResponse("/setup", 303)
                if route == "login" and active:
                    return RedirectResponse("/", 303)
                return page()

            if form is None:
                audit(db, "Request rejected")
                return Response("Invalid form. Refresh and retry.", status_code=400)
            supplied = form.pop("csrf", "")
            trusted_origin = (server and host in {f"127.0.0.1:{server[1]}", f"localhost:{server[1]}"}
                              and request.headers.getlist("origin") == ["http://" + host])
            if not trusted_origin or not hmac.compare_digest(supplied.encode(), csrf.encode()):
                audit(db, "CSRF rejected")
                if trusted_origin and route == "login" and registered and not active:
                    return page("This sign-in form expired or changed. A fresh form is ready. "
                                "Enter your password again. If this repeats, check that site cookies are enabled.", 403)
                return HTMLResponse('<p>Form expired or invalid. <a href="/">Reload and try again</a>.</p>', 403)

            if route in AUTH:
                allowed = {"password"} if route == "login" else {"password", "confirm", "code"}
                if set(form) != allowed:
                    audit(db, "Request rejected")
                    return page("Complete the required fields and try again.", 422)
                status, message, new_token = authenticate(db, route, form)
                if status != 303:
                    return page(message, status)
                response = RedirectResponse("/" if new_token else "/login?recovered=1", 303)
                cookie(response, SESSION, new_token or "", SESSION_LIFETIME if new_token else 0)
                cookie(response, GUEST, "", 0)
                return response

            if route in {"manual-report","manual-check"}:
                result="checked"
                try:
                    if route=="manual-check":
                        if form:
                            raise manual_report.Declined("form")
                        manual_report.publish()
                    else:
                        manual_report.submit(form,market_views.context)
                        return RedirectResponse("/ai#manual",303)
                except manual_report.Declined as exc:
                    result=str(exc)
                except FileExistsError:
                    result="busy"
                except OSError as exc:
                    result="storage"
                    audit(db, "Request rejected")
                    import logging
                    logging.getLogger(__name__).warning("Research inbox error %s",exc.errno)
                except ValueError:
                    result="changed"
                return RedirectResponse("/ai?manual="+result+"#manual",303)

            if route == "market-action":
                try:
                    return RedirectResponse(market_views.action(form),303)
                except ValueError:
                    return Response("Invalid market selection. Refresh and retry.",status_code=422)

            if route == "settings":
                try:
                    save_preferences(db, form)
                except InvalidPreferences as exc:
                    audit(db, "Settings rejected")
                    return page(str(exc), 422)
                audit(db, "Settings updated")
                return RedirectResponse("/settings?saved=1", 303)

            if route == "backups" and not form:
                db.execute("SAVEPOINT snapshot")
                try:
                    create_backup(db, store.root)
                except (ConfigurationError, OSError):
                    db.execute("ROLLBACK TO snapshot")
                    audit(db, "Backup rejected")
                    return Response("Backup unavailable. Check local storage and retry.", status_code=503)
                finally:
                    db.execute("RELEASE snapshot")
                return RedirectResponse("/backups?saved=1", 303)

            if route == "logout" and not form:
                revoke(db, active["id"])
                audit(db, "Signed out")
                response = RedirectResponse("/login", 303)
                cookie(response, SESSION, "", 0)
                return response

            if route == "sessions/revoke" and set(form) == {"session_id"}:
                sid = form["session_id"]
                if sid.isascii() and sid.isdigit() and len(sid) <= 18 and int(sid) != active["id"]:
                    if revoke(db, int(sid)):
                        audit(db, "Session revoked")
                        return RedirectResponse("/security?saved=1", 303)
            audit(db, "Request rejected")
            return Response("Invalid action. Reload the page and try again.", status_code=422)

    async def endpoint(request: Request):
        form = await fields(request) if request.method == "POST" else None
        return await run_in_threadpool(handle, request, form)

    for route in sorted(AUTH | PAGES | ACTIONS):
        methods = []
        if route in AUTH | PAGES:
            methods.append("GET")
        if route in AUTH | ACTIONS:
            methods.append("POST")
        app.add_api_route("/" + route, endpoint, methods=methods)
    return app
