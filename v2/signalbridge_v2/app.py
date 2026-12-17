"""Independent, read-only FastAPI composition. No worker lifecycle."""
from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, Response
from starlette.middleware.trustedhost import TrustedHostMiddleware

from . import __version__
from .config import RISK_LIMITS, load_settings, reserve_storage
from .dashboard import render, STYLES


def create_app() -> FastAPI:
    settings = load_settings()
    app = FastAPI(title="SignalBridge AI V2", version=__version__, docs_url=None,
                  redoc_url=None, openapi_url=None, redirect_slashes=False)
    app.state.storage = reserve_storage()
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])

    @app.middleware("http")
    async def protect(request: Request, call_next):
        response = await call_next(request)
        response.headers.update({
            "Cache-Control": "no-store",
            "Content-Security-Policy": (
                "default-src 'none'; style-src 'self'; base-uri 'none'; "
                "form-action 'none'; frame-ancestors 'none'"
            ),
            "Referrer-Policy": "no-referrer",
            "X-Content-Type-Options": "nosniff",
        })
        return response

    @app.get("/health")
    async def health():
        return {"status": "healthy", "version": __version__}

    @app.get("/status")
    async def status():
        return {
            **await health(),
            "paper_only": True,
            "execution": "disabled",
            "data_source": "synthetic",
            "paper_capital_usd": str(settings.paper_capital_usd),
            "display_timezone": settings.display_timezone,
            "exchanges": {"Bybit": "offline", "MEXC": "offline"},
            "ai": {"mode": "disabled", "spent_usd": "0.00", "budget_usd": "0.00"},
            "risk_enforced": False,
            "risk_percent": {name: str(percent) for name, _, percent in RISK_LIMITS},
        }

    @app.get("/", response_class=HTMLResponse)
    async def dashboard():
        return render(await status())

    @app.get("/dashboard.css")
    async def stylesheet():
        return Response(STYLES, media_type="text/css")

    return app
