"""Only explicitly supported V2 settings enter the application."""
from dataclasses import dataclass
from decimal import Decimal
import os
from pathlib import Path
import re
import stat


class ConfigurationError(ValueError):
    """Safe to display. Never include environment values or file contents."""


@dataclass(frozen=True, slots=True)
class Settings:
    paper_capital_usd: Decimal
    display_timezone: str = "Africa/Lagos"


PREFIX = "SIGNALBRIDGE_V2_"
CAPITAL = PREFIX + "PAPER_CAPITAL_USD"
# Percentages, not fractions. Phase 0 displays these without enforcing them.
RISK_LIMITS = (
    ("core_asset", "Core asset", Decimal("0.5")),
    ("small_cap", "Small-cap asset", Decimal("0.25")),
    ("combined_open", "Combined open risk", Decimal("1")),
    ("daily_loss", "Daily loss limit", Decimal("1.5")),
    ("weekly_loss", "Weekly loss limit", Decimal("3")),
    ("review_drawdown", "Review drawdown", Decimal("5")),
    ("suspension_drawdown", "Suspension drawdown", Decimal("10")),
)


def load_settings() -> Settings:
    # Inspect names only. Never retrieve unrecognized variables or load dotenv.
    if any(k.upper().startswith(PREFIX) and k != CAPITAL for k in os.environ):
        raise ConfigurationError("unsupported V2 setting. Only paper capital is configurable.")
    raw = os.environ.get(CAPITAL, "100.00")
    if not re.fullmatch(r"[0-9]{1,12}(?:\.[0-9]{1,2})?", raw) or Decimal(raw) <= 0:
        raise ConfigurationError("paper capital must be positive USD with at most two decimals.")
    return Settings(Decimal(raw).quantize(Decimal("0.01")))


DATABASE = "signalbridge.sqlite3"


def check_path(path: Path, directory: bool = False) -> None:
    info = path.lstat()
    expected = stat.S_ISDIR(info.st_mode) if directory else stat.S_ISREG(info.st_mode)
    if (not expected or (not directory and info.st_nlink != 1)
            or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
        raise ConfigurationError("V2 storage must be local and unlinked.")


def reserve_storage() -> Path:
    root = Path(__file__).resolve().parents[1] / ".state"
    try:
        root.mkdir(mode=0o700, exist_ok=True)
        check_path(root, directory=True)
        for item in root.iterdir():
            if item.name not in {DATABASE, DATABASE + "-journal", "backups"}:
                raise ConfigurationError("Unexpected files in V2 storage.")
            check_path(item, directory=item.name == "backups")
    except OSError:
        raise ConfigurationError("V2 storage is unavailable.") from None
    return root


def defaults() -> dict[str, str]:
    return {"paper_capital_usd": str(load_settings().paper_capital_usd),
            **{key: str(value) for key, _, value in RISK_LIMITS}}


class InvalidPreferences(ValueError):
    pass


def validate_preferences(data: dict[str, str]) -> dict[str, str]:
    if set(data) != {"paper_capital_usd", *(key for key, _, _ in RISK_LIMITS)}:
        raise InvalidPreferences("Only the eight financial preferences can be changed.")
    capital = data["paper_capital_usd"]
    if not re.fullmatch(r"[0-9]{1,12}(?:\.[0-9]{1,2})?", capital) or Decimal(capital) <= 0:
        raise InvalidPreferences("Enter positive starting capital with at most two decimal places.")
    rates = {}
    for key, label, _ in RISK_LIMITS:
        raw = data[key]
        if not re.fullmatch(r"[0-9]{1,3}(?:\.[0-9]{1,4})?", raw) or not 0 < Decimal(raw) <= 100:
            raise InvalidPreferences(f"{label} must be above 0 and at most 100%, with up to four decimals.")
        rates[key] = Decimal(raw)
    if max(rates["core_asset"], rates["small_cap"]) > rates["combined_open"]:
        raise InvalidPreferences("Each asset risk must fit within combined open risk.")
    if rates["daily_loss"] > rates["weekly_loss"]:
        raise InvalidPreferences("Daily loss cannot exceed weekly loss.")
    if rates["review_drawdown"] >= rates["suspension_drawdown"]:
        raise InvalidPreferences("Review drawdown must be below suspension drawdown.")
    return {"paper_capital_usd": format(Decimal(capital), ".2f"),
            **{key: format(rate.normalize(), "f") for key, rate in rates.items()}}
