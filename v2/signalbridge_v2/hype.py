"""Independent, descriptive warnings over a single scanner snapshot."""
import re

from .social_store import context


def samples(now,root):
    snapshot = context({},now,root)
    return {d["label"]:(d,snapshot["comparable"]) for d in snapshot["discussion"]
            if d["label"].startswith("$")}


def assess(symbol,m,social):
    checks = []

    def check(label,ready,points=0,reason=""):
        checks.append(dict(label=label,points=points if ready else None,
                           reason=reason if ready else "Insufficient evidence"))

    volume = m.get("relative_volume")
    sustained = m.get("sustained")
    ready = volume is not None and sustained is not None
    check("Volume spike",ready,20 if ready and volume>=3 and not sustained else
          10 if ready and volume>=3 else 0,
          f"{volume:.2f}× median · {'sustained' if sustained else 'not sustained'}" if ready else "")

    hour,short = m.get("return_1h"),m.get("return_5m")
    ready = hour is not None and short is not None
    reversal = ready and hour>=5 and short<=-2
    check("Surge and reversal",ready,20 if reversal else 0,
          f"1h {hour:+.2f}% · last 5m {short:+.2f}%" if ready else "")

    spread,depth = m.get("spread_improvement"),m.get("depth")
    widening = spread is not None and spread<=-50
    thin = depth is not None and depth<1000
    evidence = []
    if spread is not None:
        evidence.append(f"Spread change {-spread:+.1f}%")
    if depth is not None:
        evidence.append(f"Smaller side {depth:.2f} USDT")
    check("Liquidity",thin or widening or len(evidence)==2,10*int(thin)+10*int(widening),
          " · ".join(evidence)+(" · Partial" if len(evidence)==1 else ""))

    gap = m.get("price_gap")
    check("Venue divergence",gap is not None,20 if gap is not None and abs(gap)>=2 else 0,
          f"Price gap {gap:+.2f}%" if gap is not None else "")

    match = re.fullmatch(r"([A-Z0-9]{2,16})_?USDT",symbol)
    pulse,complete = social.get("$"+match[1],(None,False)) if match else (None,False)
    coordinated = opposed = False
    points = 0
    why = ""
    if pulse and complete and pulse["count"]>=5:
        concentrated = pulse["concentrated"]
        coordinated = pulse["shared"]>=3
        opposed = (not concentrated and hour is not None and
                   ((hour>=1 and pulse["tone"]=="Negative") or
                    (hour<=-1 and pulse["tone"]=="Positive")))
        points = 20 if coordinated or opposed else 10 if concentrated or pulse["rising"] else 0
        reasons = [f'{pulse["count"]} posts · {pulse["authors"]} accounts · {pulse["repeated"]} repeats',
                   pulse["tone"]+" tone"]
        if coordinated:
            reasons.append("Same normalized text from three or more accounts")
        if concentrated:
            reasons.append("Concentrated activity")
        if pulse["rising"]:
            reasons.append("Rising mentions")
        if opposed:
            reasons.append("Tone opposes hourly move")
        why = " · ".join(reasons)
    check("Social activity",bool(why),points,why)
    available = sum(c["points"] is not None for c in checks)
    total = sum(c["points"] or 0 for c in checks)
    return dict(version=1,checks=checks,available=available,score=total if available else None,
                level="Multiple warnings" if total>=40 else "Review" if total else
                "Incomplete" if available<5 else "No flags")
