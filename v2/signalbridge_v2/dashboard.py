"""Self-contained dashboard, with no scripts, external assets or data fetches."""
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path
from string import Template

from .config import RISK_LIMITS


HERE = Path(__file__).parent
STYLES = (HERE / "dashboard.css").read_text(encoding="utf-8")
PAGE = Template((HERE / "dashboard.html").read_text(encoding="utf-8"))


def render(snapshot: dict) -> str:
    # The snapshot contains only fixed labels and validated decimal strings.
    capital = Decimal(snapshot["paper_capital_usd"])
    rows = []
    for key, label, _ in RISK_LIMITS:
        percent = Decimal(snapshot["risk_percent"][key])
        amount = (capital * percent / 100).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        rows.append(
            f"<tr><th scope='row'>{label}</th><td>{percent}%</td>"
            f"<td>${amount:,.2f}</td></tr>"
        )
    # Decorative contours, never derived from a price or a portfolio series.
    contours = "".join(
        f"<path d='M0 {190 + i * 4} C185 {210 - i * 6} 245 {5 + i * 9} "
        f"404 {90 + i * 4} S580 {210 - i * 9} 760 {-30 + i * 7}'/>"
        for i in range(34)
    )
    return PAGE.substitute(
        health=snapshot["status"].capitalize(), version=snapshot["version"],
        capital=f"${capital:,.2f}", timezone=snapshot["display_timezone"],
        spent=snapshot["ai"]["spent_usd"], budget=snapshot["ai"]["budget_usd"],
        bybit=snapshot["exchanges"]["Bybit"].capitalize(),
        mexc=snapshot["exchanges"]["MEXC"].capitalize(),
        rows="".join(rows), contours=contours,
    )
