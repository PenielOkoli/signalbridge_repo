"""Phase 4.1: descriptive, point-in-time technical evidence only."""
from decimal import Decimal as D, localcontext, DecimalException
from hashlib import sha256
from .regime import describe

WINDOW = 49
VERSION = "technical-4.2"


def smooth(values, period, alpha):
    result = sum(values[:period], D(0)) / period
    for value in values[period:]:
        result += alpha * (value - result)
    return result


def frame(rows, now, step):
    end = now // step * step
    closes, ranges, fingerprint = [], [], sha256()
    highs, lows, starts = [], [], []
    for start in range(end - WINDOW * step, end, step):
        row = rows.get(start)
        if row is None or not row["complete"] or not start + step <= row["available"] <= now:
            return dict(state="Waiting for history", contiguous=len(closes), end=end)
        try:
            o, h, l, c = (D(str(row[k])) for k in ("o","h","l","c"))
            if not all(v.is_finite() and v > 0 for v in (o,h,l,c)) or not l <= min(o,c) <= max(o,c) <= h:
                raise ValueError
            if closes:
                ranges.append(max(h, closes[-1]) - min(l, closes[-1]))
            highs.append(h)
            lows.append(l)
            starts.append(start)
            closes.append(c)
            fingerprint.update(f"{start}|{row['available']}|{o}|{h}|{l}|{c}\n".encode())
        except (DecimalException, ValueError):
            return dict(state="Invalid candle", end=end)
    delta = [b-a for a,b in zip(closes, closes[1:])]
    def wilder(values):
        return smooth(values, 14, D(1)/14)
    gain = wilder([max(d,0) for d in delta])
    loss = wilder([max(-d,0) for d in delta])
    rsi = 100*gain/(gain+loss) if gain+loss else None
    atr = wilder(ranges)
    fast, slow = [smooth(closes,n,D(2)/(n+1)) for n in (9,21)]
    last = closes[-1]
    trend = "Up" if last > fast > slow else "Down" if last < fast < slow else "Mixed"
    distance = (last-slow)/atr if atr else None
    travel = sum(abs(d) for d in delta[-20:])
    efficiency = abs(last-closes[-21])/travel if travel else None
    mean = sum(closes[-20:])/20
    sigma = (sum((c-mean)**2 for c in closes[-20:])/20).sqrt()
    def fmt(v):
        return None if v is None else format(v,'.8g')
    return dict(state="Ready", end=end, digest=fingerprint.hexdigest(), trend=trend,
                regime=describe(highs, lows, ranges, starts, step, efficiency, trend),
                ema9=fmt(fast), ema21=fmt(slow), rsi=fmt(rsi), atr=fmt(atr),
                atr_pct=fmt(100*atr/last), distance=fmt(distance),
                extended=distance is not None and abs(distance)>=2,
                efficiency=fmt(efficiency), bandwidth=fmt(400*sigma/mean))


def analyze(data, now, steps):
    with localcontext() as ctx:
        ctx.prec = 34
        frames = {}
        for label, step in steps.items():
            try:
                frames[label] = frame(data[label], now, step)
            except DecimalException:
                frames[label] = dict(state="Invalid numerical range", end=now//step*step)
    trends = [f.get("trend") for f in frames.values()]
    if None in trends:
        summary = "Waiting for both timeframes"
    elif len(set(trends)) == 2 and "Mixed" not in trends:
        summary = "Conflicting trends"
    elif "Mixed" in trends:
        summary = "No clear alignment"
    else:
        summary = "Both trending " + trends[0].lower()
    return dict(version=VERSION, frames=frames, summary=summary)
