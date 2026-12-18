"""Descriptive regime labels. All inputs are already validated closed bars."""
from decimal import Decimal as D


def pivots(values, starts, step, high):
    marks = []
    for i in range(2, len(values)-2):
        neighbors = values[i-2:i] + values[i+1:i+3]
        if (values[i] > max(neighbors) if high else values[i] < min(neighbors)):
            marks.append(dict(price=str(values[i]), start=starts[i],
                              confirmed_close=starts[i+2]+step))
    return marks[-2:]


def describe(highs, lows, ranges, starts, step, efficiency, trend):
    tops = pivots(highs, starts, step, True)
    bottoms = pivots(lows, starts, step, False)
    structure = "Insufficient confirmed swings"
    direction = None
    if len(tops) == len(bottoms) == 2:
        def change(pair):
            return D(pair[1]["price"]) - D(pair[0]["price"])
        h, l = change(tops), change(bottoms)
        if h > 0 and l > 0:
            structure, direction = "Higher highs and higher lows", "Up"
        elif h < 0 and l < 0:
            structure, direction = "Lower highs and lower lows", "Down"
        elif h < 0 < l:
            structure = "Narrowing range"
        elif l < 0 < h:
            structure = "Widening range"
        else:
            structure = "Mixed or equal swings"
    if efficiency is None:
        label = "Flat closes"
    elif efficiency <= D("0.25"):
        label = "Choppy"
    elif efficiency >= D("0.60") and trend in ("Up", "Down"):
        label = "Trending " + trend.lower()
    else:
        label = "Transitional"
    recent, prior = sum(ranges[-10:]), sum(ranges[-30:-10])
    ratio = 2*recent/prior if prior else None
    volatility = ("No baseline" if ratio is None else
                  "Expanding" if ratio >= D("1.25") else
                  "Contracting" if ratio <= D("0.8") else "Stable")
    return dict(label=label, structure_direction=direction, structure=structure, highs=tops, lows=bottoms,
                conflict=direction is not None and trend in ("Up","Down") and direction != trend,
                volatility=volatility, ratio=None if ratio is None else format(ratio,'.5g'))
