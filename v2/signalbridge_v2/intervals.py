"""Milliseconds and venue interval codes for the six supported chart resolutions."""
# milliseconds, Bybit, MEXC perpetual, MEXC spot
FRAMES = {"1m": (60000, "1", "Min1", "1m"), "5m": (300000, "5", "Min5", "5m"),
          "15m": (900000, "15", "Min15", "15m"), "1h": (3600000, "60", "Min60", "60m"),
          "4h": (14400000, "240", "Hour4", "4h"), "1d": (86400000, "D", "Day1", "1d")}
