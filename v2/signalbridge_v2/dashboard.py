"""Autoescaped, local-only views for the single owner."""
from base64 import b64encode
from datetime import datetime, timezone
from decimal import Decimal, ROUND_HALF_UP
from hashlib import sha256
from pathlib import Path
from zoneinfo import ZoneInfo

from jinja2 import Environment, FileSystemLoader, StrictUndefined

from . import __version__
from . import market_views
from .config import RISK_LIMITS

HERE = Path(__file__).parent
STYLES = (HERE / "dashboard.css").read_text(encoding="utf-8")
SCRIPT = (HERE / "forms.js").read_text(encoding="utf-8").strip()
SCRIPT += "\n" + (HERE / "markets.js").read_text(encoding="utf-8").strip()
STYLES += "\n" + (HERE / "markets.css").read_text(encoding="utf-8")
SCRIPT_HASH = b64encode(sha256(SCRIPT.encode()).digest()).decode()
WAT = ZoneInfo("Africa/Lagos")
TEMPLATES = Environment(loader=FileSystemLoader(HERE), autoescape=True, undefined=StrictUndefined)
TITLES = {
    "ai": "AI research planner",
    **market_views.VIEWS,
    "overview": "System overview", "settings": "Risk settings", "activity": "Activity history",
    "security": "Security & sessions", "backups": "Database backups", "login": "Welcome back",
    "setup": "Set up your account", "recover": "Recover access",
}


def local_time(timestamp):
    return datetime.fromtimestamp(int(timestamp), timezone.utc).astimezone(WAT).strftime(
        "%d %b %Y · %H:%M:%S WAT")


def snapshot(prefs):
    return {
        "status": "healthy", "version": __version__, "paper_only": True,
        "execution": "disabled", "execution_mode": "paper", "data_source": "synthetic",
        "paper_capital_usd": prefs["paper_capital_usd"], "currency": "USD",
        "display_timezone": "Africa/Lagos",
        "exchanges": {"Bybit": "offline", "MEXC": "offline"},
        "ai": {"mode": "disabled", "spent_usd": "0.00", "budget_usd": "0.00"},
        "risk_enforced": False, "risk_percent": {key: prefs[key] for key, _, _ in RISK_LIMITS},
        **market_views.summary(),
    }


def render(view, csrf, current, error, notice="", **context):
    if "prefs" in context:
        prefs = context["prefs"]
        capital = Decimal(prefs["paper_capital_usd"])
        context["status"] = snapshot(prefs)
        context["capital"] = f"${capital:,.2f}"
        context["rows"] = [
            (key, label, prefs[key],
             (capital * Decimal(prefs[key]) / 100).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))
            for key, label, _ in RISK_LIMITS
        ]
    return TEMPLATES.get_template("dashboard.html").render(
        view=view, title=TITLES[view], version=__version__, csrf=csrf, current=current,
        error=error, notice=notice, local_time=local_time, script=SCRIPT, **context)
