"""Describe agreement with the scanner's hourly direction at assessment time."""
from .discovery import HOUR, STEP

FRAMES = (("5m", STEP), ("1h", HOUR))


def assess(report, active):
    wanted = {"bullish": "Up", "bearish": "Down"}.get(report["direction"])
    frames = report["technical"]["frames"]
    support, against, unclear, warnings = [], [], [], []
    ready = 0
    for label, step in FRAMES:
        f = frames.get(label, {})
        if f.get("state") != "Ready" or f.get("end") != report["as_of"] // step * step:
            unclear.append(f"{label} · Two checks unavailable. Need 49 valid closed bars through the latest boundary.")
            continue
        ready += 1
        r = f["regime"]
        if f["extended"]:
            warnings.append(f"{label} · At least two ATRs from EMA 21.")
        if r["label"] in ("Choppy", "Flat closes"):
            warnings.append(f"{label} · {r['label']} over the last 20 intervals.")
        if r["volatility"] == "Expanding":
            warnings.append(f"{label} · Average true range expanded to {r['ratio']}× its prior level.")
        checks = (("EMA order", f["trend"]), ("Confirmed swings", r["structure_direction"]))
        for name, value in checks:
            msg = f"{label} · {name} · {value or r['structure']}"
            if not wanted or value not in ("Up", "Down"):
                unclear.append(msg)
            elif value == wanted:
                support.append(msg)
            else:
                against.append(msg)
    if report["status"] == "Rejected" or report["risk"] >= 65:
        state = "Excluded by risk rules"
    elif report["status"] == "Warming up" or ready < len(FRAMES):
        state = "Waiting for evidence"
    elif not wanted:
        state = "No directional reference"
    elif against:
        state = "Contradictory evidence"
    elif report["status"] not in active:
        state = "Monitor only"
    elif any(frames[k]["extended"] for k, _ in FRAMES):
        state = "Extended move"
    elif len(support) >= 3 and all(frames[k]["trend"] == wanted for k, _ in FRAMES) and all(
            frames[k]["regime"]["label"] not in ("Choppy", "Flat closes") for k, _ in FRAMES):
        state = "Aligned for research"
    else:
        state = "Limited confirmation"
    return dict(version="alignment-4.3", state=state, supporting=support, opposing=against,
                unclear=unclear, cautions=warnings, ready=ready, total=2*len(FRAMES))
