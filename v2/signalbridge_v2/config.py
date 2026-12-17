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


def reserve_storage() -> Path:
    """Phase 0 reserves an empty directory. Never deserialize previous state."""
    root = Path(__file__).resolve().parents[1] / ".state"
    try:
        root.mkdir(mode=0o700, exist_ok=True)
        info = root.lstat()
        # Junctions and other Windows reparse points may not be symlinks.
        if (not stat.S_ISDIR(info.st_mode)
                or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
                or any(root.iterdir())):
            raise ConfigurationError("V2 requires an empty, unlinked .state directory.")
    except OSError:
        raise ConfigurationError("V2 storage is unavailable.") from None
    return root
